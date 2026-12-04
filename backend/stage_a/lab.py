"""Provision and tear down a fresh portable PostgreSQL cluster for the Stage A suite."""

import argparse
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import asdict, replace
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import psycopg
from psycopg import sql

from .isolation import Endpoint, clean_environment

MIGRATION = Path(__file__).with_name("migrations") / "001_orchestration.sql"
TABLES = ("runs", "steps", "attempts", "events", "reservations")
RUN_UPDATES = ("state, version, event_seq, phase, result_kind, reason, active_since, elapsed_ms, hold_until, "
               "challenge, resume_to, lease_owner, lease_until, fence, cancel_requested_at")


def command(binary, name, *args):
    executable = binary / (name + (".exe" if os.name == "nt" else ""))
    result = subprocess.run([str(executable), *map(str, args)], env=clean_environment(),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60,
                            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    if result.returncode:
        raise RuntimeError(f"Disposable {name} failed with code {result.returncode}")


def free_port():
    for _ in range(30):
        port = 49152 + secrets.randbelow(16384)
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError("No high loopback port available for Stage A")


def _configure(admin):
    with admin.connect() as conn:
        conn.execute("CREATE ROLE stagea_workers NOLOGIN")
        conn.execute("CREATE ROLE stagea_owners NOLOGIN")
        conn.execute(sql.SQL("REVOKE CONNECT ON DATABASE {} FROM PUBLIC").format(sql.Identifier(admin.database)))
        conn.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        conn.execute(MIGRATION.read_text(encoding="utf-8"), prepare=False)
        conn.execute("GRANT USAGE ON SCHEMA stage_a TO stagea_owners, stagea_workers")
        conn.execute("GRANT SELECT ON ALL TABLES IN SCHEMA stage_a TO stagea_owners, stagea_workers")
        conn.execute("GRANT INSERT ON stage_a.runs TO stagea_owners")
        conn.execute("GRANT INSERT ON stage_a.events TO stagea_workers, stagea_owners")
        conn.execute(f"GRANT UPDATE ({RUN_UPDATES}) ON stage_a.runs TO stagea_workers, stagea_owners")
        conn.execute("GRANT UPDATE (skip_ids) ON stage_a.runs TO stagea_owners")
        conn.execute("GRANT UPDATE (recoveries) ON stage_a.runs TO stagea_workers")
        conn.execute("GRANT INSERT ON stage_a.steps, stage_a.attempts, stage_a.reservations TO stagea_workers")
        conn.execute("GRANT UPDATE (state, attempt_no, checkpoint) ON stage_a.steps TO stagea_workers")
        conn.execute("GRANT UPDATE (status, intent_at, finished_at) ON stage_a.attempts TO stagea_workers")
        conn.execute("GRANT UPDATE (status, observed_tokens) ON stage_a.reservations TO stagea_workers")
        for table in TABLES:
            conn.execute(sql.SQL("ALTER TABLE stage_a.{} ENABLE ROW LEVEL SECURITY").format(sql.Identifier(table)))
        pairs = []
        for slot, owner_number in enumerate((1, 1, 2), 1):
            owner = uuid5(NAMESPACE_URL, f"researchos-stage-a-owner-{owner_number}")
            project = uuid5(NAMESPACE_URL, f"researchos-stage-a-project-{slot}")
            members = {}
            for role, group in (("owner", "stagea_owners"), ("worker", "stagea_workers")):
                login = f"stagea_{role}_{admin.nonce}_{slot}"
                password = secrets.token_urlsafe(32)
                conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} IN ROLE {}").format(
                    sql.Identifier(login), sql.Literal(password), sql.Identifier(group)))
                conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    sql.Identifier(admin.database), sql.Identifier(login)))
                for table in TABLES:
                    predicate = sql.SQL("owner_id = {} AND project_id = {}").format(
                        sql.Literal(owner), sql.Literal(project))
                    conn.execute(sql.SQL("CREATE POLICY {} ON stage_a.{} TO {} USING ({}) WITH CHECK ({})").format(
                        sql.Identifier(login), sql.Identifier(table), sql.Identifier(login), predicate, predicate))
                members[role] = replace(admin, role=role, owner=str(owner), project=str(project),
                                        url=f"postgresql://{login}:{password}@127.0.0.1:{admin.port}/{admin.database}")
            pairs.append(members)
    return pairs


@contextmanager
def disposable(binary):
    nonce = secrets.token_hex(8)
    temp = Path(tempfile.gettempdir()).resolve()
    directory = temp / f"researchos-stage-a-{nonce}"
    directory.mkdir(mode=0o700)
    data = directory / "data"
    password_file = directory / "init-password"
    password = secrets.token_urlsafe(32)
    user = f"stagea_admin_{nonce}"
    database = f"stage_a_{nonce}"
    port = free_port()
    try:
        password_file.write_text(password + "\n", encoding="ascii")
        command(binary, "initdb", "-D", data, "-U", user, "--auth=scram-sha-256", f"--pwfile={password_file}",
                "--no-locale", "--encoding=UTF8")
        password_file.unlink()
        command(binary, "pg_ctl", "-D", data, "-l", directory / "server.log", "-w", "-t", "20", "start", "-o",
                f"-h 127.0.0.1 -p {port} -c cluster_name={database} -c unix_socket_directories=")
        witness = (data / "postmaster.pid").read_text(encoding="ascii").splitlines()
        admin = Endpoint(f"postgresql://{user}:{password}@127.0.0.1:{port}/{database}", str(data), nonce, port,
                         int(witness[0]), witness[2], "admin")
        admin.verify_postmaster()
        # template1 is used solely to create the named database in the witnessed, newly initialized cluster.
        with psycopg.connect(**{**admin.parameters(), "dbname": "template1"}, autocommit=True) as conn:
            if conn.execute("SELECT current_setting('cluster_name'), inet_server_port()").fetchone() != (database, port):
                raise RuntimeError("Disposable cluster bootstrap identity mismatch")
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
        peers = _configure(admin)
        yield admin, peers
    finally:
        resolved = directory.resolve()
        if resolved.parent != temp or resolved != directory or directory.name != f"researchos-stage-a-{nonce}":
            raise RuntimeError("Unsafe Stage A cleanup path")
        pid_file = data / "postmaster.pid"
        if pid_file.is_file():
            lines = pid_file.read_text(encoding="ascii").splitlines()
            if Path(lines[1]).resolve() != data or lines[3] != str(port) or lines[5] != "127.0.0.1":
                raise RuntimeError("Stage A cleanup could not verify the postmaster")
            command(binary, "pg_ctl", "-D", data, "-m", "fast", "-w", "-t", "20", "stop")
        shutil.rmtree(directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", required=True, type=Path)
    parser.add_argument("pytest_args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if any(key.upper().startswith("PG") for key in os.environ):
        raise SystemExit("Run Stage A without libpq environment defaults")
    extra = args.pytest_args[1:] if args.pytest_args[:1] == ["--"] else args.pytest_args
    with disposable(args.pg_bin.resolve(strict=True)) as (admin, peers):
        payload = dict(admin=asdict(admin), peers=[{k: asdict(v) for k, v in pair.items()} for pair in peers])
        env = {**clean_environment(), "STAGE_A_TEST_ENDPOINTS": json.dumps(payload)}
        print("Stage A verified fresh loopback PostgreSQL, separate database, and disposable scopes.", flush=True)
        result = subprocess.run(
            [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider",
             "stage_a/tests", *extra], cwd=Path(__file__).resolve().parents[1], env=env, check=False)
    print("Stage A stopped and removed the disposable cluster.", flush=True)
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
