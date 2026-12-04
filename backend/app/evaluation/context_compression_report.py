import json
import re
from collections import Counter
from statistics import fmean

from app.evaluation.compare_context_compression import KIND, METHODS, restore_sources
from app.evaluation.compare_embeddings import DATASET_SHA256, summarize_timings
from app.evaluation.compression_answers import prepare_prompt, validate_frozen_answer, visible_facts
from app.evaluation.context_compression import (
    Span, compress, context_tokens, deduplicated, original_spans, qualifier, render, required_spans, sentences,
    spans_cover, token_count,
)
from app.evaluation.hybrid_report import EXACT_CASES
from app.services.research_grounding import quote_in_passage

# Excerpts of contrasting material in the existing ambiguous cases. These are
# preservation checks, not new gold answers or claims that the contexts conflict.
CONTRASTS = {
    "alder-ambiguous": {
        "alder-flow-2": ("peak discharge of 2.4 cubic metres per second on 19 April",),
        "alder-field-3": ("old mill reach, not the restored channel", "peak discharge of 1.7 cubic metres per second"),
    },
    "juniper-ambiguous": {
        "juniper-heat-2": ("34 kilowatt-hours per teaching day", "February heating trial at Juniper Hall"),
        "juniper-office-2": ("26 kilowatt-hours per February working day", "excluded the separate server room meter"),
        "juniper-cooling-2": ("June mean electricity draw at Juniper Hall was 31 kilowatt-hours",),
    },
    "linden-ambiguous": {
        "linden-weekday-1": ("planned weekday headway of 12 minutes",),
        "linden-weekend-1": ("headway of 18 minutes on route L", "only on Saturday and Sunday"),
        "linden-modes-1": ("separate Linden rail shuttle ran every 8 minutes on weekdays",),
    },
    "mica-ambiguous": {
        "mica-recycled-2": ("mean basis weight of 95 grams per square metre",),
        "mica-reference-2": ("mean basis weight of 105 grams per square metre",),
    },
}
LABELS = {"original": "Original", "extractive": "Exact deduplication",
          "focused": "Relevance extractive", "llm_mock": "Gateway fixture"}
LIMITED = "NOT VERIFIED"


def contrast_count(question, original, actual):
    markers = [(key, fragment) for key, fragments in CONTRASTS.get(question.id, {}).items() for fragment in fragments]
    eligible = [(key, fragment) for key, fragment in markers if quote_in_passage(fragment, original.get(key, ""))]
    if len(eligible) != len(markers):
        raise ValueError("A manually inspected contrast is missing from the frozen control.")
    return len(markers), sum(quote_in_passage(fragment, actual.get(key, "")) for key, fragment in eligible)


def evaluate_case(question, sources, captured, strategy, budget, limit):
    selected = tuple(Span(**row) for row in captured["spans"])
    if captured["fallback"] and selected != original_spans(sources):
        raise ValueError("Fallback diverged from the frozen original context.")
    expected = compress(question.question, sources, "focused" if strategy == "llm_mock" else strategy, budget)
    if not captured["fallback"] and selected != expected.spans:
        raise ValueError("Captured selection differs from the deterministic strategy or fixture.")
    if strategy in ("focused", "llm_mock") and not spans_cover(selected, required_spans(question.question, sources)):
        raise ValueError("Required passage context was lost.")
    originals = tuple(source.passage for source in sources)
    passages = render(sources, selected)
    control_prompt, control_map = prepare_prompt(question.question, originals, limit)
    prompt, evidence = prepare_prompt(question.question, passages, limit)
    original = {source.key: source.passage.content for source in sources}
    active = {source.key: passage.content for source, passage in zip(sources, passages, strict=True)}
    checks = {
        (source.key, original[source.key][span.start:span.end])
        for source in sources for span in deduplicated(source)
        if qualifier(original[source.key][span.start:span.end])
    }
    protected = sum(quote_in_passage(value, active[key]) for key, value in checks)
    found_original = visible_facts(question, original)
    found_active = visible_facts(question, active)
    contrast_claims, contrast_retained = contrast_count(question, original, active)
    positives = {key for key in original if question.grades[key] > 0}
    fixture_answer = captured["fixture_answer"]
    if fixture_answer is not None:
        validated = validate_frozen_answer(json.dumps(fixture_answer["model_output"]), evidence, control_map)
        if (
            validated.status != fixture_answer["status"]
            or [claim.model_dump(mode="json") for claim in validated.citations] != fixture_answer["citations"]
            or fixture_answer["supported_fixture_claims"] != len(found_active)
        ):
            raise ValueError("Fixture grounding replay differs from the stored citation audit.")
    baseline_tokens, retained_tokens = context_tokens(originals), context_tokens(passages)
    return {
        "question_id": question.id, "category": question.category, "answerability": question.answerability,
        "budget_percent": budget, "original_tokens": baseline_tokens, "compressed_tokens": retained_tokens,
        "original_prompt_tokens": token_count(control_prompt), "compressed_prompt_tokens": token_count(prompt),
        "budget_met": retained_tokens * 100 <= baseline_tokens * budget,
        "retained_sentences": sum(len(sentences(source)) if active[source.key] == original[source.key] else sum(
            spans_cover(selected, {span}) for span in sentences(source)
        ) for source in sources),
        "retained_passages": len(passages),
        "relevant_passages": len(positives),
        "relevant_passages_retained": sum(bool(active[key]) for key in positives),
        "relevant_documents": len({source.document for source in sources if source.key in positives}),
        "relevant_documents_retained": len({source.document for source in sources
                                            if source.key in positives and active[source.key]}),
        "annotated_facts": len(question.facts),
        "visible_control_facts": sorted(found_original), "retained_facts": sorted(found_active),
        "protected_qualifier_sentences": len(checks), "missing_qualifier_sentences": len(checks) - protected,
        "contrast_markers": contrast_claims, "contrast_markers_retained": contrast_retained,
        "retrieved_distractors": sum(item.confusable and item.passage in original for item in question.judgments),
        "validated_spans": len(selected), "source_span_errors": 0,
        "provenance_errors": 0, "unsupported_compressed_claims": 0,
        **{key: captured[key] for key in (
            "fallback", "compression_ms", "context_preparation_ms", "mock_compression_attempts", "fixture_answer")},
    }


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def token_reduction(rows, original, effective):
    count = sum(x[original] for x in rows)
    return 1 - sum(x[effective] for x in rows) / count if count else None


