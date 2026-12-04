import asyncio
import json
from dataclasses import replace
from uuid import UUID

import pytest

from app.api.v1.endpoints import ai
from app.core.config import settings
from app.evaluation.__main__ import DEFAULT_DATASET, retrieval_settings
from app.evaluation.compare_context_compression import freeze, restore_sources
from app.evaluation.compression_answers import (
    FixtureProvider, fixture_settings, prepare_prompt, testable_answer as fixture_answer, validate_frozen_answer,
)
from app.evaluation.context_compression import (
    Source, Span, compress, llm_compress, model_records, original_spans, render, sentences, token_count, validate_spans,
)
from app.evaluation.dataset import load_dataset
from app.evaluation.reports import build_report
from app.evaluation.retrieval import VectorSnapshot, execute, isolated_database, stable_id
from app.main import app
from app.repositories.research import Passage
from app.services.ai.errors import AIError, Fault
from app.services.ai.gateway import Gateway
from app.services.research_grounding import InvalidGrounding


def source(key, content, *, page=1, scope="test", document=None):
    number = len(key) + sum(map(ord, key))
    return Source(
        key, document or key, scope, UUID(int=2), UUID(int=3),
        Passage(UUID(int=number), UUID(int=number + 1000), "Source title", page, content, .13),
    )


def test_sentence_boundaries_keep_decimal_abbreviations_and_exact_offsets():
    text = "  Dr. Vega recorded 2.4 L at 10:30. Next sample was omitted.  "
    item = source("a", text)
    spans = sentences(item)
    assert [text[span.start:span.end] for span in spans] == [
        "Dr. Vega recorded 2.4 L at 10:30.", "Next sample was omitted.",
    ]
    assert spans[0].start == 2
    assert render((item,), original_spans((item,)))[0].content == text


def test_exact_adjacent_duplicates_are_removed_without_merging_sources():
    phrase = "The trial retained six control samples in the ventilation aisle."
    items = (
        source("doc-a", f"{phrase} {phrase} Other readings followed.", page=3),
        source("doc-b", phrase, page=9),
    )
    outcome = compress("What was retained?", items, "extractive", 25)
    prepared = render(items, outcome.spans)
    assert prepared[0].content.count(phrase) == 1
    assert prepared[1] == items[1].passage
    assert prepared[0].page == 3 and prepared[0].document_id == items[0].passage.document_id
    assert token_count(prepared[0].content) < token_count(items[0].passage.content)


def test_focus_preserves_multi_document_numeric_and_negative_qualifiers():
    sources = (
        source("east", "The east lab used 19 °C. Records were checked. Standby power was not included."),
        source("west", "The west lab used 22 °C. General commentary follows. It included standby power only during June."),
    )
    result = compress("Compare the east and west setpoints and inclusion rules.", sources, "focused", 25)
    selected = render(sources, result.spans)
    assert "19 °C" in selected[0].content and "not included" in selected[0].content
    assert "22 °C" in selected[1].content and "only during June" in selected[1].content
    assert tuple(item.id for item in selected) == tuple(item.passage.id for item in sources)
    assert sum(token_count(item.content) for item in selected) > .25 * sum(
        token_count(item.passage.content) for item in sources
    )


@pytest.mark.parametrize("span", [Span("foreign", 0, 4), Span("a", -1, 4), Span("a", 0, 500), Span("a", 0, 4)])
def test_foreign_partial_or_out_of_range_spans_are_rejected(span):
    items = (source("a", "Useful original evidence. Other commentary."),)
    with pytest.raises(ValueError):
        validate_spans(items, (span,))


