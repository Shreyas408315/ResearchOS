import json
from time import monotonic
from uuid import UUID, uuid4

from app.core.config import Settings
from app.evaluation.context_compression import Source
from app.evaluation.dataset import Answerability, Question
from app.repositories.research import Passage
from app.schemas.ai import TokenUsage
from app.services.ai.catalog import Task, Tier
from app.services.ai.gateway import Gateway
from app.services.ai.providers.base import ProviderResult
from app.services.ai.usage import RequestUsage
from app.services.research_grounding import build_prompt, quote_in_passage, validate_answer

FIXTURE_MODEL = "gemini-compression-fixture"


def fixture_settings(config: Settings) -> Settings:
    return config.model_copy(update={
        "ai_gateway_enabled": True, "ai_task_analyze_model": Tier.REASONING,
        "gemini_model_reasoning": FIXTURE_MODEL, "gemini_model_reasoning_fallback": None,
        "gemini_model_options": {},
    })


class FixtureProvider:
    def __init__(self, response):
        self.response = response

    async def generate(self, *, model_id, content, system_instruction, timeout, output_limit):
        return ProviderResult(self.response(content), model_id, TokenUsage(), 0)


async def gateway_fixture(config: Settings, owner: UUID, prompt: str, response):
    gateway = Gateway(config, FixtureProvider(response))
    tier, models = gateway.router.route(Task.ANALYZE)
    audit = RequestUsage(uuid4(), owner, Task.ANALYZE, tier, monotonic(), primary_model=models[0].model_id)
    output = await gateway.generate(audit, prompt)
    return output, audit.attempts


def visible_facts(question: Question, contents: dict[str, str]) -> set[str]:
    return {fact.id for fact in question.facts if any(
        quote_in_passage(fact.excerpt, contents.get(key, "")) for key in fact.supports
    )}


def prepare_prompt(question: str, passages: tuple[Passage, ...], limit: int):
    output, items = build_prompt(question, list(passages), limit)
    if tuple(item.id for item in items.values()) != tuple(item.id for item in passages):
        raise ValueError("Grounded context assembly omitted a frozen passage.")
    return output, items


def fixture_response(question: Question, keys: dict[int, str], prompt: str) -> str:
    # This fixture uses only the published Stage 1 annotations and quotes visible
    # in the production prompt. It exercises the validator, rather than modeling quality.
    payload = json.loads(prompt[prompt.index("\n{") + 1:])
    if payload["question"] != question.question:
        raise ValueError("Fixture received the wrong question.")
    claims = []
    for fact in question.facts:
        support = next((row for row in payload["evidence"] if keys[row["reference"]] in fact.supports
                        and quote_in_passage(fact.excerpt, row["text"])), None)
        if support is not None:
            claims.append({"text": fact.statement, "evidence": [
                {"reference": support["reference"], "quote": fact.excerpt},
            ]})
    status = "answered"
    missing = None
    if not claims:
        status = "insufficient_evidence"
    elif question.answerability is Answerability.PARTIAL or len(claims) < len(question.facts):
        status = "partially_answered"
        missing = "The fixture does not establish all requested facts."
    return json.dumps({"status": status, "claims": claims, "missing": missing})


def validate_frozen_answer(output, compressed_map, original_map):
    answer = validate_answer(output, compressed_map)
    frozen = validate_answer(output, original_map)
    if answer.citations != frozen.citations:
        raise ValueError("Grounded answer citations diverged from the frozen original.")
    return answer


async def testable_answer(
    config: Settings, question: Question, sources: tuple[Source, ...], prompt: str,
    compressed_map: dict[int, Passage], original_map: dict[int, Passage],
) -> dict | None:
    if question.answerability is Answerability.AMBIGUOUS:
        return None
    key_by_reference = {number: source.key for number, source in enumerate(sources, 1)}
    output, attempts = await gateway_fixture(
        config, sources[0].owner_id, prompt, lambda content: fixture_response(question, key_by_reference, content),
    )
    accepted = validate_frozen_answer(output, compressed_map, original_map)
    parsed = json.loads(output)
    facts = sum(item["text"] in {fact.statement for fact in question.facts} for item in parsed["claims"])
    citations = 0
    correct = 0
    for claim in parsed["claims"]:
        for item in claim["evidence"]:
            citations += 1
            correct += any(
                claim["text"] == fact.statement and item["quote"] == fact.excerpt
                and key_by_reference[item["reference"]] in fact.supports for fact in question.facts
            )
    expected = {
        Answerability.ANSWERABLE: "answered", Answerability.PARTIAL: "partially_answered",
        Answerability.UNANSWERABLE: "insufficient_evidence",
    }[question.answerability]
    return {
        "status": accepted.status, "expected_fixture_status": expected, "status_matches": accepted.status == expected,
        "claims": len(parsed["claims"]), "supported_fixture_claims": facts, "gold_facts": len(question.facts),
        "evidence_citations": citations, "correct_fixture_citations": correct, "invalid_citations": 0,
        "citations": [item.model_dump(mode="json") for item in accepted.citations],
        "mock_gateway_attempts": attempts, "model_output": parsed,
    }
