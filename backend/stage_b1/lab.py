"""Launch isolated B1 tests with ephemeral PostgreSQL 16 and synthetic endpoints."""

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

import psycopg
from psycopg import sql

from .isolation import Endpoint, clean_environment, scratch_directory

MIGRATION = Path(__file__).with_name("migrations") / "001_authority.sql"


def pg_command(binary, name, *args):
    executable = binary / (name + (".exe" if os.name == "nt" else ""))
    result = subprocess.run([str(executable), *map(str, args)], env=clean_environment(),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0, timeout=60)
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
    raise RuntimeError("No Stage B1 loopback port available")


def login(admin, conn, role, slot=None):
    suffix = f"_{slot}" if slot is not None else ""
    name = f"stageb1_{role}_{admin.nonce}{suffix}"
    password = secrets.token_urlsafe(32)
    conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} IN ROLE {}").format(
        sql.Identifier(name), sql.Literal(password), sql.Identifier(f"b1_{role}")))
    return name, replace(admin, role=role,
                         url=f"postgresql://{name}:{password}@127.0.0.1:{admin.port}/{admin.database}")


def provision(admin):
    with admin.connect() as conn:
        conn.execute(MIGRATION.read_text(encoding="utf-8"), prepare=False)
        for role in ("custodian", "importer", "runtime", "worker"):
            conn.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(f"b1_{role}")))
        conn.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(admin.database)))
        conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO b1_custodian,b1_importer,b1_runtime,b1_worker")
                     .format(sql.Identifier(admin.database)))
        conn.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        conn.execute("GRANT USAGE ON SCHEMA stage_b1 TO b1_custodian,b1_importer,b1_runtime,b1_worker")
        conn.execute("GRANT SELECT ON stage_b1.cohorts,stage_b1.pins TO b1_importer,b1_custodian")
        conn.execute("GRANT UPDATE (generation) ON stage_b1.cohorts TO b1_custodian")
        conn.execute("GRANT INSERT ON stage_b1.pins TO b1_custodian")
        conn.execute("GRANT SELECT ON stage_b1.projects,stage_b1.documents,stage_b1.events TO b1_importer")
        conn.execute("GRANT INSERT ON stage_b1.events,stage_b1.grants TO b1_importer")
        conn.execute("GRANT EXECUTE ON FUNCTION stage_b1.lock_scope(uuid,uuid,uuid) TO b1_importer")
        conn.execute("GRANT SELECT ON stage_b1.live_grants TO b1_runtime,b1_worker")
        endpoints = {role: login(admin, conn, role)[1] for role in ("custodian", "importer")}
        for slot in range(1, 4):
            for role in ("runtime", "worker"):
                endpoints[f"{role}_{slot}"] = login(admin, conn, role, slot)[1]
        return endpoints


@contextmanager
def disposable(binary):
    nonce = secrets.token_hex(8)
    area = scratch_directory(Path(tempfile.gettempdir()) / f"researchos-stage-b1-{nonce}")
    area.mkdir(mode=0o700)
    data = area / "data"
    password_file = area / "init-password"
    password = secrets.token_urlsafe(32)
    username = f"stageb1_admin_{nonce}"
    database = f"stage_b1_{nonce}"
    port = free_port()
    try:
        password_file.write_text(password + "\n", encoding="ascii")
        pg_command(binary, "initdb", "-D", data, "-U", username, "--auth=scram-sha-256",
                   f"--pwfile={password_file}", "--no-locale", "--encoding=UTF8")
        password_file.unlink()
        pg_command(binary, "pg_ctl", "-D", data, "-l", area / "server.log", "-w", "-t", "20", "start", "-o",
                   f"-h 127.0.0.1 -p {port} -c cluster_name={database} -c unix_socket_directories=")
        witness = (data / "postmaster.pid").read_text(encoding="ascii").splitlines()
        admin = Endpoint(f"postgresql://{username}:{password}@127.0.0.1:{port}/{database}", str(area), nonce, port,
                         int(witness[0]), witness[2], "admin")
        admin.verify_postmaster()
        params = {**admin.parameters(), "dbname": "template1"}
        with psycopg.connect(**params, autocommit=True) as conn:
            actual = conn.execute("""SELECT current_setting('cluster_name'), inet_server_port(),
                                      current_setting('server_version_num')::int / 10000""").fetchone()
            if actual != (database, port, 16):
                raise RuntimeError("Disposable Stage B1 cluster identity mismatch")
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
        yield dict(admin=admin, **provision(admin))
    finally:
        if scratch_directory(area) != area:
            raise RuntimeError("Unsafe Stage B1 cleanup path")
        pid_file = data / "postmaster.pid"
        if pid_file.is_file():
            lines = pid_file.read_text(encoding="ascii").splitlines()
            if Path(lines[1]).resolve() != data or lines[3] != str(port) or lines[5] != "127.0.0.1":
                raise RuntimeError("Stage B1 cleanup could not verify the postmaster")
            pg_command(binary, "pg_ctl", "-D", data, "-m", "fast", "-w", "-t", "20", "stop")
        shutil.rmtree(area)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", required=True, type=Path)
    parser.add_argument("pytest_args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if any(key.upper().startswith("PG") for key in os.environ):
        raise SystemExit("Run Stage B1 without libpq environment defaults")
    extra = args.pytest_args[1:] if args.pytest_args[:1] == ["--"] else args.pytest_args
    with disposable(args.pg_bin.resolve(strict=True)) as endpoints:
        payload = {name: asdict(endpoint) for name, endpoint in endpoints.items()}
        env = {**clean_environment(), "STAGE_B1_TEST_ENDPOINTS": json.dumps(payload)}
        print("Stage B1 verified fresh loopback PostgreSQL 16 and isolated database roles.", flush=True)
        result = subprocess.run(
            [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "stage_b1/tests", *extra],
            cwd=Path(__file__).resolve().parents[1], env=env, check=False)
    print("Stage B1 stopped and removed the disposable cluster.", flush=True)
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
