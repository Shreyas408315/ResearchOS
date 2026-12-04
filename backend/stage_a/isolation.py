"""Explicit credentials and a local postmaster witness for the disposable lab."""

import os
import re
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import psycopg
from psycopg.rows import dict_row


class IsolationError(ValueError):
    pass


def clean_environment():
    allowed = {"systemroot", "windir", "path", "temp", "tmp", "tmpdir", "comspec", "systemdrive",
               "lang", "lc_all", "userprofile"}
    return {key: value for key, value in os.environ.items() if key.casefold() in allowed}


@dataclass(frozen=True)
class Scope:
    owner: UUID
    project: UUID

    @property
    def keys(self):
        return self.owner, self.project


@dataclass(frozen=True)
class Endpoint:
    url: str
    data_dir: str
    nonce: str
    port: int
    pid: int
    started: str
    role: str
    owner: str | None = None
    project: str | None = None

    def __repr__(self):
        return f"Endpoint(role={self.role!r}, port={self.port!r})"

    @property
    def database(self):
        return "stage_a_" + self.nonce

    @property
    def scope(self):
        if self.owner is None or self.project is None or self.role not in {"owner", "worker"}:
            raise IsolationError("A synthetic scoped role is required")
        return Scope(UUID(self.owner), UUID(self.project))

    def parameters(self):
        try:
            target = urlsplit(self.url)
            port = target.port
        except ValueError:
            raise IsolationError("Invalid Stage A URL") from None
        if (not re.fullmatch(r"[a-f0-9]{16}", self.nonce) or self.role not in {"admin", "owner", "worker"}
                or target.scheme != "postgresql" or target.hostname != "127.0.0.1"
                or port != self.port or not 49152 <= self.port <= 65535
                or target.path != "/" + self.database or target.query or target.fragment
                or not re.fullmatch(r"[A-Za-z0-9_-]{32,64}", target.password or "")):
            raise IsolationError("Expected an explicit Stage A loopback database URL")
        suffix = "" if self.role == "admin" else r"_[1-9][0-9]*"
        if not re.fullmatch(rf"stagea_{self.role}_{self.nonce}{suffix}", target.username or ""):
            raise IsolationError("Expected a disposable Stage A database role")
        return dict(host="127.0.0.1", hostaddr="127.0.0.1", port=port, dbname=self.database,
                    user=target.username, password=target.password, sslmode="disable", gssencmode="disable",
                    connect_timeout=4, application_name="researchos_stage_a", options="-c timezone=UTC")

    def verify_postmaster(self):
        directory = Path(self.data_dir).resolve()
        scratch = Path(tempfile.gettempdir()).resolve()
        if directory.parent != scratch / f"researchos-stage-a-{self.nonce}" or directory.name != "data":
            raise IsolationError("Expected the fresh temporary Stage A cluster directory")
        try:
            witness = (directory / "postmaster.pid").read_text(encoding="ascii").splitlines()
            valid = (int(witness[0]) == self.pid and Path(witness[1]).resolve() == directory
                     and witness[2] == self.started and int(witness[3]) == self.port
                     and witness[5] == "127.0.0.1" and witness[7].strip() == "ready")
        except (OSError, IndexError, ValueError):
            valid = False
        if not valid:
            raise IsolationError("No matching live Stage A postmaster witness")

    @contextmanager
    def connect(self):
        params = self.parameters()
        if any(key.upper().startswith("PG") for key in os.environ):
            raise IsolationError("Libpq environment defaults are forbidden in Stage A")
        self.verify_postmaster()
        with psycopg.connect(**params, row_factory=dict_row) as conn:
            identity = conn.execute("""
                SELECT current_database() AS db, current_user AS role, inet_server_addr()::text AS address,
                       inet_server_port() AS port, current_setting('cluster_name') AS cluster
            """).fetchone()
            if (not identity or identity.pop("address") not in {"127.0.0.1", "127.0.0.1/32"}
                    or identity != dict(db=self.database, role=params["user"], port=self.port, cluster=self.database)):
                raise IsolationError("Stage A server identity mismatch")
            yield conn
