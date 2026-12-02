import asyncio
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from email.utils import format_datetime
from threading import Event
from time import monotonic
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import httpx2
import pytest
from app.api.v1.endpoints import ai
from app.api.v1.endpoints.ai import get_gateway
from app.core.access_logging import GatewayAccessFilter
from app.core.config import Settings
from app.core.dependencies import current_user, get_db
from app.main import app
from app.models import AIDailyQuota, AIUsage, User
from app.repositories import ai_usage
from app.schemas.ai import TokenUsage
from app.services.ai import gateway as gateway_module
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
from fastapi import FastAPI
from google import genai
from google.genai import errors, types
from pydantic import ValidationError
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

URL = "/api/v1/ai/generate"
PRIMARY = "gemini-fixture-fast"
FALLBACK = "gemini-fixture-alternate"
PROMPT = "PRIVATE_INPUT_FIXTURE"
OUTPUT = "PRIVATE_OUTPUT_FIXTURE"
KEY_MARKER = "PRIVATE_GEMINI_KEY_FIXTURE"
PROVIDER_MARKER = "RAW_GEMINI_EXCEPTION_FIXTURE"
REASONING = "gemini-fixture-analysis"


def config(**overrides):
    return Settings(
        _env_file=None,
        **{
            "postgres_password": "fixture",
            "jwt_secret": "fixture-secret-only-for-local-testing",
            "gemini_api_key": None,
            "gemini_model_fast": PRIMARY,
            "gemini_model_fast_fallback": FALLBACK,
            "gemini_model_reasoning": REASONING,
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
        {"gemini_model_options": "{broken-json"},
        {"gemini_model_fast_fallback": "models/" + PRIMARY},
        {"gemini_model_fast": None},
        {"ai_task_general_model": "raw-provider-model"},
        {"ai_provider_timeout_seconds": 4},
        {"ai_max_retries": -1},
        {"ai_max_fallbacks": 2},
        {"ai_max_concurrent_requests": 0},
        {"ai_daily_request_limit_per_user": -1},
        {"ai_max_body_bytes": 1},
        {"ai_pricing_revision": "bad revision"},
        {"gemini_model_options": {"gemini-unused": {}}},
        {"gemini_model_options": {PRIMARY: {"tasks": ["summarize"]}}},
        {
            "gemini_model_options": {
                PRIMARY: {
                    "pricing": {
                        "input_per_million": "-0.01",
                        "output_per_million": "4",
                    }
                }
            },
            "ai_pricing_revision": "valid",
        },
        {
            "gemini_model_options": {
                PRIMARY: {
                    "pricing": {
                        "input_per_million": "NaN",
                        "output_per_million": "4",
                    }
                }
            },
            "ai_pricing_revision": "valid",
        },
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


@pytest.mark.parametrize(
    ("header", "duration", "expected"),
    [(None, "2.125s", 2.125), ("4", "2.125s", 4), ("1", "2.125s", 2.125), ("4", "-2s", 4)],
)
def test_gemini_rate_limit_combines_retry_hints(header, duration, expected):
    response = httpx2.Response(429, headers={"Retry-After": header} if header else {})
    provider_error = errors.APIError(429, {"error": {"details": [{
        "@type": "type.googleapis.com/google.rpc.RetryInfo",
        "retryDelay": duration,
    }]}}, response)
    assert classify_api_error(provider_error).retry_after == expected


def test_gemini_retry_info_outside_deadline_does_not_retry(client, account, engine, gateway):
    provider_error = errors.APIError(429, {"error": {
        "message": PROVIDER_MARKER,
        "details": [{
            "@type": "type.googleapis.com/google.rpc.RetryInfo",
            "retryDelay": "37930s",
        }],
    }})
    provider = FakeGemini(classify_api_error(provider_error))
    gateway(provider)
    _, headers = authenticate(client, account)
    response = client.post(URL, headers=headers, json={"task": "general", "input": PROMPT})
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "37930"
    assert response.json()["error"]["code"] == "provider_rate_limited"
    assert PROVIDER_MARKER not in response.text
    assert [call["model_id"] for call in provider.calls] == [PRIMARY]
    with Session(engine) as db:
        event = db.get(AIUsage, UUID(response.json()["request_id"]))
        assert event.attempt_count == 1 and event.retry_count == 0
        assert event.fallback_model is None and event.outcome == "failed"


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


@pytest.mark.parametrize(
    "source",
    [
        "gateway_deadline",
        "sdk_read_timeout",
        pytest.param(408, id="upstream_408"),
        pytest.param(504, id="upstream_504"),
    ],
)
def test_endpoint_sdk_ambiguous_timeout_is_terminal(monkeypatch, caplog, source):
    settings = config(ai_total_timeout_seconds=1, ai_provider_timeout_seconds=0.75)
    request_started = monotonic()
    elapsed_before_provider = 0.5
    remaining = settings.ai_total_timeout_seconds - elapsed_before_provider
    # Fix the time spent before the attempt while leaving asyncio's real timer active.
    monkeypatch.setattr(ai, "monotonic", lambda: request_started)
    monkeypatch.setattr(ai, "settings", lambda: settings)
    monkeypatch.setattr(
        gateway_module, "monotonic", lambda: request_started + elapsed_before_provider
    )

    gateway_timeouts = []
    requests = []
    completed = []
    cancelled = False
    real_client = genai.Client

    def track_timeout(seconds):
        gateway_timeouts.append(seconds)
        return asyncio.timeout(seconds)

    monkeypatch.setattr(
        gateway_module,
        "asyncio",
        SimpleNamespace(timeout=track_timeout, sleep=asyncio.sleep),
    )

    async def mock_transport(request):
        nonlocal cancelled
        requests.append((request.url.path, request.extensions["timeout"]))
        if source == "gateway_deadline":
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled = True
                raise
        if source == "sdk_read_timeout":
            raise httpx2.ReadTimeout(PROVIDER_MARKER)
        return httpx2.Response(
            source, json={"error": {"code": source, "message": PROVIDER_MARKER}}
        )

    async def run():
        async with httpx2.AsyncClient(
            transport=httpx2.MockTransport(mock_transport)
        ) as transport:

            def create(**kwargs):
                kwargs["http_options"].httpx_async_client = transport
                return real_client(**kwargs)

            monkeypatch.setattr(genai, "Client", create)
            provider = GeminiProvider(KEY_MARKER)
            gateway = Gateway(settings, provider)
            api = FastAPI()
            api.include_router(ai.router, prefix="/api/v1")
            api.dependency_overrides[get_gateway] = lambda: gateway
            api.dependency_overrides[get_db] = object
            user = SimpleNamespace(id=uuid4())
            api.dependency_overrides[current_user] = lambda: user
            monkeypatch.setattr(ai_usage, "reserve", lambda *_: True)
            monkeypatch.setattr(
                ai_usage, "finish", lambda db, audit, latency: completed.append(audit)
            )

            try:
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=api), base_url="https://testserver"
                ) as client:
                    return await client.post(
                        URL, json={"task": "general", "input": PROMPT}
                    )
            finally:
                await provider.aclose()

    caplog.set_level(logging.INFO, logger="uvicorn.error.researchos.ai")
    response = asyncio.run(asyncio.wait_for(run(), timeout=5))

    assert cancelled is (source == "gateway_deadline")
    assert gateway_timeouts == [remaining]
    assert len(requests) == 1
    path, timeouts = requests[0]
    assert path == f"/v1/models/{PRIMARY}:generateContent"
    assert timeouts == dict.fromkeys(("connect", "read", "write", "pool"), remaining)
    (audit,) = completed
    assert audit.outcome == "ambiguous" and audit.fault is Fault.AMBIGUOUS
    assert audit.attempts == 1 and audit.retries == 0 and audit.fallback_model is None
    assert response.status_code == 504
    assert response.json() == {
        "request_id": str(audit.request_id),
        "error": {"code": "ambiguous_timeout", "message": Fault.AMBIGUOUS.message},
    }
    assert "ai_request" in caplog.text
    for marker in (PROMPT, KEY_MARKER, PROVIDER_MARKER):
        assert marker not in response.text and marker not in caplog.text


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
        assert event.primary_model == PRIMARY
        assert event.provider_model == model_ids[-1]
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
    jitter_ranges = []

    async def pause(seconds):
        pauses.append(seconds)

    def jitter(low, high):
        jitter_ranges.append((low, high))
        return high

    monkeypatch.setattr("app.services.ai.gateway.asyncio.sleep", pause)
    monkeypatch.setattr("app.services.ai.gateway.uniform", jitter)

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
        assert jitter_ranges == [(0.025, 0.05), (0.05, 0.1)]

        audit = RequestUsage(uuid4(), uuid4(), Task.GENERAL, Tier.FAST, monotonic())
        provider = FakeGemini(AIError(Fault.UPSTREAM, transient=True, retry_after=10))
        with pytest.raises(AIError) as deadline:
            await Gateway(config(), provider).generate(audit, "test")
        assert deadline.value.fault is Fault.DEADLINE and len(provider.calls) == 1

    asyncio.run(run())


