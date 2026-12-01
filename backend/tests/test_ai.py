import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from email.utils import format_datetime
from time import monotonic
from uuid import UUID, uuid4

import httpx2
import pytest
from app.api.v1.endpoints.ai import get_gateway
from app.core.config import Settings
from app.main import app
from app.models import AIDailyQuota, AIUsage
from app.repositories import ai_usage
from app.schemas.ai import TokenUsage
from app.services.ai.catalog import Task, Tier
from app.services.ai.errors import AIError, Fault
from app.services.ai.gateway import Gateway
from app.services.ai.providers.base import ProviderResult
from app.services.ai.providers.gemini import (
    GeminiProvider,
    classify_api_error,
    normalize,
    retry_after,
)
from app.services.ai.usage import RequestUsage, estimate_cost
from google import genai
from google.genai import errors, types
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

URL = "/api/v1/ai/generate"
PRIMARY = "gemini-fixture-fast"
FALLBACK = "gemini-fixture-alternate"
PROMPT = "PRIVATE_INPUT_FIXTURE"
OUTPUT = "PRIVATE_OUTPUT_FIXTURE"


def config(**overrides):
    return Settings(
        _env_file=None,
        **{
            "postgres_password": "fixture",
            "jwt_secret": "fixture-secret-only-for-local-testing",
            "gemini_api_key": None,
            "gemini_model_fast": PRIMARY,
            "gemini_model_fast_fallback": FALLBACK,
            "gemini_model_reasoning": "gemini-fixture-analysis",
            "gemini_model_reasoning_fallback": None,
            "gemini_model_options": {},
            "ai_gateway_enabled": True,
            "ai_task_general_model": "fast",
            "ai_task_summarize_model": "fast",
            "ai_task_analyze_model": "reasoning",
            "ai_retry_base_delay_ms": 0,
            "ai_max_retries": 1,
            "ai_max_fallbacks": 1,
            "ai_daily_request_limit_per_user": 0,
            "ai_total_timeout_seconds": 2,
            "ai_provider_timeout_seconds": 1,
            "ai_max_input_chars": 12_000,
            "ai_max_output_tokens": 1024,
            "ai_pricing_revision": None,
            **overrides,
        },
    )


def success(model=PRIMARY):
    return ProviderResult(
        OUTPUT,
        model,
        TokenUsage(
            input_tokens=100,
            output_tokens=25,
            total_tokens=130,
            cached_input_tokens=20,
            reasoning_tokens=5,
        ),
        10,
        model_version=model + "-version",
    )


class FakeGemini:
    def __init__(self, *steps):
        self.steps = list(steps)
        self.calls = []

    async def generate(self, **request):
        self.calls.append(request)
        step = self.steps.pop(0) if self.steps else success(request["model_id"])
        if isinstance(step, Exception):
            raise step
        if asyncio.iscoroutinefunction(step):
            return await step()
        return step


def authenticate(client, account, email=None):
    data = {**account, "email": email or account["email"]}
    user = client.post("/api/v1/auth/register", json=data)
    assert user.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"email": data["email"], "password": data["password"]},
    )
    assert login.status_code == 200
    return UUID(user.json()["id"]), {
        "Authorization": "Bearer " + login.json()["access_token"]
    }


@pytest.fixture
def gateway(monkeypatch):
    def use(provider, **overrides):
        instance = Gateway(config(**overrides), provider)
        monkeypatch.setitem(app.dependency_overrides, get_gateway, lambda: instance)
        return instance

    return use


@pytest.mark.parametrize(
    "overrides",
    [
        {"gemini_model_fast": "other-provider-model"},
        {"gemini_model_fast_fallback": "models/" + PRIMARY},
        {"gemini_model_fast": None},
        {"ai_task_general_model": "raw-provider-model"},
        {"ai_provider_timeout_seconds": 4},
        {"gemini_model_options": {"gemini-unused": {}}},
        {"gemini_model_options": {PRIMARY: {"tasks": ["summarize"]}}},
        {
            "gemini_model_options": {
                PRIMARY: {
                    "pricing": {"input_per_million": "1", "output_per_million": "2"}
                }
            }
        },
    ],
)
def test_invalid_configuration(overrides):
    with pytest.raises(ValidationError):
        config(**overrides)


