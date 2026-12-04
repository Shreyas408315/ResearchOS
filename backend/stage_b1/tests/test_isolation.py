from dataclasses import replace

import pytest

from stage_b1.isolation import IsolationError, clean_environment


@pytest.mark.parametrize("alter", [
    lambda ep: replace(ep, url="postgresql://localhost:5432/researchos"),
    lambda ep: replace(ep, url=ep.url.replace("127.0.0.1", "localhost")),
    lambda ep: replace(ep, url=ep.url.replace("stage_b1_", "stage_a_")),
    lambda ep: replace(ep, url=ep.url+"?options=foreign"),
    lambda ep: replace(ep, port=5432),
    lambda ep: replace(ep, area=ep.area.replace("stage-b1", "stage-a")),
    lambda ep: replace(ep, pid=ep.pid+1),
])
def test_endpoint_refuses_unproven_targets_before_connecting(endpoints, monkeypatch, alter):
    endpoint = alter(endpoints["worker_1"])
    monkeypatch.setattr("stage_b1.isolation.psycopg.connect", lambda **_: pytest.fail("Unexpected database connect"))
    with pytest.raises(IsolationError):
        with endpoint.connect():
            pytest.fail("Unexpected connection")


def test_runner_strips_application_and_other_lab_environment(endpoints, monkeypatch):
    for name in ("DATABASE_URL", "GEMINI_API_KEY", "STAGE_A_TEST_ENDPOINTS", "PGSERVICE"):
        monkeypatch.setenv(name, "synthetic-marker")
    assert not {"DATABASE_URL", "GEMINI_API_KEY", "STAGE_A_TEST_ENDPOINTS", "PGSERVICE"} & clean_environment().keys()
    with pytest.raises(IsolationError, match="Libpq environment defaults"):
        with endpoints["worker_1"].connect():
            pytest.fail("Unexpected connection")


def test_database_has_only_b1_private_tables(endpoints):
    with endpoints["admin"].connect() as conn:
        rows = conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='stage_b1'").fetchall()
        assert {row["tablename"] for row in rows} == {
            "cohorts", "pins", "projects", "role_scopes", "documents", "events", "grants",
        }
        assert not conn.execute("SELECT 1 FROM pg_namespace WHERE nspname='stage_a'").fetchall()
        assert conn.execute("SHOW TimeZone").fetchone()["TimeZone"] == "UTC"
