from dataclasses import replace

import pytest

from stage_a.isolation import IsolationError, clean_environment


def test_lab_schema_scope_and_settings(lab):
    admin, peers = lab
    with admin.connect() as conn:
        tables = conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='stage_a'").fetchall()
        assert {row["tablename"] for row in tables} == {"runs", "steps", "attempts", "events", "reservations"}
        assert not conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'").fetchall()
        assert conn.execute("SHOW TimeZone").fetchone()["TimeZone"] == "UTC"
    assert peers[0]["owner"].scope.owner == peers[1]["owner"].scope.owner
    assert peers[0]["owner"].scope.project != peers[1]["owner"].scope.project
    assert peers[0]["owner"].scope.owner != peers[2]["owner"].scope.owner
    assert peers[0]["worker"].url != peers[0]["owner"].url


@pytest.mark.parametrize("mutate", [
    lambda db: replace(db, url=""),
    lambda db: replace(db, url="postgresql://localhost:5432/researchos"),
    lambda db: replace(db, url=db.url.replace("127.0.0.1", "localhost")),
    lambda db: replace(db, url=db.url + "?host=example.invalid"),
    lambda db: replace(db, url=db.url.replace(f":{db.port}/", ":5432/")),
    lambda db: replace(db, data_dir=db.data_dir + "-foreign"),
    lambda db: replace(db, pid=db.pid + 1),
    lambda db: replace(db, role="admin"),
])
def test_url_and_postmaster_gate_run_before_any_pg_connection(lab, monkeypatch, mutate):
    endpoint = lab[1][0]["worker"]
    monkeypatch.setattr("stage_a.isolation.psycopg.connect",
                        lambda **_: pytest.fail("Tried to connect without isolation checks"))
    with pytest.raises(IsolationError):
        with mutate(endpoint).connect():
            pytest.fail("Unexpected disposable endpoint")


def test_runner_strips_application_env_and_rejects_libpq_defaults(lab, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sentinel-production")
    monkeypatch.setenv("GEMINI_API_KEY", "sentinel-production")
    monkeypatch.setenv("PGSERVICE", "sentinel-production")
    child = clean_environment()
    assert not {"DATABASE_URL", "GEMINI_API_KEY", "PGSERVICE"} & set(child)
    with pytest.raises(IsolationError, match="environment defaults"):
        with lab[1][0]["worker"].connect():
            pytest.fail("Libpq default was not rejected")