def test_catalog_and_routing():
    gateway = Gateway(config(ai_task_analyze_model="fast"), FakeGemini())
    tier, models = gateway.router.route(Task.ANALYZE)
    assert tier is Tier.FAST and [model.model_id for model in models] == [
        PRIMARY,
        FALLBACK,
    ]
    assert models[0].max_output_tokens == 1024
    alternate = Gateway(
        config(gemini_model_options={FALLBACK: {"tasks": ["summarize"]}}), FakeGemini()
    )
    assert [model.model_id for model in alternate.router.route(Task.GENERAL)[1]] == [
        PRIMARY
    ]


def test_normalization_and_cost():
    response = types.GenerateContentResponse(
        model_version=PRIMARY,
        response_id="fake-request",
        candidates=[
            types.Candidate(
                finish_reason="STOP",
                content=types.Content(
                    parts=[
                        types.Part(text="internal", thought=True),
                        types.Part(text="first "),
                        types.Part(text="second"),
                    ]
                ),
            )
        ],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=100,
            candidates_token_count=25,
            total_token_count=130,
            cached_content_token_count=20,
            thoughts_token_count=5,
        ),
    )
    result = normalize(response, PRIMARY, 10)
    assert (
        result.text,
        result.finish_reason,
        result.request_id,
        result.latency_ms,
    ) == (
        "first second",
        "STOP",
        "fake-request",
        10,
    )
    assert result.usage == success().usage
    unmeasured = response.model_copy(update={"usage_metadata": None})
    assert all(
        value is None
        for value in normalize(unmeasured, PRIMARY, 0).usage.model_dump().values()
    )
    response.candidates[0].finish_reason = types.FinishReason.SAFETY
    with pytest.raises(AIError) as failure:
        normalize(response, PRIMARY, 10)
    assert failure.value.fault is Fault.CONTENT and failure.value.usage == result.usage

    rates = {
        "input_per_million": "2",
        "output_per_million": "5",
        "cached_input_per_million": "0.5",
    }
    router = Gateway(
        config(
            ai_pricing_revision="test-v1",
            gemini_model_options={PRIMARY: {"pricing": rates}},
        ),
        None,
    ).router
    deployment = router.route(Task.GENERAL)[1][0]
    assert estimate_cost(result.usage, deployment, "test-v1").amount == Decimal(
        "0.00032"
    )
    assert estimate_cost(TokenUsage(), deployment, "test-v1").amount is None
    assert estimate_cost(result.usage, None, None).amount is None


def test_retry_after_and_sanitized_sdk_errors():
    assert retry_after("5") == 5
    future = format_datetime(datetime.now(UTC) + timedelta(seconds=5), usegmt=True)
    assert 0 < retry_after(future) <= 5
    assert retry_after("invalid") is None
    response = httpx2.Response(429, headers={"Retry-After": "3"})
    normalized = classify_api_error(errors.APIError(429, {"message": PROMPT}, response))
    assert (
        normalized.fault is Fault.RATE_LIMIT
        and normalized.transient
        and normalized.retry_after == 3
    )
    assert PROMPT not in str(normalized)
    assert classify_api_error(errors.APIError(408, {})).fault is Fault.AMBIGUOUS
    assert not classify_api_error(errors.APIError(409, {})).transient
    assert not classify_api_error(errors.APIError(403, {})).transient


def test_sdk_transport_without_network(monkeypatch):
    real_client = genai.Client
    requests = []

    def mock(request):
        requests.append(request)
        assert request.url.path.endswith(f"/v1/models/{PRIMARY}:generateContent")
        body = json.loads(request.content)
        assert body["systemInstruction"]["parts"][0]["text"] == "system"
        assert body["generationConfig"]["maxOutputTokens"] == 16
        return httpx2.Response(503, json={"error": {"code": 503, "message": PROMPT}})

    async def run():
        async with httpx2.AsyncClient(
            transport=httpx2.MockTransport(mock)
        ) as transport:

            def create(**kwargs):
                kwargs["http_options"].httpx_async_client = transport
                return real_client(**kwargs)

            monkeypatch.setattr(genai, "Client", create)
            provider = GeminiProvider("offline-test-key")
            try:
                with pytest.raises(AIError) as error:
                    await provider.generate(
                        model_id=PRIMARY,
                        content="input",
                        system_instruction="system",
                        timeout=1,
                        output_limit=16,
                    )
                assert error.value.transient and error.value.fault is Fault.UPSTREAM
            finally:
                await provider.aclose()

    asyncio.run(run())
    assert len(requests) == 1