def evidence(rows):
    tally = {
        field: sum(row[field] for row in rows)
        for field in ("annotated_facts", "relevant_passages", "relevant_passages_retained", "relevant_documents",
                      "relevant_documents_retained", "protected_qualifier_sentences", "missing_qualifier_sentences",
                      "contrast_markers", "contrast_markers_retained", "validated_spans", "source_span_errors",
                      "provenance_errors", "unsupported_compressed_claims", "retrieved_distractors")
    }
    baseline = sum(len(row["visible_control_facts"]) for row in rows)
    retained = sum(len(set(row["visible_control_facts"]) & set(row["retained_facts"])) for row in rows)
    tally.update({
        "baseline_visible_facts": baseline, "retained_control_facts": retained,
        "fact_retention": ratio(retained, baseline),
        "passage_coverage": ratio(tally["relevant_passages_retained"], tally["relevant_passages"]),
        "document_coverage": ratio(tally["relevant_documents_retained"], tally["relevant_documents"]),
        "contrast_preservation": ratio(tally["contrast_markers_retained"], tally["contrast_markers"]),
        "span_validity": ratio(tally["validated_spans"] - tally["source_span_errors"], tally["validated_spans"]),
        "citation_provenance": ratio(tally["validated_spans"] - tally["provenance_errors"], tally["validated_spans"]),
    })
    return tally


def fixture_summary(rows):
    answers = [row["fixture_answer"] for row in rows if row["fixture_answer"] is not None]
    abstentions = [x for x in answers if x["expected_fixture_status"] == "insufficient_evidence"]
    correct = sum(x["correct_fixture_citations"] for x in answers)
    gold = sum(x["gold_facts"] for x in answers)
    return {
        "mode": "annotation-driven fixture using the production prompt and citation validator",
        "cases": len(answers), "expected_status_matches": sum(x["status_matches"] for x in answers),
        "fact_coverage": ratio(sum(x["supported_fixture_claims"] for x in answers), gold),
        "unsupported_fixture_claims": sum(x["claims"] - x["supported_fixture_claims"] for x in answers),
        "citation_precision": ratio(correct, sum(x["evidence_citations"] for x in answers)),
        "citation_recall": ratio(correct, gold),
        "invalid_citations": sum(x["invalid_citations"] for x in answers),
        "no_evidence_cases": len(abstentions),
        "no_evidence_abstentions": sum(x["status"] == "insufficient_evidence" for x in abstentions),
        "mock_answer_attempts": sum(x["mock_gateway_attempts"] for x in answers),
    }


