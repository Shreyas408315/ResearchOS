"""A loopback-only, memory-backed PostgreSQL instance for validation."""

import os
import secrets
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from time import monotonic, sleep

import psycopg

IMAGE = "pgvector/pgvector:0.8.7-pg16-bookworm"
BACKEND = Path(__file__).resolve().parents[2]


def docker(*args, env=None, limit=30):
    result = subprocess.run(["docker", *args], env=env, capture_output=True, timeout=limit)
    if result.returncode:
        raise RuntimeError(f"Docker {args[0]} failed")
    return result.stdout.decode().strip()


@dataclass(frozen=True, slots=True)
class Lab:
    container: str
    database: str
    port: int
    environment: dict

    def configure(self):
        from app.core.config import settings

        for key in ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD", "JWT_SECRET"):
            os.environ[key] = self.environment[key]
        settings.cache_clear()
        config = settings()
        if config.postgres_port != self.port or config.postgres_db != self.database:
            raise RuntimeError("Validation process escaped the private database.")
        return config

    def resources(self):
        values = {}
        for field, path in (("cpu_stat", "/sys/fs/cgroup/cpu.stat"), ("memory_peak", "/sys/fs/cgroup/memory.peak")):
            try:
                values[field] = docker("exec", self.container, "cat", path, limit=6)
            except (RuntimeError, subprocess.TimeoutExpired):
                values[field] = None
        return values


@contextmanager
def temporary_lab(purpose):
    if purpose not in ("live", "load", "regression"):
        raise ValueError("Unknown isolated validation purpose.")
    token = secrets.token_hex(6)
    name = f"researchos-validation-{purpose}-{token}"
    database = f"sprint_{purpose}_{token}"
    env = dict(os.environ, POSTGRES_DB=database, POSTGRES_USER="validation_runner",
               POSTGRES_PASSWORD=secrets.token_urlsafe(32), JWT_SECRET=secrets.token_urlsafe(48))
    container = docker(
        "run", "-d", "--rm", "--name", name, "--label", "purpose=researchos-validation-sprint",
        "--publish", "127.0.0.1::5432", "--cpus", "4", "--memory", "1536m", "--pids-limit", "192",
        "--tmpfs", "/var/lib/postgresql/data:rw,size=768m", "-e", "POSTGRES_DB", "-e", "POSTGRES_USER",
        "-e", "POSTGRES_PASSWORD", "-e", "PGDATA=/var/lib/postgresql/data/pgdata", IMAGE, env=env,
    )
    try:
        address = docker("port", container, "5432/tcp")
        host, port_text = address.rsplit(":", 1)
        port = int(port_text)
        if host != "127.0.0.1" or port == 5432 or "sprint_" not in database:
            raise RuntimeError("Docker lab has an unexpected binding.")
        env.update(POSTGRES_HOST=host, POSTGRES_PORT=str(port))
        deadline = monotonic() + 45
        while monotonic() < deadline:
            try:
                with psycopg.connect(host=host, port=port, dbname=database, user=env["POSTGRES_USER"],
                                     password=env["POSTGRES_PASSWORD"], connect_timeout=2) as conn:
                    if conn.execute("SELECT current_database()").fetchone()[0] != database:
                        raise RuntimeError("Wrong validation database.")
                break
            except psycopg.OperationalError:
                sleep(.35)
        else:
            raise RuntimeError("Validation PostgreSQL did not become ready.")
        yield Lab(container, database, port, env)
    finally:
        if docker("ps", "-aq", "--filter", f"id={container}"):
            docker("stop", "--time", "5", container)


def migrate_lab(config):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    if not config.postgres_db.startswith("sprint_") or config.postgres_port == 5432:
        raise RuntimeError("Database is outside the validation lab.")
    engine = create_engine(config.database_url, pool_pre_ping=True, hide_parameters=True)
    with engine.begin() as conn:
        if conn.scalar(text("SELECT current_database()")) != config.postgres_db:
            raise RuntimeError("Migration targeted the wrong database.")
        conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
    with engine.begin() as conn:
        args = Config(str(BACKEND / "alembic.ini"))
        args.set_main_option("script_location", (BACKEND / "alembic").as_posix())
        args.attributes["connection"] = conn
        command.upgrade(args, "head")
    return engine
