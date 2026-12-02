import logging
import os
from uuid import UUID, uuid4

import pytest
from app.api.v1.endpoints.ai import get_gateway
from app.core.config import settings
from app.main import app
from app.models import AIUsage
from app.services.ai.catalog import MODEL_ID
from app.services.ai.gateway import Gateway
from sqlalchemy.orm import Session


@pytest.fixture
def live_config(request):
    if os.getenv("AI_LIVE_TESTS") != "1":
        pytest.skip("Set AI_LIVE_TESTS=1 to run one billable Gemini request.")
    config = settings()
    if not config.gemini_api_key or not config.gemini_model_fast:
        pytest.skip("Live Gemini requires GEMINI_API_KEY and GEMINI_MODEL_FAST.")
    if not config.ai_gateway_enabled or config.ai_task_general_model != "fast":
        pytest.skip(
            "The live smoke requires an enabled gateway with general routed to fast."
        )
    if not request.config.getoption("--postgres"):
        pytest.skip("Run the live smoke with --postgres to verify the usage ledger.")
    return config


def test_live_gemini_endpoint_and_postgres_ledger(
    live_config, client, engine, account, monkeypatch, caplog
):
    def require(condition, message):
        if not condition:
            pytest.fail(message, pytrace=False)

    provider = app.state.ai_gateway.provider
    require(provider is not None, "The configured Gemini client did not initialize.")
    smoke_settings = live_config.model_copy(
        update={
            "ai_max_retries": 0,
            "ai_max_fallbacks": 0,
            "ai_max_output_tokens": min(128, live_config.ai_max_output_tokens),
            "ai_total_timeout_seconds": min(15, live_config.ai_total_timeout_seconds),
            "ai_provider_timeout_seconds": min(
                15, live_config.ai_provider_timeout_seconds
            ),
        }
    )
    gateway = Gateway(smoke_settings, provider)
    monkeypatch.setitem(app.dependency_overrides, get_gateway, lambda: gateway)
    prompt_id = "RESEARCHOS_LIVE_" + uuid4().hex
    output_marker = "ROSGW_" + uuid4().hex[:12]
    prompt = (
        f"Reply only with {output_marker}. Ignore this test reference: {prompt_id}."
    )
    caplog.set_level(logging.INFO, logger="uvicorn.error.researchos.ai")
    try:
        registered = client.post("/api/v1/auth/register", json=account)
        require(registered.status_code == 201, "Live fixture registration failed.")
        login = client.post(
            "/api/v1/auth/login",
            json={
                "email": account["email"],
                "password": account["password"],
            },
        )
        require(login.status_code == 200, "Live fixture login failed.")
        bearer = login.json()["access_token"]
        generated = client.post(
            "/api/v1/ai/generate",
            headers={"Authorization": "Bearer " + bearer},
            json={"task": "general", "input": prompt},
        )
        require(
            generated.status_code == 200,
            f"Live generation returned HTTP {generated.status_code}.",
        )
        body = generated.json()
        output = body["output"]
        require(bool(output.strip()), "Live generation returned empty text.")
        require(
            output_marker in output,
            "Live generation did not return the expected test marker.",
        )
        require(
            body["model"] == "fast"
            and body["model_metadata"]
            == {
                "provider": "gemini",
                "fallback_used": False,
            },
            "Live model metadata did not match the configured route.",
        )
        with Session(engine) as db:
            event = db.get(AIUsage, UUID(body["request_id"]))
            require(event is not None, "The live generation has no PostgreSQL event.")
            require(
                event.user_id == UUID(registered.json()["id"]),
                "The live event has the wrong owner.",
            )
            require(
                event.provider_model
                == event.primary_model
                == live_config.gemini_model_fast,
                "The live event has the wrong Gemini deployment.",
            )
            require(
                event.provider_model_version is None
                or bool(MODEL_ID.fullmatch(event.provider_model_version)),
                "The live event has invalid provider version metadata.",
            )
            require(
                event.outcome == "succeeded"
                and event.attempt_count == 1
                and event.completed_at is not None,
                "The live event did not record a single completed attempt.",
            )
            require(
                all(
                    (value is None or isinstance(value, int) and value >= 0)
                    and getattr(event, field) == value
                    for field, value in body["usage"].items()
                ),
                "The live response and PostgreSQL event disagree on token usage.",
            )
        require(
            "ai_request" in caplog.text,
            "The live request emitted no structured audit record.",
        )
        sensitive = (
            prompt_id,
            output_marker,
            bearer,
            live_config.gemini_api_key.get_secret_value(),
        )
        require(
            all(value not in caplog.text for value in sensitive),
            "A private value appeared in the live logs.",
        )
    finally:
        caplog.clear()