def test_deadline_rejects_a_late_provider_result(monkeypatch):
    now = 0.0
    monkeypatch.setattr("app.services.ai.gateway.monotonic", lambda: now)

    async def late():
        nonlocal now
        now = 2.1
        return success()

    async def run():
        audit = RequestUsage(uuid4(), uuid4(), Task.GENERAL, Tier.FAST, now)
        fake = FakeGemini(late)
        with pytest.raises(AIError) as timed_out:
            await Gateway(config(), fake).generate(audit, "test")
        assert timed_out.value.fault is Fault.DEADLINE
        assert audit.tokens == success().usage
        assert len(fake.calls) == 1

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
    client, account, engine, gateway, monkeypatch
):
    fake = FakeGemini()
    gateway(fake)
    _, headers = authenticate(client, account)

    def fail(db, audit, latency_ms):
        db.execute(
            update(AIUsage)
            .where(AIUsage.request_id == audit.request_id)
            .values(outcome="succeeded")
        )
        raise OperationalError("interrupted", {}, RuntimeError(PROVIDER_MARKER))

    with monkeypatch.context() as patch:
        patch.setattr(ai_usage, "finish", fail)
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
    recovered = client.post(
        URL, headers=headers, json={"task": "general", "input": PROMPT}
    )
    assert recovered.status_code == 200 and len(fake.calls) == 2
    with Session(engine) as db:
        surviving = db.get(AIUsage, UUID(response.json()["request_id"]))
        assert surviving.outcome == "running" and surviving.completed_at is None
        assert (
            db.get(AIUsage, UUID(recovered.json()["request_id"])).outcome == "succeeded"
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


@pytest.mark.parametrize(
    ("task", "tier", "setting", "default"),
    [
        ("general", "fast", "gemini_model_fast", PRIMARY),
        ("summarize", "fast", "gemini_model_fast", PRIMARY),
        ("analyze", "reasoning", "gemini_model_reasoning", REASONING),
    ],
)
def test_task_routing_uses_configured_provider_model(
    client,
    account,
    engine,
    gateway,
    task,
    tier,
    setting,
    default,
):
    owner, headers = authenticate(client, account)
    known_ids = []
    for model in (default, "gemini-fixture-reconfigured"):
        provider = FakeGemini()
        gateway(provider, **{setting: model})
        response = client.post(
            URL, headers=headers, json={"task": task, "input": PROMPT}
        )
        assert response.status_code == 200
        body = response.json()
        assert body["model"] == tier
        assert body["model_metadata"] == {"provider": "gemini", "fallback_used": False}
        assert provider.calls[0]["model_id"] == model
        known_ids.append(UUID(body["request_id"]))
        with Session(engine) as db:
            row = db.get(AIUsage, known_ids[-1])
            assert (row.user_id, row.task, row.logical_model) == (owner, task, tier)
            assert row.provider_model == row.primary_model == model
            assert row.provider_model_version == model + "-version"
    assert known_ids[0] != known_ids[1]
    with Session(engine) as db:
        assert db.get(AIUsage, known_ids[0]).provider_model == default


def test_disabled_gateway_never_calls_provider(client, account, engine, gateway):
    fake = FakeGemini()
    gateway(fake, ai_gateway_enabled=False, gemini_api_key=KEY_MARKER)
    user_id, headers = authenticate(client, account)
    response = client.post(
        URL, headers=headers, json={"task": "general", "input": PROMPT}
    )
    assert (
        response.status_code == 503
        and response.json()["error"]["code"] == "provider_unavailable"
    )
    assert fake.calls == []
    with Session(engine) as db:
        event = db.get(AIUsage, UUID(response.json()["request_id"]))
        assert (event.user_id, event.primary_model, event.attempt_count) == (
            user_id,
            PRIMARY,
            0,
        )
        assert event.provider_model is None


def test_environment_model_options_validate_and_enforce_global_bounds(monkeypatch):
    options = {
        "max_input_chars": 50_000,
        "max_output_tokens": 2_000,
        "timeout_seconds": 60,
    }
    monkeypatch.setenv("GEMINI_MODEL_OPTIONS", json.dumps({PRIMARY: options}))
    validated = Settings(
        _env_file=None,
        postgres_password="fixture",
        jwt_secret="fixture-secret-only-for-local-testing",
        gemini_model_fast=PRIMARY,
        gemini_model_fast_fallback=FALLBACK,
        ai_max_input_chars=150,
        ai_max_output_tokens=40,
        ai_provider_timeout_seconds=20,
        ai_total_timeout_seconds=24,
    )
    deployment = Gateway(validated, None).router.route(Task.GENERAL)[1][0]
    assert (
        deployment.max_input_chars,
        deployment.max_output_tokens,
        deployment.timeout_seconds,
    ) == (150, 40, 20)
    monkeypatch.setenv("GEMINI_MODEL_OPTIONS", "{broken-json")
    with pytest.raises(
        ValidationError, match="GEMINI_MODEL_OPTIONS must be a JSON object"
    ):
        Settings(
            _env_file=None,
            postgres_password="fixture",
            jwt_secret="fixture-secret-only-for-local-testing",
            gemini_api_key=KEY_MARKER,
        )


@pytest.mark.parametrize("code", [401, 403, 404, 408, 504, 400, 409])
def test_sdk_terminal_failures_do_not_retry_or_fall_back(code):
    error = classify_api_error(errors.APIError(code, {"message": PROVIDER_MARKER}))

    async def run():
        fake = FakeGemini(error)
        audit = RequestUsage(uuid4(), uuid4(), Task.GENERAL, Tier.FAST, monotonic())
        with pytest.raises(AIError) as result:
            await Gateway(config(), fake).generate(audit, "test")
        assert [call["model_id"] for call in fake.calls] == [PRIMARY]
        assert result.value.fault is (
            Fault.AMBIGUOUS
            if code in (408, 504)
            else Fault.UNAVAILABLE
            if code in (401, 403, 404)
            else Fault.UPSTREAM
        )
        assert PROVIDER_MARKER not in str(result.value)

    asyncio.run(run())


def test_retry_wait_and_provider_attempts_share_one_monotonic_budget(monkeypatch):
    now = 0.0
    delays = []

    async def wait(delay):
        nonlocal now
        delays.append(delay)
        now += delay

    async def primary_throttled():
        nonlocal now
        now += 0.55
        raise AIError(Fault.RATE_LIMIT, transient=True, retry_after=0.2)

    async def primary_retry_failed():
        nonlocal now
        now += 0.18
        raise AIError(Fault.UPSTREAM, transient=True)

    monkeypatch.setattr("app.services.ai.gateway.monotonic", lambda: now)
    monkeypatch.setattr("app.services.ai.gateway.asyncio.sleep", wait)

    async def run():
        audit = RequestUsage(uuid4(), uuid4(), Task.GENERAL, Tier.FAST, now)
        fake = FakeGemini(primary_throttled, primary_retry_failed, success(FALLBACK))
        router = Gateway(
            config(ai_total_timeout_seconds=1, ai_provider_timeout_seconds=0.8), fake
        )
        assert await router.generate(audit, "test") == OUTPUT
        assert [call["model_id"] for call in fake.calls] == [PRIMARY, PRIMARY, FALLBACK]
        assert [call["timeout"] for call in fake.calls] == pytest.approx(
            [0.8, 0.25, 0.07]
        )
        assert delays == [0.2, 0]

        fake = FakeGemini()
        now_before_dispatch = RequestUsage(
            uuid4(), uuid4(), Task.GENERAL, Tier.FAST, now - 1.1
        )
        with pytest.raises(AIError) as expired:
            await Gateway(
                config(ai_total_timeout_seconds=1, ai_provider_timeout_seconds=0.8),
                fake,
            ).generate(
                now_before_dispatch,
                "test",
            )
        assert expired.value.fault is Fault.DEADLINE and fake.calls == []

    asyncio.run(run())


def test_fallback_policy_can_disable_another_attempt():
    async def run():
        audit = RequestUsage(uuid4(), uuid4(), Task.GENERAL, Tier.FAST, monotonic())
        fake = FakeGemini(AIError(Fault.UPSTREAM, transient=True))
        gateway = Gateway(config(ai_max_retries=0, ai_max_fallbacks=0), fake)
        with pytest.raises(AIError) as failure:
            await gateway.generate(audit, "test")
        assert failure.value.fault is Fault.UPSTREAM
        assert len(fake.calls) == 1 and audit.fallback_model is None

    asyncio.run(run())


def test_http_saturation_and_slot_recovery(client, account, gateway):
    entered, release = Event(), Event()

    async def hold():
        entered.set()
        assert await asyncio.to_thread(release.wait, 2)
        return success()

    fake = FakeGemini(hold)
    gateway(
        fake,
        ai_max_concurrent_requests=1,
        ai_total_timeout_seconds=6,
        ai_provider_timeout_seconds=5,
    )
    _, headers = authenticate(client, account)

    def submit():
        return client.post(
            URL, headers=headers, json={"task": "general", "input": PROMPT}
        )

    with ThreadPoolExecutor(max_workers=2) as workers:
        inflight = workers.submit(submit)
        try:
            assert entered.wait(1)
            saturated = submit()
            assert (
                saturated.status_code == 429
                and saturated.json()["error"]["code"] == "gateway_busy"
            )
        finally:
            release.set()
        assert inflight.result().status_code == 200
    assert submit().status_code == 200 and len(fake.calls) == 2


@pytest.mark.parametrize("fault", [Fault.UNAVAILABLE, Fault.AMBIGUOUS])
def test_failed_or_timed_out_attempt_releases_slot(
    client, account, engine, gateway, fault
):
    async def stall():
        await asyncio.Event().wait()

    fake = FakeGemini(stall if fault is Fault.AMBIGUOUS else AIError(fault))
    gateway(fake, ai_max_concurrent_requests=1, ai_provider_timeout_seconds=0.05)
    _, headers = authenticate(client, account)
    request = {"task": "general", "input": PROMPT}
    failure = client.post(URL, headers=headers, json=request)
    assert failure.status_code == fault.status
    assert client.post(URL, headers=headers, json=request).status_code == 200
    assert len(fake.calls) == 2
    with Session(engine) as db:
        row = db.get(AIUsage, UUID(failure.json()["request_id"]))
        assert row.outcome == ("ambiguous" if fault is Fault.AMBIGUOUS else "failed")
        assert (
            row.latency_ms >= row.provider_latency_ms and row.completed_at is not None
        )
        assert (
            row.error_code == fault.code
            and row.retry_count == 0
            and row.attempt_count == 1
        )


def test_project_existence_and_ownership_are_checked_even_without_context(
    client, account, engine, gateway
):
    fake = FakeGemini()
    gateway(fake)
    owner, owner_headers = authenticate(client, account)
    outsider, outsider_headers = authenticate(
        client, account, "context-outsider@example.org"
    )
    saved = client.post(
        "/api/v1/projects",
        headers=owner_headers,
        json={"name": "Owned Record", "description": "Owner Fixture"},
    )
    assert saved.status_code == 201
    project_id = saved.json()["id"]
    unknown = str(uuid4())
    event_ids = []
    for key in (project_id, unknown):
        for include in (True, False):
            response = client.post(
                URL,
                headers=outsider_headers,
                json={
                    "task": "general",
                    "input": PROMPT,
                    "project_id": key,
                    "include_project_context": include,
                },
            )
            assert response.status_code == 404
            data = response.json()
            assert data["error"]["code"] == "project_not_found"
            event_ids.append(UUID(data["request_id"]))
    assert fake.calls == []
    response = client.post(
        URL,
        headers=owner_headers,
        json={
            "task": "general",
            "input": PROMPT,
            "project_id": project_id,
        },
    )
    assert response.status_code == 200 and fake.calls[0]["content"] == PROMPT
    owned_event = UUID(response.json()["request_id"])
    assert (
        client.get(
            "/api/v1/ai/usage/" + str(owned_event), headers=outsider_headers
        ).status_code
        == 404
    )
    spoof = client.post(
        URL,
        headers=outsider_headers,
        json={
            "task": "general",
            "input": PROMPT,
            "user_id": str(owner),
        },
    )
    assert spoof.status_code == 422 and len(fake.calls) == 1
    with Session(engine) as db:
        assert db.get(AIUsage, owned_event).user_id == owner
        assert all(db.get(AIUsage, req).user_id == outsider for req in event_ids)
        assert len(db.scalars(select(AIUsage)).all()) == 5


def test_failed_reservation_prevents_generation(
    client, account, engine, gateway, monkeypatch
):
    fake = FakeGemini()
    gateway(fake)
    _, headers = authenticate(client, account)

    def fail(*args):
        raise OperationalError("interrupted", {}, RuntimeError(PROVIDER_MARKER))

    monkeypatch.setattr(ai_usage, "reserve", fail)
    response = client.post(
        URL, headers=headers, json={"task": "general", "input": PROMPT}
    )
    assert (
        response.status_code == 503
        and response.json()["error"]["code"] == "usage_unavailable"
    )
    assert fake.calls == [] and PROVIDER_MARKER not in response.text
    with Session(engine) as db:
        assert db.get(AIUsage, UUID(response.json()["request_id"])) is None


def test_quota_rotates_at_utc_midnight_and_fallback_shares_reservation(
    client,
    account,
    engine,
    gateway,
    monkeypatch,
):
    now = datetime(2031, 6, 18, 23, 59, 59, tzinfo=UTC)

    class Clock:
        @staticmethod
        def now(zone):
            return now.astimezone(zone)

    monkeypatch.setattr(ai_usage, "datetime", Clock)
    failure = AIError(Fault.UPSTREAM, transient=True)
    fake = FakeGemini(failure, failure, success(FALLBACK))
    gateway(fake, ai_daily_request_limit_per_user=1)
    owner, headers = authenticate(client, account)
    data = {"task": "general", "input": PROMPT}
    first = client.post(URL, headers=headers, json=data)
    assert first.status_code == 200
    assert first.json()["model_metadata"] == {
        "provider": "gemini",
        "fallback_used": True,
    }
    same_day = client.post(URL, headers=headers, json=data)
    assert (
        same_day.status_code == 429
        and same_day.json()["error"]["code"] == "daily_quota_exceeded"
    )
    assert len(fake.calls) == 3
    now += timedelta(seconds=1)
    assert client.post(URL, headers=headers, json=data).status_code == 200
    with Session(engine) as db:
        reservations = db.scalars(
            select(AIDailyQuota)
            .where(AIDailyQuota.user_id == owner)
            .order_by(AIDailyQuota.day)
        ).all()
        assert [(item.day.day, item.count) for item in reservations] == [
            (18, 1),
            (19, 1),
        ]
        events = db.scalars(select(AIUsage).where(AIUsage.user_id == owner)).all()
        assert len(events) == len({item.request_id for item in events}) == 3


def test_user_delete_cascades_owned_usage_and_quota_only(
    client, account, engine, gateway
):
    gateway(FakeGemini(), ai_daily_request_limit_per_user=1)
    deleted, headers = authenticate(client, account)
    retained, other = authenticate(client, account, "keep-records@example.org")
    for auth in (headers, other):
        response = client.post(
            URL, headers=auth, json={"task": "general", "input": PROMPT}
        )
        assert response.status_code == 200
    with Session(engine) as db:
        db.execute(delete(User).where(User.id == deleted))
        db.commit()
        assert db.scalars(select(AIUsage.user_id)).all() == [retained]
        assert db.scalars(select(AIDailyQuota.user_id)).all() == [retained]


def test_fallback_pricing_uses_observed_attempt_and_decimal_precision(
    client, account, engine, gateway
):
    gateway(
        FakeGemini(AIError(Fault.UPSTREAM, transient=True), success(FALLBACK)),
        ai_max_retries=0,
        ai_pricing_revision="release-rates-v1",
        gemini_model_options={
            PRIMARY: {
                "pricing": {
                    "input_per_million": "4",
                    "output_per_million": "10",
                    "cached_input_per_million": "1",
                }
            },
            FALLBACK: {
                "pricing": {
                    "input_per_million": "0.12345678",
                    "output_per_million": "0.00001234",
                    "cached_input_per_million": "0.00000011",
                }
            },
        },
    )
    _, headers = authenticate(client, account)
    response = client.post(
        URL, headers=headers, json={"task": "general", "input": PROMPT}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["estimated_cost"] == {
        "amount": "0.000009876915",
        "currency": "USD",
        "pricing_revision": "release-rates-v1",
    }
    assert data["model"] == "fast" and data["model_metadata"]["fallback_used"]
    with Session(engine) as db:
        row = db.get(AIUsage, UUID(data["request_id"]))
        assert (row.primary_model, row.provider_model, row.fallback_model) == (
            PRIMARY,
            FALLBACK,
            FALLBACK,
        )
        assert row.estimated_cost == Decimal("0.000009876915")


def test_cost_preserves_zero_and_rejects_incomplete_or_inconsistent_usage():
    cfg = config(
        ai_pricing_revision="valid",
        gemini_model_options={
            PRIMARY: {
                "pricing": {
                    "input_per_million": "0.12345678",
                    "output_per_million": "0.00000004",
                }
            }
        },
    )
    deployment = Gateway(cfg, None).router.route(Task.GENERAL)[1][0]
    zero = TokenUsage(input_tokens=0, output_tokens=0, total_tokens=0)
    assert estimate_cost(zero, deployment, "valid").amount == Decimal(0)
    assert estimate_cost(zero, None, None).amount is None
    for tokens in (
        TokenUsage(),
        TokenUsage(
            input_tokens=1, output_tokens=1, cached_input_tokens=1, total_tokens=2
        ),
        TokenUsage(input_tokens=1, output_tokens=1, total_tokens=3),
        TokenUsage(input_tokens=1, output_tokens=1, total_tokens=4, reasoning_tokens=1),
    ):
        assert estimate_cost(tokens, deployment, "valid").amount is None


@pytest.mark.parametrize(
    ("transport_error", "expected", "transient"),
    [
        (httpx2.ConnectError, Fault.UPSTREAM, True),
        (httpx2.ReadError, Fault.AMBIGUOUS, False),
        (httpx2.WriteTimeout, Fault.AMBIGUOUS, False),
    ],
)
def test_gemini_recognizes_pre_send_and_ambiguous_transport_failures(
    monkeypatch,
    transport_error,
    expected,
    transient,
):
    async def request(**kwargs):
        raise transport_error(f"{PROVIDER_MARKER} {KEY_MARKER} {PROMPT} {OUTPUT}")

    async def run():
        provider = GeminiProvider(KEY_MARKER)
        monkeypatch.setattr(provider.aio.models, "generate_content", request)
        try:
            with pytest.raises(AIError) as error:
                await provider.generate(
                    model_id=PRIMARY,
                    content=PROMPT,
                    system_instruction="fixture",
                    timeout=1,
                    output_limit=8,
                )
            assert error.value.fault is expected and error.value.transient is transient
            assert all(
                secret not in str(error.value)
                for secret in (PROVIDER_MARKER, KEY_MARKER, PROMPT, OUTPUT)
            )
        finally:
            await provider.aclose()

    asyncio.run(run())


def test_gateway_errors_and_logs_redact_prompt_output_provider_and_credentials(
    client,
    account,
    gateway,
    engine,
    caplog,
):
    fake = FakeGemini()
    gateway(fake, gemini_api_key=KEY_MARKER)
    _, headers = authenticate(client, account)
    auth_header = headers["Authorization"]
    raw_error = errors.APIError(
        401,
        {"message": f"{PROVIDER_MARKER} {KEY_MARKER} {auth_header} {OUTPUT} {PROMPT}"},
    )
    fake.steps.extend([success(), raw_error])
    with caplog.at_level(logging.INFO, logger="uvicorn.error.researchos.ai"):
        okay = client.post(
            URL, headers=headers, json={"task": "general", "input": PROMPT}
        )
        failure = client.post(
            URL, headers=headers, json={"task": "general", "input": PROMPT}
        )
    assert okay.status_code == 200 and okay.json()["output"] == OUTPUT
    assert (
        failure.status_code == 502
        and failure.json()["error"]["code"] == "upstream_error"
    )
    assert len(fake.calls) == 2
    assert "ai_attempt" in caplog.text and "ai_request" in caplog.text
    with Session(engine) as db:
        row = db.get(AIUsage, UUID(failure.json()["request_id"]))
        ledger_fields = repr(
            [getattr(row, column.name) for column in row.__table__.columns]
        )
    for secret in (
        PROVIDER_MARKER,
        KEY_MARKER,
        auth_header,
        auth_header.split()[1],
        OUTPUT,
        PROMPT,
    ):
        assert (
            secret not in failure.text
            and secret not in ledger_fields
            and secret not in caplog.text
        )
    assert PRIMARY not in failure.text


def test_gateway_access_scrubs_query_without_changing_other_access_records():
    filter_ = GatewayAccessFilter()
    for path in (URL, URL + "/", "/api/v1/projects"):
        record = logging.LogRecord(
            "uvicorn.access",
            logging.INFO,
            "",
            1,
            '%s - "%s %s HTTP/%s" %d',
            ("127.0.0.1", "POST", path + "?fixture=" + KEY_MARKER, "1.1", 401),
            None,
        )
        assert filter_.filter(record)
        assert (KEY_MARKER in record.getMessage()) is (path == "/api/v1/projects")
        assert path in record.getMessage() and "401" in record.getMessage()


def test_provider_lifecycle_exception_logs_exclude_credentials(monkeypatch, caplog):
    from app import main

    monkeypatch.setattr(main, "settings", lambda: config(gemini_api_key=KEY_MARKER))

    class BrokenClose:
        async def aclose(self):
            raise RuntimeError(KEY_MARKER + PROVIDER_MARKER)

    def broken_init(_):
        raise RuntimeError(KEY_MARKER + PROVIDER_MARKER)

    async def run():
        monkeypatch.setattr(main, "GeminiProvider", broken_init)
        async with main.lifespan(main.app):
            assert main.app.state.ai_gateway.provider is None
        monkeypatch.setattr(main, "GeminiProvider", lambda _: BrokenClose())
        async with main.lifespan(main.app):
            assert main.app.state.ai_gateway.provider is not None

    asyncio.run(run())
    assert (
        "ai_provider_init_failed" in caplog.text
        and "ai_provider_close_failed" in caplog.text
    )
    assert KEY_MARKER not in caplog.text and PROVIDER_MARKER not in caplog.text
