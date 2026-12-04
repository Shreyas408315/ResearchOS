import json
import re
from dataclasses import asdict
from time import monotonic, perf_counter
from types import SimpleNamespace
from uuid import uuid4

from google.genai import types

from app.core.config import Settings
from app.evaluation.dataset import Benchmark
from app.evaluation.query_rewriting import ALTERNATE_LIMIT, Decision, STRATEGIES, choose_queries, normalize, prompt
from app.evaluation.retrieval import VectorSnapshot, stable_id
from app.schemas.ai import TokenUsage
from app.services.ai.catalog import Task
from app.services.ai.errors import AIError, Fault
from app.services.ai.gateway import Gateway
from app.services.ai.providers.base import ProviderResult
from app.services.ai.providers.gemini import GeminiProvider
from app.services.ai.usage import RequestUsage
from app.services.research_embeddings import Embedder, EmbeddingFailure, question_input, validate_vector

TERMINAL_AVAILABILITY = {Fault.UNAVAILABLE, Fault.RATE_LIMIT, Fault.AMBIGUOUS, Fault.DEADLINE}


class StructuredRewriteModels:
    def __init__(self, models):
        self.models = models

    async def generate_content(self, *, model, contents, config: types.GenerateContentConfig):
        structured = config.model_copy(update={
            "response_mime_type": "application/json",
            "response_json_schema": {
                "type": "object",
                "properties": {
                    "queries": {"type": "array", "items": {"type": "string"},
                                "minItems": 1, "maxItems": ALTERNATE_LIMIT},
                },
                "required": ["queries"],
                "additionalProperties": False,
            },
        })
        return await self.models.generate_content(model=model, contents=contents, config=structured)


class RewriteGeminiProvider(GeminiProvider):
    def __init__(self, api_key: str):
        super().__init__(api_key)
        session = self.aio
        self.embedding_models = session.models
        # Use the production adapter and SDK session with a rewrite-only response format.
        self.aio = SimpleNamespace(models=StructuredRewriteModels(session.models), aclose=session.aclose)


class MockRewriteProvider:
    async def generate(self, *, model_id, content, system_instruction, timeout, output_limit):
        original = json.loads(content.split("Question data: ", 1)[1])
        normalized = normalize(original)
        # The fixture never sees documents, relevance judgments or candidate rankings.
        compact = re.sub(r"\bthe ", "", normalized)
        alternatives = list(dict.fromkeys([compact, normalized]))
        requested = alternatives[:1] if "one concise search query" in content else alternatives
        return ProviderResult(json.dumps({"queries": requested}), model_id, TokenUsage(), 0)


def gateway_config(config: Settings, gateway: Gateway) -> dict:
    tier, deployments = gateway.router.route(Task.GENERAL)
    return {
        "task": Task.GENERAL, "tier": tier, "api_version": "v1",
        "models": [
            {"id": item.model_id, "timeout_s": item.timeout_seconds, "max_input_chars": item.max_input_chars,
             "max_output_tokens": item.max_output_tokens, "pricing_configured": item.pricing is not None}
            for item in deployments
        ],
        "total_timeout_s": config.ai_total_timeout_seconds,
        "max_retries": config.ai_max_retries, "max_fallbacks": config.ai_max_fallbacks,
    }