def aggregate(rows):
    fallbacks = Counter(x["fallback"] for x in rows if x["fallback"])
    return {
        "case_count": len(rows), "fallbacks": dict(fallbacks),
        "compression_success_rate": 1 - fallbacks.total() / len(rows),
        "reduced_cases": sum(x["compressed_tokens"] < x["original_tokens"] for x in rows),
        "budget_attainment": ratio(sum(x["budget_met"] for x in rows), len(rows)),
        "original_tokens": sum(x["original_tokens"] for x in rows),
        "compressed_tokens": sum(x["compressed_tokens"] for x in rows),
        "context_reduction": token_reduction(rows, "original_tokens", "compressed_tokens"),
        "original_prompt_tokens": sum(x["original_prompt_tokens"] for x in rows),
        "compressed_prompt_tokens": sum(x["compressed_prompt_tokens"] for x in rows),
        "prompt_reduction": token_reduction(rows, "original_prompt_tokens", "compressed_prompt_tokens"),
        "mean_sentences_retained": fmean(x["retained_sentences"] for x in rows),
        "mean_passages_retained": fmean(x["retained_passages"] for x in rows),
        "evidence": evidence(rows), "answer_fixture": fixture_summary(rows),
        "compression_ms": summarize_timings([x["compression_ms"] for x in rows[1:]]),
        "context_preparation_ms": summarize_timings([x["context_preparation_ms"] for x in rows[1:]]),
        "live_provider_requests": 0, "mock_compression_attempts": sum(row["mock_compression_attempts"] for row in rows),
        "provider_usage": LIMITED,
    }


def comparison(benchmark, capture, mode):
    baseline = capture["baseline"]
    if (
        benchmark.sha256 != DATASET_SHA256 or capture["inputs"]["dataset_sha256"] != benchmark.sha256
        or baseline["dataset"]["sha256"] != benchmark.sha256 or not all(baseline["authorization"].values())
    ):
        raise ValueError("Capture does not match the original judged corpus or scope.")
    limit = capture["fixture_answer_route"]["models"][0]["max_input_chars"]
    methods = {}
    for strategy, budget in METHODS:
        key = f"{strategy}-{budget}"
        rows = []
        for question, original in zip(benchmark.questions, baseline["questions"], strict=True):
            if original["id"] != question.id:
                raise ValueError("Unexpected archived question order.")
            sources = restore_sources(benchmark, question, capture["frozen"][question.id], original["ranking"])
            rows.append(evaluate_case(question, sources, capture["rows"][question.id][key], strategy, budget, limit))
        by_category = {category: [x for x in rows if x["category"] == category] for category
                       in dict.fromkeys(row["category"] for row in rows)}
        by_category["exact_names_and_identifiers"] = [x for x in rows if x["question_id"] in EXACT_CASES]
        constrained = {question.id for question in benchmark.questions
                       if re.search(r"\d|\b(?:excluding|rather than|not|only|individual)\b", question.question, re.I)}
        by_category["negation_or_numeric_constraints"] = [x for x in rows if x["question_id"] in constrained]
        methods[key] = {"strategy": strategy, "budget": budget, "summary": aggregate(rows),
                        "by_category": {name: aggregate(group) for name, group in by_category.items() if group},
                        "cases": rows}
    return {
        "comparison_kind": KIND, "status": "PASS", "mode": mode,
        "dataset": baseline["dataset"], "retrieval_configuration": baseline["retrieval"],
        "authorization": baseline["authorization"], "frozen_rankings_reproduced": True,
        "token_method": "Unicode word or single non-whitespace punctuation proxy. Gemini tokenizer not used.",
        "live_answer_quality": {key: LIMITED for key in (
            "factual_correctness", "evidence_coverage", "citation_precision", "citation_recall", "citation_page_accuracy",
            "invalid_citation_rate", "unsupported_answer_rate", "abstention", "contradiction_handling")},
        "methods": methods, "capture": capture,
        "verification": capture.get("verification", {}),
        "recommendation": "Retain original uncompressed context. The offline benchmark checks evidence and citations, "
                          "and live answer quality remains NOT VERIFIED.",
    }


def percent(value):
    return f"{value:.1%}" if value is not None else "—"


def timing(values):
    return " / ".join(f"{values[key]:.3f}" for key in ("p50", "p95", "max")) if values else "—"


