"""Explicit endpoint and scratch-path checks for the synthetic B1 lab."""

import os
import re
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from psycopg.rows import dict_row


class IsolationError(ValueError):
    pass


def clean_environment():
    allowed = {"systemroot", "windir", "path", "temp", "tmp", "tmpdir", "comspec",
               "systemdrive", "lang", "lc_all", "userprofile", "programdata"}
    return {key: value for key, value in os.environ.items() if key.casefold() in allowed}


def scratch_directory(path):
    area = Path(path).resolve()
    if (area.parent != Path(tempfile.gettempdir()).resolve()
            or not re.fullmatch(r"researchos-stage-b1-[0-9a-f]{16}", area.name)):
        raise IsolationError("A private Stage B1 scratch directory is required")
    return area


def journal_directory(area, name):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", name):
        raise IsolationError("Invalid synthetic journal name")
    area = scratch_directory(area)
    directory = area / "journals" / name
    original_dir = directory / "evidence"
    journal = directory / "journal.sqlite3"
    if (directory.resolve() != directory or original_dir.resolve() != original_dir
            or journal.resolve() != journal or not journal.is_file()):
        raise IsolationError("A disposable B1 journal is required")
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = directory / (journal.name + suffix)
        if sidecar.resolve() != sidecar:
            raise IsolationError("Invalid synthetic journal sidecar")
    if original_dir.exists() and any(path.resolve() != path or not path.is_file() for path in original_dir.iterdir()):
        raise IsolationError("Invalid synthetic originals directory")
    return directory


@dataclass(frozen=True, repr=False)
class Endpoint:
    url: str
    area: str
    nonce: str
    port: int
    pid: int
    started: str
    role: str

    def __repr__(self):
        return f"StageB1Endpoint(role={self.role!r}, port={self.port!r})"

    @property
    def database(self):
        return f"stage_b1_{self.nonce}"

    def parameters(self):
        try:
            url = urlsplit(self.url)
            port = url.port
        except ValueError:
            raise IsolationError("Invalid Stage B1 database URL") from None
        scope_suffix = r"_[1-9][0-9]*" if self.role in {"runtime", "worker"} else ""
        if (not re.fullmatch(r"[0-9a-f]{16}", self.nonce)
                or self.role not in {"admin", "custodian", "importer", "runtime", "worker"}
                or url.scheme != "postgresql" or url.hostname != "127.0.0.1"
                or port != self.port or not 49152 <= self.port <= 65535
                or url.path != f"/{self.database}" or url.query or url.fragment
                or not re.fullmatch(rf"stageb1_{self.role}_{self.nonce}{scope_suffix}", url.username or "")
                or not re.fullmatch(r"[A-Za-z0-9_-]{32,64}", url.password or "")):
            raise IsolationError("An explicit isolated Stage B1 endpoint is required")
        return dict(host="127.0.0.1", hostaddr="127.0.0.1", port=port, dbname=self.database,
                    user=url.username, password=url.password, sslmode="disable", gssencmode="disable",
                    connect_timeout=4, application_name="researchos_stage_b1", options="-c timezone=UTC")

    def verify_postmaster(self):
        area = scratch_directory(self.area)
        data = area / "data"
        if area.name != f"researchos-stage-b1-{self.nonce}" or data.resolve() != data:
            raise IsolationError("Stage B1 cluster path mismatch")
        try:
            lines = (data / "postmaster.pid").read_text(encoding="ascii").splitlines()
            valid = (int(lines[0]) == self.pid and Path(lines[1]).resolve() == data
                     and lines[2] == self.started and int(lines[3]) == self.port
                     and lines[5] == "127.0.0.1" and lines[7].strip() == "ready")
        except (OSError, IndexError, ValueError):
            valid = False
        if not valid:
            raise IsolationError("No matching Stage B1 postmaster witness")

    @contextmanager
    def connect(self):
        params = self.parameters()
        if any(key.upper().startswith("PG") for key in os.environ):
            raise IsolationError("Libpq environment defaults are forbidden in Stage B1")
        self.verify_postmaster()
        with psycopg.connect(**params, row_factory=dict_row) as conn:
            identity = conn.execute("""
                SELECT current_database() AS db, current_user AS role, inet_server_addr()::text AS address,
                       inet_server_port() AS port, current_setting('cluster_name') AS cluster,
                       current_setting('server_version_num')::int / 10000 AS major
            """).fetchone()
            if (identity.pop("address") not in {"127.0.0.1", "127.0.0.1/32"}
                    or identity != dict(db=self.database, role=params["user"], port=self.port,
                                        cluster=self.database, major=16)):
                raise IsolationError("Stage B1 server identity mismatch")
            yield conn