@pytest.mark.parametrize(("response", "failure"), [
    ('unparseable', "invalid_output"),
    ('{"items":[]}', "invalid_provenance"),
    ('{"items":[{"passage":"foreign","document":"x","scope":"test","page":1,"start":0,"end":7,"text":"Unknown"}]}',
     "invalid_provenance"),
    ('{"items":[{"passage":"a","document":"a","scope":"test","page":9,"start":0,"end":17,"text":"Original context."}]}',
     "invalid_provenance"),
    ('{"items":[{"passage":"a","document":"a","scope":"test","page":1,"start":0,"end":17,"text":"Invented context."}]}',
     "invalid_provenance"),
    ('{"items":[{"passage":"a","document":"a","page":1,"start":0,"end":17,"text":"Original context."}]}',
     "invalid_output"),
])
def test_llm_invalid_output_returns_original(response, failure):
    items = (source("a", "Original context."),)

    async def generate(_):
        return response

    result = asyncio.run(llm_compress("What context?", items, 25, generate))
    assert result.fallback == failure
    assert render(items, result.spans) == (items[0].passage,)


@pytest.mark.parametrize(("error", "failure"), [
    (TimeoutError(), "deadline_exceeded"),
    (AIError(Fault.AMBIGUOUS), "ambiguous_timeout"),
    (AIError(Fault.UPSTREAM), "upstream_error"),
])
def test_llm_gateway_failure_keeps_original(error, failure):
    items = (source("a", "Original context."),)

    async def generate(_):
        raise error

    result = asyncio.run(llm_compress("What context?", items, 25, generate))
    assert result.fallback == failure and result.spans == original_spans(items)


def test_valid_json_with_exact_but_incomplete_evidence_falls_back():
    items = (source("a", "Temperatures stayed below 20 °C. Measurements were not made at night."),)
    extract = model_records(items, sentences(items[0])[-1:])

    async def generate(_):
        return json.dumps({"items": extract})

    result = asyncio.run(llm_compress("What temperatures were recorded?", items, 25, generate))
    assert result.fallback == "invalid_provenance" and result.spans == original_spans(items)


@pytest.mark.parametrize(("field", "value"), [("scope", "other"), ("project_id", UUID(int=30)),
                                                ("owner_id", UUID(int=20))])
def test_mixed_scope_never_renders(field, value):
    items = (source("main", "Original evidence."),
             replace(source("extra", "Never include this passage."), **{field: value}))
    with pytest.raises(ValueError, match="mixed"):
        render(items, original_spans(items))


def test_llm_rejects_mixed_source_scope_before_gateway_submission():
    items = (source("main", "Authorized evidence."),
             replace(source("outsider", "Other document."), owner_id=UUID(int=999)))

    async def generate(_):
        pytest.fail("A mixed-scope prompt reached the gateway.")

    with pytest.raises(ValueError, match="mixed"):
        asyncio.run(llm_compress("What evidence?", items, 50, generate))


def test_long_context_keeps_whole_sentences_and_measures_achieved_budget():
    text = "Pressure stayed below 20 psi. " + "Routine observations followed along the channel. " * 160
    items = (source("long", text),)
    result = compress("What pressure limit applied?", items, "focused", 25)
    retained, = render(items, result.spans)
    assert retained.content.startswith("Pressure stayed below 20 psi.")
    assert retained.content.count("Routine observations followed along the channel.") <= 1
    assert token_count(retained.content) * 4 <= token_count(text)
    assert all(text[span.start:span.end].endswith(".") for span in result.spans)


def test_gap_cannot_be_cited_as_original_evidence():
    items = (source("gap", "Pressure stayed below 20 psi. Routine commentary followed. Checks found no leakage."),)
    extracted = sentences(items[0])
    compressed, = render(items, (extracted[0], extracted[-1]))
    assert "[omitted]" in compressed.content
    output = json.dumps({"status": "answered", "claims": [{
        "text": "Fabricated connective", "evidence": [
            {"reference": 1, "quote": "20 psi. [omitted] Checks found no leakage."}
        ],
    }]})
    with pytest.raises(InvalidGrounding):
        validate_frozen_answer(output, {1: compressed}, {1: items[0].passage})


def test_grounded_contrast_keeps_two_page_references():
    items = (
        source("east", "East gate reached 20 °C.", page=3),
        source("west", "West gate reached 25 °C.", page=7),
    )
    originals = {index: item.passage for index, item in enumerate(items, 1)}
    compressed = dict(enumerate(render(items, compress("How did each gate differ?", items, "focused", 25).spans), 1))
    claims = [{"text": item.content, "evidence": [{"reference": i, "quote": item.content}]}
              for i, item in originals.items()]
    accepted = validate_frozen_answer(json.dumps({"status": "conflicting_evidence", "claims": claims}),
                                      compressed, originals)
    assert [citation.page for citation in accepted.citations] == [3, 7]