def markdown(report):
    methods = report["methods"]
    dataset = report["dataset"]
    lines = [
        "# ResearchOS Phase 4 Stage 6 context compression", "",
        f"**PASS** · {report['mode']} · exact original Gemini retrieval reproduced.",
        "**Live answer quality NOT VERIFIED.** All answer-generation measurements below are fixture checks.", "",
        f"{dataset['questions']} questions, {dataset['documents']} documents, {dataset['passages']} passages, {dataset['scopes']} scopes. "
        f"Dataset SHA-256 {dataset['sha256']}.", "",
        "## Compression", "",
        "Counts use a word-and-punctuation approximation. Target budgets apply to context text. Prompt reduction includes grounding instructions, "
        "questions and JSON overhead.", "",
        "| Strategy | Target | Context original → final | Reduction | Full-prompt reduction | Success | Budget met | Avg sentences / passages |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for method in methods.values():
        s = method["summary"]
        lines.append(f"| {LABELS[method['strategy']]} | {method['budget']}% | {s['original_tokens']:,} → {s['compressed_tokens']:,} | "
                     f"{percent(s['context_reduction'])} | {percent(s['prompt_reduction'])} | {percent(s['compression_success_rate'])} | "
                     f"{percent(s['budget_attainment'])} | {s['mean_sentences_retained']:.2f} / {s['mean_passages_retained']:.2f} |")
    lines.extend(["", "## Evidence and citation provenance", "",
                  "| Strategy | Target | Annotated facts retained | Relevant passages | Relevant documents | Contrast excerpts | Missing qualifier sentences | Span and provenance validity |",
                  "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"])
    for method in methods.values():
        e = method["summary"]["evidence"]
        lines.append(f"| {LABELS[method['strategy']]} | {method['budget']}% | {e['retained_control_facts']} / {e['baseline_visible_facts']} | "
                     f"{e['relevant_passages_retained']} / {e['relevant_passages']} | {e['relevant_documents_retained']} / {e['relevant_documents']} | "
                     f"{e['contrast_markers_retained']} / {e['contrast_markers']} | {e['missing_qualifier_sentences']} | {percent(e['citation_provenance'])} |")
    lines.extend(["", "Every retained extract used exact original text and offsets. "
                  "The qualifier counts use the documented lexical guard. The four manually inspected ambiguous cases measure preservation of contrasting evidence.", "",
                  "### Focused 50% target by category", "", "| Category | Context reduction | Fact retention | Missing qualifier sentences |",
                  "| --- | ---: | ---: | ---: |"])
    for name, values in methods["focused-50"]["by_category"].items():
        lines.append(f"| {name} | {percent(values['context_reduction'])} | {percent(values['evidence']['fact_retention'])} | "
                     f"{values['evidence']['missing_qualifier_sentences']} |")
    lines.extend(["", "## Answer and latency checks", "",
                  "Warm timings in milliseconds use median / p95 / maximum and exclude the first case. The Gateway fixture timings measure local mock processing.",
                  "", "| Strategy | Target | Fixture status matches | Fixture fact coverage | Fixture citation precision / recall | No-evidence fixture abstentions | Invalid fixture citations | Compression | Context preparation |",
                  "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |"])
    for method in methods.values():
        s = method["summary"]
        mock = s["answer_fixture"]
        lines.append(f"| {LABELS[method['strategy']]} | {method['budget']}% | {mock['expected_status_matches']} / {mock['cases']} | "
                     f"{percent(mock['fact_coverage'])} | {percent(mock['citation_precision'])} / {percent(mock['citation_recall'])} | "
                     f"{mock['no_evidence_abstentions']} / {mock['no_evidence_cases']} | {mock['invalid_citations']} | {timing(s['compression_ms'])} | "
                     f"{timing(s['context_preparation_ms'])} |")
    lines.extend(["", "Ambiguous cases have source alternatives and lack gold answer annotations. Their answer checks are excluded. "
                  "Citation and fact results come from the original Stage 1 fact fixtures. Live factual correctness, unsupported answers, "
                  "citation behavior and abstention remain **NOT VERIFIED**.",
                  "", "## Provider, resources and recommendation", "",
                  "Stage 5 recorded rate limiting and verified structured output only with mocked transport. "
                  "The grounded answer format has no live verification. Stage 6 made zero live Gateway or embedding requests.",
                  f"The separate {report['capture']['memory']['method']} allocation sample peaked at "
                  f"{report['capture']['memory']['peak_python_allocated_bytes']:,} traced Python bytes. Process and production memory remain **NOT VERIFIED**.",
                  "Cross-owner, sibling-project, frozen retrieval and source scope checks **PASS**.",
                  ""])
    if report["verification"]:
        lines.extend(["## Regression and preservation", "",
                      "| Check | Result |", "| --- | --- |"])
        lines.extend(f"| {key} | {value} |" for key, value in report["verification"].items())
        lines.append("")
    lines.extend([report["recommendation"], ""])
    return "\n".join(lines)
