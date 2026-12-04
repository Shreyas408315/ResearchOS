import json
from time import perf_counter
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select

from app.evaluation.compare_context_compression import restore_sources
from app.evaluation.compression_answers import fixture_settings, prepare_prompt, testable_answer
from app.evaluation.retrieval_tuning import require_isolated
from app.models import ResearchChunk, ResearchDocument
from app.repositories import projects, research
from app.services.ai.catalog import Task
from app.services.ai.routing import ModelRouter
from app.services.research_embeddings import EmbeddingFailure, question_input
from app.services.research_grounding import InvalidGrounding, validate_answer

LIVE_CASES = ("alder-direct", "alder-direct", "juniper-terminology", "linden-multi-document",
              "mica-paraphrase", "mica-no-evidence")


def lifecycle_checks(db, config, scope, vector, outsider):
    require_isolated(db)
    original = research.retrieve(db, scope.owner, scope.project, vector, config)
    if not original:
        raise ValueError("The lifecycle probe needs a known indexed passage.")
    first = original[0]
    document = db.get(ResearchDocument, first.document_id)
    chunk = db.get(ResearchChunk, first.id)
    saved_model, saved_dimensions = document.embedding_model, document.embedding_dimensions

    def matches():
        return [hit for hit in research.retrieve(db, scope.owner, scope.project, vector, config)
                if hit.document_id == first.document_id]

    repeated = [hit.id for hit in original] == [
        hit.id for hit in research.retrieve(db, scope.owner, scope.project, vector, config)
    ]
    cross_owner = not research.retrieve(db, outsider, scope.project, vector, config)
    shadow = research.retrieve(db, scope.owner, scope.canary_project, vector, config)
    sibling = scope.canary_chunk in {row.id for row in shadow} and scope.canary_chunk not in {row.id for row in original}
    wrong_owner_shadow = not research.retrieve(db, outsider, scope.canary_project, vector, config)

    document.status = "processing"
    db.flush()
    processing_hidden = not matches()
    document.status = "ready"
    document.embedding_model = "gemini-evaluation-retired"
    db.flush()
    old_model_hidden = not matches()
    document.embedding_model = saved_model
    document.embedding_dimensions = saved_dimensions + 1
    db.flush()
    wrong_dimensions_hidden = not matches()
    document.embedding_dimensions = saved_dimensions
    old_id = chunk.id
    replacement = ResearchChunk(
        id=uuid5(NAMESPACE_URL, f"researchos-stage7-reindexed-{old_id}"),
        project_id=chunk.project_id, document_id=chunk.document_id, position=chunk.position,
        page=chunk.page, content=chunk.content, embedding=chunk.embedding,
    )
    db.delete(chunk)
    db.flush()
    db.add(replacement)
    db.flush()
    fresh = matches()
    reindexed = (
        db.get(ResearchChunk, old_id) is None
        and any(item.id == replacement.id and item.page == first.page for item in fresh)
        and [hit.id for hit in fresh] == [hit.id for hit in matches()]
    )
    db.delete(document)
    db.flush()
    deleted = not matches() and db.scalar(select(ResearchChunk.id).where(ResearchChunk.id == replacement.id)) is None
    return {
        "stable_ids_on_repeat": repeated, "different_owner_denied": cross_owner,
        "positive_sibling_canary_excluded": sibling, "sibling_project_wrong_owner_denied": wrong_owner_shadow,
        "processing_hidden": processing_hidden, "stale_model_hidden": old_model_hidden,
        "wrong_dimensions_hidden": wrong_dimensions_hidden, "replacement_citation_page_verified": reindexed,
        "deleted_source_and_chunk_absent": deleted,
    }


async def embedding_probe(db, config, benchmark, scopes, embedder):
    require_isolated(db)
    questions = {question.id: question for question in benchmark.questions}
    rows = []
    for index, key in enumerate(LIVE_CASES):
        question = questions[key]
        scope = scopes[question.scope]
        projects.get_owned(db, scope.owner, scope.project)
        started = perf_counter()
        try:
            vector, = await embedder.embed_many([question_input(question.question)])
        except EmbeddingFailure as exc:
            rows.append({"case": key, "warm": bool(index), "outcome": str(exc),
                         "elapsed_ms": (perf_counter() - started) * 1000})
            break
        embedding_ms = (perf_counter() - started) * 1000
        started = perf_counter()
        result = research.retrieve(db, scope.owner, scope.project, vector, config)
        database_ms = (perf_counter() - started) * 1000
        rows.append({
            "case": key, "warm": bool(index), "outcome": "succeeded", "embedding_ms": embedding_ms,
            "database_ms": database_ms, "total_ms": embedding_ms + database_ms, "result_count": len(result),
        })
    return rows


async def grounded_fixtures(benchmark, config, baseline, frozen):
    fixture = fixture_settings(config)
    _, models = ModelRouter(fixture).route(Task.ANALYZE)
    limit = models[0].max_input_chars
    output = {}
    for question, row in zip(benchmark.questions, baseline["questions"], strict=True):
        sources = restore_sources(benchmark, question, frozen[question.id], row["ranking"])
        prompt, evidence = prepare_prompt(question.question, tuple(item.passage for item in sources), limit)
        output[question.id] = await testable_answer(fixture, question, sources, prompt, evidence, evidence)
    return output


def grounding_limitations(passage):
    evidence = {1: passage}
    snippet = passage.content.split(". ", 1)[0]
    unsupported_text = "The source says that the project budget tripled."

    def claim(quote, text, reference=1):
        return json.dumps({"status": "answered", "claims": [{
            "text": text, "evidence": [{"reference": reference, "quote": quote}],
        }]})

    def rejected(raw):
        try:
            validate_answer(raw, evidence)
        except InvalidGrounding:
            return True
        return False

    accepted = not rejected(claim(snippet, unsupported_text))
    return {
        "invented_quote_rejected": rejected(claim("An invented citation excerpt", unsupported_text)),
        "unknown_reference_rejected": rejected(claim(snippet, unsupported_text, reference=2)),
        "unrelated_claim_with_real_quote_accepted": accepted,
        "claim_to_quote_entailment_checked_by_validator": False,
    }
