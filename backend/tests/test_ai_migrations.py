from datetime import UTC, datetime
from uuid import uuid4

import pytest
from alembic.runtime.migration import MigrationContext
from app.models import AIUsage, Project, User
from sqlalchemy import Column, MetaData, Table, Uuid, select
from sqlalchemy.orm import Session


@pytest.mark.parametrize("engine", ["0001_foundation"], indirect=True)
def test_phase1_upgrade_preserves_projects_and_existing_ai_metadata(engine, migrate):
    user_id, project_id, direct_id, fallback_id = (uuid4() for _ in range(4))
    with Session(engine) as db:
        db.add(
            User(
                id=user_id,
                full_name="Migration Fixture",
                email="migration@example.org",
                hashed_password="unused-test-hash",
            )
        )
        db.flush()
        db.add(Project(id=project_id, owner_id=user_id, name="Saved before migration"))
        db.commit()

    migrate("0002_ai_usage")
    events = Table(
        "ai_usage_events",
        MetaData(),
        Column("request_id", Uuid(), primary_key=True),
        Column("user_id", Uuid(), nullable=False),
        autoload_with=engine,
    )
    shared = {
        "user_id": user_id,
        "task": "general",
        "logical_model": "fast",
        "outcome": "succeeded",
        "currency": "USD",
        "provider": "gemini",
        "created_at": datetime.now(UTC),
    }
    with engine.begin() as connection:
        connection.execute(
            events.insert(),
            [
                {
                    **shared,
                    "request_id": direct_id,
                    "attempt_count": 1,
                    "retry_count": 0,
                    "provider_model": "gemini-fixture-primary",
                    "fallback_model": None,
                },
                {
                    **shared,
                    "request_id": fallback_id,
                    "attempt_count": 2,
                    "retry_count": 0,
                    "provider_model": "gemini-fixture-fallback",
                    "fallback_model": "gemini-fixture-fallback",
                },
            ],
        )

    migrate("head")
    migrate("head")
    with engine.connect() as connection:
        assert (
            MigrationContext.configure(connection).get_current_revision()
            == "0003_ai_primary_model"
        )
    with Session(engine) as db:
        assert db.get(Project, project_id).owner_id == user_id
        assert db.get(Project, project_id).name == "Saved before migration"
        assert db.get(AIUsage, direct_id).primary_model == "gemini-fixture-primary"
        fallback = db.get(AIUsage, fallback_id)
        assert (
            fallback.primary_model is None
            and fallback.provider_model == "gemini-fixture-fallback"
        )
        assert len(db.scalars(select(AIUsage)).all()) == 2