class Capture:
    def __init__(self, config: Settings, gateway: Gateway, embedder: Embedder | None, mode: str):
        self.config = config
        self.gateway = gateway
        self.embedder = embedder
        self.mode = mode
        self.generation_stopped = False
        self.embedding_stopped = False
        self.consecutive_upstream_failures = 0
        self.vectors: dict[str, list[float]] = {}

    async def generate(self, benchmark, question, original, strategy, events):
        if self.generation_stopped or self.embedding_stopped:
            raise AIError(Fault.UNAVAILABLE)
        tier, deployments = self.gateway.router.route(Task.GENERAL)
        audit = RequestUsage(
            uuid4(), stable_id(benchmark, "user", question.scope), Task.GENERAL, tier, monotonic(),
            primary_model=deployments[0].model_id if deployments else None,
        )
        fault = None
        try:
            output = await self.gateway.generate(audit, prompt(original, strategy))
            self.consecutive_upstream_failures = 0
            return output
        except AIError as exc:
            fault = exc.fault
            if self.mode == "live":
                self.consecutive_upstream_failures = (
                    self.consecutive_upstream_failures + 1 if fault is Fault.UPSTREAM else 0
                )
                self.generation_stopped = fault in TERMINAL_AVAILABILITY or self.consecutive_upstream_failures >= 2
            raise
        except Exception:
            fault = Fault.UPSTREAM
            raise AIError(fault) from None
        finally:
            audit.complete(fault, self.config.ai_pricing_revision)
            events.append({
                "model": audit.deployment.model_id if audit.deployment else None,
                "provider_model_version": audit.provider_model_version,
                "attempts": audit.attempts, "retries": audit.retries, "fallback_model": audit.fallback_model,
                "outcome": audit.outcome, "fault": fault.code if fault else None, "latency_ms": audit.latency_ms(),
                "provider_latency_ms": audit.provider_latency_ms, "usage": audit.tokens.model_dump(),
                "estimated_cost": audit.cost.model_dump(mode="json"),
            })

    async def query_vectors(self, question, decision, saved):
        additions = tuple(value for value in decision.queries if value != question.question and value not in self.vectors)
        started = perf_counter()
        attempted = False
        if additions:
            if self.mode == "mock":
                # This tests pipeline execution only. The reference vector is not a Gemini rewrite embedding.
                self.vectors.update(dict.fromkeys(additions, saved[question.id]))
            elif self.embedder is None or self.embedding_stopped:
                raise EmbeddingFailure("embedding_unavailable")
            else:
                attempted = True
                try:
                    vectors = await self.embedder.embed_many([question_input(value) for value in additions])
                    if len(vectors) != len(additions):
                        raise EmbeddingFailure("invalid_embedding")
                    self.vectors.update({
                        value: validate_vector(vector, self.config.research_embedding_dimensions)
                        for value, vector in zip(additions, vectors, strict=True)
                    })
                except EmbeddingFailure:
                    self.embedding_stopped = True
                    return False, 1, len(additions), (perf_counter() - started) * 1000
        return True, int(attempted), len(additions) if attempted else 0, (perf_counter() - started) * 1000

    async def collect(self, benchmark: Benchmark, snapshot: VectorSnapshot) -> dict:
        rows = {}
        for index, question in enumerate(benchmark.questions, 1):
            rows[question.id] = {}
            for strategy in STRATEGIES[1:]:
                events = []

                async def generate(original, method):
                    return await self.generate(benchmark, question, original, method, events)

                stopped = self.generation_stopped or self.embedding_stopped
                decision = await choose_queries(question.question, strategy, generate)
                try:
                    ok, embedding_requests, embedded_queries, embedding_ms = await self.query_vectors(
                        question, decision, snapshot.queries,
                    )
                except EmbeddingFailure:
                    ok, embedding_requests, embedded_queries, embedding_ms = False, 0, 0, 0.0
                effective = decision if ok else Decision(
                    (question.question,), "embedding_unavailable", decision.elapsed_ms,
                )
                rows[question.id][strategy] = {
                    **asdict(effective), "validated_queries": list(decision.queries),
                    "generation": events, "embedding_requests": embedding_requests,
                    "embedded_queries": embedded_queries, "embedding_ms": embedding_ms,
                    "provider_capture_stopped": stopped and strategy != "normalization",
                }
            if index % 9 == 0:
                attempts = sum(event["attempts"] for case in rows.values() for data in case.values()
                               for event in data["generation"])
                print(f"Prepared {index}/{len(benchmark.questions)} cases. Gateway attempts: {attempts}.", flush=True)
        return {
            "source": self.mode, "gateway": gateway_config(self.config, self.gateway),
            "json_envelope": "bare_or_one_json_fence",
            "sdk_json_schema": self.mode == "live" and self.embedder is not None,
            "live_capture_stopped": self.generation_stopped or self.embedding_stopped, "rows": rows,
            "vectors": self.vectors if self.mode == "live" else {},
        }
