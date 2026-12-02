import secrets
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from app.core.config import settings
from app.db.session import get_db
from app.main import app
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

BACKEND = Path(__file__).resolve().parents[1]


def upgrade_schema(engine, revision):
    config = Config(str(BACKEND / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, revision)


def pytest_addoption(parser):
    parser.addoption(
        "--postgres",
        action="store_true",
        help="Run in fresh isolated PostgreSQL schemas",
    )


@pytest.fixture
def engine(tmp_path, request):
    postgres = request.config.getoption("--postgres")
    if postgres:
        schema = "test_" + uuid4().hex
        admin = create_engine(settings().database_url)
        with admin.begin() as conn:
            conn.execute(CreateSchema(schema))
        test_engine = create_engine(
            settings().database_url, connect_args={"options": f"-csearch_path={schema}"}
        )
    else:
        test_engine = create_engine(
            f"sqlite:///{tmp_path / 'test.db'}",
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(test_engine, "connect")
        def foreign_keys(conn, _):
            conn.execute("PRAGMA foreign_keys=ON")

    try:
        upgrade_schema(test_engine, getattr(request, "param", "head"))
        yield test_engine
    finally:
        test_engine.dispose()
        if postgres:
            with admin.begin() as conn:
                conn.execute(DropSchema(schema, cascade=True))
            admin.dispose()


@pytest.fixture
def migrate(engine):
    def upgrade(revision):
        upgrade_schema(engine, revision)

    return upgrade


@pytest.fixture
def client(engine):
    def override_db():
        with Session(engine, expire_on_commit=False) as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(
            app, base_url="https://testserver", headers={"X-ResearchOS-Request": "1"}
        ) as http:
            yield http
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def account():
    return {
        "email": "researcher@example.org",
        "full_name": "Ada Noor",
        "password": secrets.token_urlsafe(24),
    }