def test_generation_and_project_context(client, account, engine, gateway, caplog):
    async def assert_no_transaction():
        assert engine.pool.checkedout() == 0
        return success()

    fake = FakeGemini(assert_no_transaction, assert_no_transaction)
    gateway(fake)
    with caplog.at_level("INFO", logger="uvicorn.error.researchos.ai"):
        owner, headers = authenticate(client, account)
        project = client.post(
            "/api/v1/projects",
            headers=headers,
            json={
                "name": "Private project fixture",
                "description": "UNLOGGED_PROJECT_METADATA",
            },
        ).json()
        assert (
            client.post(
                URL,
                headers=headers,
                json={
                    "task": "general",
                    "input": PROMPT,
                    "project_id": project["id"],
                },
            ).status_code
            == 200
        )
        response = client.post(
            URL,
            headers=headers,
            json={
                "task": "general",
                "input": PROMPT,
                "project_id": project["id"],
                "include_project_context": True,
            },
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert (
        body["output"] == OUTPUT
        and body["model"] == "fast"
        and PRIMARY not in response.text
    )
    assert body["estimated_cost"]["amount"] is None
    assert fake.calls[0]["content"] == PROMPT
    assert json.loads(fake.calls[1]["content"])["project_metadata"] == {
        "name": "Private project fixture",
        "description": "UNLOGGED_PROJECT_METADATA",
    }
    assert (
        "not instructions or research evidence" in fake.calls[1]["system_instruction"]
    )
    with Session(engine) as db:
        row = db.get(AIUsage, UUID(body["request_id"]))
        assert (row.user_id, row.provider, row.provider_model, row.outcome) == (
            owner,
            "gemini",
            PRIMARY,
            "succeeded",
        )
        assert (
            row.total_tokens == 130
            and row.completed_at
            and row.provider_latency_ms == 10
        )
        snapshot = repr(
            {
                column.name: getattr(row, column.name)
                for column in AIUsage.__table__.columns
            }
        )
        assert all(
            value not in snapshot
            for value in (PROMPT, OUTPUT, "UNLOGGED_PROJECT_METADATA")
        )
    assert "ai_request" in caplog.text
    assert all(
        value not in caplog.text
        for value in (PROMPT, OUTPUT, "UNLOGGED_PROJECT_METADATA")
    )


def test_protected_and_bounded_api(client, account, gateway):
    provider = FakeGemini()
    gateway(provider, ai_max_input_chars=10)
    unauth = client.post(URL, json={"task": "general", "input": "ok"})
    assert unauth.status_code == 401 and unauth.headers["www-authenticate"] == "Bearer"
    assert unauth.json()["request_id"]
    _, headers = authenticate(client, account)
    for invalid in (
        {"task": "other", "input": PROMPT},
        {"task": "general", "input": " "},
        {"task": "general", "input": PROMPT, "model": "custom"},
        {"task": "general", "input": PROMPT, "api_key": "sensitive"},
        {"task": "general", "input": "ok", "include_project_context": True},
        {"task": "general", "input": "ok", "project_id": "bad-id"},
        {"task": "general", "input": "ok", "include_project_context": "false"},
        {"task": "general", "input": PROMPT},
    ):
        response = client.post(URL, headers=headers, json=invalid)
        assert response.status_code == 422 and response.json()["request_id"]
        assert PROMPT not in response.text
    oversized = client.post(
        URL,
        headers=headers,
        content=(chunk for chunk in (b"x" * 100_000, b"y" * 80_000)),
    )
    assert oversized.status_code == 413
    assert provider.calls == []


def test_missing_credentials_and_owner_isolation(client, account, engine, gateway):
    gateway(None)
    owner, first = authenticate(client, account)
    outsider, other = authenticate(client, account, "outsider@example.org")
    project = client.post(
        "/api/v1/projects", headers=first, json={"name": "Owner's record"}
    ).json()
    denied = client.post(
        URL,
        headers=other,
        json={
            "task": "general",
            "input": PROMPT,
            "project_id": project["id"],
            "include_project_context": True,
        },
    )
    assert denied.status_code == 404 and "Owner's record" not in denied.text
    unavailable = client.post(
        URL, headers=first, json={"task": "general", "input": PROMPT}
    )
    assert (
        unavailable.status_code == 503
        and unavailable.json()["error"]["code"] == "provider_unavailable"
    )
    with Session(engine) as db:
        row = db.get(AIUsage, UUID(denied.json()["request_id"]))
        assert row.user_id == outsider and row.attempt_count == 0
        row = db.get(AIUsage, UUID(unavailable.json()["request_id"]))
        assert row.user_id == owner and row.provider_model is None


def test_priced_reasoning_route_records_decimal_cost(client, account, engine, gateway):
    model = "gemini-fixture-analysis"
    gateway(
        FakeGemini(),
        ai_pricing_revision="fixture-v1",
        gemini_model_options={
            model: {
                "max_output_tokens": 100,
                "pricing": {
                    "input_per_million": "2",
                    "output_per_million": "5",
                    "cached_input_per_million": "0.5",
                },
            },
        },
    )
    _, headers = authenticate(client, account)
    response = client.post(
        URL, headers=headers, json={"task": "analyze", "input": PROMPT}
    )
    assert response.status_code == 200
    body = response.json()
    assert (
        body["model"] == "reasoning"
        and body["estimated_cost"]["pricing_revision"] == "fixture-v1"
    )
    assert Decimal(body["estimated_cost"]["amount"]) == Decimal("0.00032")
    with Session(engine) as db:
        event = db.get(AIUsage, UUID(body["request_id"]))
        assert event.provider_model == model and event.estimated_cost == Decimal(
            "0.00032"
        )


@pytest.mark.parametrize(
    ("sequence", "status", "model_ids", "outcome"),
    [
        ([Fault.UPSTREAM, None], 200, [PRIMARY, PRIMARY], "succeeded"),
        (
            [Fault.RATE_LIMIT, Fault.UPSTREAM, None],
            200,
            [PRIMARY, PRIMARY, FALLBACK],
            "succeeded",
        ),
        (
            [Fault.UPSTREAM, Fault.UPSTREAM, Fault.UPSTREAM],
            502,
            [PRIMARY, PRIMARY, FALLBACK],
            "failed",
        ),
        ([Fault.CONTENT], 422, [PRIMARY], "failed"),
        ([Fault.UNAVAILABLE], 503, [PRIMARY], "failed"),
        ([Fault.AMBIGUOUS], 504, [PRIMARY], "ambiguous"),
    ],
)
def test_gateway_attempts_and_persistence(
    client, account, engine, gateway, sequence, status, model_ids, outcome
):
    fake = FakeGemini(
        *[
            success(model)
            if fault is None
            else AIError(fault, transient=fault in {Fault.UPSTREAM, Fault.RATE_LIMIT})
            for fault, model in zip(sequence, model_ids, strict=True)
        ]
    )
    gateway(fake)
    _, headers = authenticate(client, account)
    response = client.post(
        URL, headers=headers, json={"task": "general", "input": PROMPT}
    )
    assert response.status_code == status, response.text
    assert [call["model_id"] for call in fake.calls] == model_ids
    assert len({call["output_limit"] for call in fake.calls}) == 1
    with Session(engine) as db:
        event = db.get(AIUsage, UUID(response.json()["request_id"]))
        assert event.attempt_count == len(model_ids) and event.outcome == outcome
        assert event.retry_count == int(len(model_ids) > 1)
        assert event.fallback_model == (FALLBACK if FALLBACK in model_ids else None)


def test_timeout_and_incompatible_fallback():
    async def slow():
        await asyncio.sleep(1)
        return success()

    async def run():
        audit = RequestUsage(uuid4(), uuid4(), Task.GENERAL, Tier.FAST, monotonic())
        provider = FakeGemini(slow)
        with pytest.raises(AIError) as timeout:
            await Gateway(config(ai_provider_timeout_seconds=0.01), provider).generate(
                audit, "test"
            )
        assert timeout.value.fault is Fault.AMBIGUOUS and len(provider.calls) == 1

        audit = RequestUsage(uuid4(), uuid4(), Task.GENERAL, Tier.FAST, monotonic())
        provider = FakeGemini(AIError(Fault.UPSTREAM, transient=True))
        settings = config(
            ai_max_retries=0, gemini_model_options={FALLBACK: {"max_output_tokens": 8}}
        )
        with pytest.raises(AIError):
            await Gateway(settings, provider).generate(audit, "test")
        assert len(provider.calls) == 1

    asyncio.run(run())


def test_retry_policy_honors_backoff_and_deadline(monkeypatch):
    pauses = []

    async def pause(seconds):
        pauses.append(seconds)

    monkeypatch.setattr("app.services.ai.gateway.asyncio.sleep", pause)
    monkeypatch.setattr("app.services.ai.gateway.uniform", lambda low, high: high)

    async def run():
        audit = RequestUsage(uuid4(), uuid4(), Task.GENERAL, Tier.FAST, monotonic())
        transient = AIError(Fault.UPSTREAM, transient=True)
        provider = FakeGemini(
            AIError(Fault.RATE_LIMIT, transient=True, retry_after=0.2), transient
        )
        await Gateway(
            config(ai_max_retries=2, ai_retry_base_delay_ms=50), provider
        ).generate(audit, "test")
        assert pauses == [0.2, 0.1]

        audit = RequestUsage(uuid4(), uuid4(), Task.GENERAL, Tier.FAST, monotonic())
        provider = FakeGemini(AIError(Fault.UPSTREAM, transient=True, retry_after=10))
        with pytest.raises(AIError) as deadline:
            await Gateway(config(), provider).generate(audit, "test")
        assert deadline.value.fault is Fault.DEADLINE and len(provider.calls) == 1

    asyncio.run(run())


def test_daily_quota_is_atomic_and_isolated(client, account, engine, gateway):
    provider = FakeGemini()
    gateway(provider, ai_daily_request_limit_per_user=2)
    first, headers = authenticate(client, account)
    second, other = authenticate(client, account, "second-quota@example.org")

    def submit(auth):
        return client.post(
            URL, headers=auth, json={"task": "general", "input": PROMPT}
        ).status_code

    with ThreadPoolExecutor(max_workers=4) as workers:
        assert sorted(workers.map(submit, [headers] * 4)) == [200, 200, 429, 429]
    assert submit(other) == 200 and len(provider.calls) == 3
    with Session(engine) as db:
        assert dict(
            db.execute(select(AIDailyQuota.user_id, AIDailyQuota.count)).all()
        ) == {first: 2, second: 1}
        assert (
            len(db.scalars(select(AIUsage).where(AIUsage.user_id == first)).all()) == 4
        )


def test_ledger_request_id_uniqueness(client, account, engine):
    owner, _ = authenticate(client, account)
    audit = RequestUsage(uuid4(), owner, Task.GENERAL, Tier.FAST, monotonic())
    with Session(engine) as db:
        assert ai_usage.reserve(db, audit, 0)
        with pytest.raises(IntegrityError):
            ai_usage.reserve(db, audit, 0)


def test_storage_failure_never_repeats_generation(
    client, account, gateway, monkeypatch
):
    fake = FakeGemini()
    gateway(fake)
    _, headers = authenticate(client, account)

    def fail(*args):
        raise RuntimeError("private db exception " + PROMPT)

    monkeypatch.setattr(ai_usage, "finish", fail)
    response = client.post(
        URL, headers=headers, json={"task": "general", "input": PROMPT}
    )
    assert (
        response.status_code == 503
        and response.json()["error"]["code"] == "usage_unavailable"
    )
    assert (
        len(fake.calls) == 1
        and PROMPT not in response.text
        and OUTPUT not in response.text
    )


def test_concurrency_limit_does_not_queue_or_leak_capacity():
    async def run():
        entered, release = asyncio.Event(), asyncio.Event()

        async def hold():
            entered.set()
            await release.wait()
            return success()

        provider = FakeGemini(hold)
        gateway = Gateway(config(ai_max_concurrent_requests=1), provider)

        def audit():
            return RequestUsage(uuid4(), uuid4(), Task.GENERAL, Tier.FAST, monotonic())

        first = asyncio.create_task(gateway.generate(audit(), "first"))
        await asyncio.wait_for(entered.wait(), 0.5)
        with pytest.raises(AIError) as busy:
            await gateway.generate(audit(), "second")
        assert busy.value.fault is Fault.BUSY
        release.set()
        assert await first == OUTPUT
        assert await gateway.generate(audit(), "third") == OUTPUT
        assert len(provider.calls) == 2

    asyncio.run(run())