def test_no_evidence_fixture_is_insufficient_in_both_contexts():
    benchmark = load_dataset(DEFAULT_DATASET)
    question = next(row for row in benchmark.questions if row.id == "mica-no-evidence")
    scope = question.scope
    key = "mica-optics-3"
    item = source(key, benchmark.catalog[key].text, page=3, scope=scope)
    config = fixture_settings(settings())
    original = (item.passage,)
    _, orig_map = prepare_prompt(question.question, original, config.ai_max_input_chars)
    for method, budget in (("original", 100), ("focused", 25)):
        found = render((item,), compress(question.question, (item,), method, budget).spans)
        prompt, kept_map = prepare_prompt(question.question, found, config.ai_max_input_chars)
        result = asyncio.run(fixture_answer(config, question, (item,), prompt, kept_map, orig_map))
        assert result["status"] == "insufficient_evidence"
        assert result["claims"] == 0 and result["citations"] == []


def test_gateway_compression_reuses_authenticated_project_route(client, account, monkeypatch):
    items = (source("source", "Pressure stayed below 20 psi."),)
    reply = json.dumps({"items": model_records(items, original_spans(items))})
    cfg = fixture_settings(settings())
    monkeypatch.setitem(app.dependency_overrides, ai.get_gateway, lambda: Gateway(cfg, FixtureProvider(lambda _: reply)))
    url = "/api/v1/ai/generate"
    assert client.post(url, json={"task": "analyze", "input": "fixture"}).status_code == 401

    def authenticate(data):
        assert client.post("/api/v1/auth/register", json=data).status_code == 201
        login = client.post("/api/v1/auth/login", json={key: data[key] for key in ("email", "password")})
        assert login.status_code == 200
        return {"Authorization": "Bearer " + login.json()["access_token"]}

    owner = authenticate(account)
    outsider = authenticate({**account, "email": "outside-compression@example.org"})
    project = client.post("/api/v1/projects", headers=owner, json={"name": "Compression fixture"})
    assert project.status_code == 201
    project_id = project.json()["id"]
    assert client.post(url, headers=outsider, json={"task": "analyze", "input": "fixture", "project_id": project_id}).status_code == 404

    async def generate(prompt):
        result = client.post(url, headers=owner, json={"task": "analyze", "input": prompt, "project_id": project_id})
        assert result.status_code == 200
        return result.json()["output"]

    result = asyncio.run(llm_compress("What pressure limit?", items, 50, generate))
    assert result.fallback is None and result.spans == original_spans(items)


def test_pg_frozen_corpus_keeps_scope_and_rejects_sibling_metadata(request):
    if not request.config.getoption("--postgres"):
        pytest.skip("requires PostgreSQL pgvector")
    config = settings()
    benchmark = load_dataset(DEFAULT_DATASET)
    vector = [1.0] + [0.0] * (config.research_embedding_dimensions - 1)
    snapshot = VectorSnapshot(
        dataset_sha256=benchmark.sha256, model=config.research_embedding_model,
        dimensions=config.research_embedding_dimensions, passages=dict.fromkeys(benchmark.catalog, vector),
        queries=dict.fromkeys((item.id for item in benchmark.questions), vector),
    )
    with isolated_database(config) as db:
        run = execute(db, benchmark, snapshot, config)
        assert run.authorization["cross_owner_rejected"] and run.authorization["scope_canaries_excluded"]
        reference = build_report(benchmark, run, retrieval_settings(config))
    reproduced, frozen = freeze(benchmark, config, snapshot, reference)
    assert all(reproduced["authorization"].values())
    question = benchmark.questions[0]
    rows = [dict(row) for row in frozen[question.id]]
    rows[0]["project_id"] = str(stable_id(benchmark, "shadow-project", question.scope))
    with pytest.raises(ValueError, match="Frozen source"):
        restore_sources(benchmark, question, rows, reproduced["questions"][0]["ranking"])
