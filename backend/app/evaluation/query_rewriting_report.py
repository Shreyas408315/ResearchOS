from collections import Counter
from decimal import Decimal
from math import isfinite
from statistics import fmean
from time import perf_counter

from app.evaluation.compare_embeddings import DATASET_SHA256, replay_matches, summarize_timings
from app.evaluation.compare_query_rewriting import KIND, verify_hit
from app.evaluation.hybrid_report import EXACT_CASES, page_metrics, top_values
from app.evaluation.metrics import RANK_METRICS, aggregate
from app.evaluation.query_rewriting import (
    ALTERNATE_LIMIT, PRIMARY_WEIGHT, QUERY_LIMIT, RESPONSE_LIMIT, RRF_K, STRATEGIES, fuse, review,
)
from app.evaluation.reports import build_report, compare_baseline, number
from app.evaluation.retrieval import Observation, RankedPassage, RetrievalRun
from app.services.ai.errors import Fault

LABELS = {
    "original": "Original query", "normalization": "Normalization",
    "single": "Single-query gateway", "multi": "Multi-query gateway",
}
TIMEOUTS = {Fault.AMBIGUOUS.code, Fault.DEADLINE.code}


def check_case(benchmark, question, method, row, limit):
    queries = row["queries"]
    original = question.question
    if (
        not 1 <= len(queries) <= (1 + ALTERNATE_LIMIT if method == "multi" else 1)
        or len(set(queries)) != len(queries) or len(queries) != len(row["branches"])
        or ((method in ("original", "multi") or row["failure"]) and queries[0] != original)
        or (row["failure"] and len(queries) != 1)
        or any(review(original, query) for query in queries if query != original)
    ):
        raise ValueError("Invalid query or fallback in the captured case.")
    branches = []
    for branch in row["branches"]:
        ranking = tuple(RankedPassage(**item) for item in branch["hits"])
        if len(ranking) > limit or len({hit.passage for hit in ranking}) != len(ranking):
            raise ValueError("Invalid captured branch ranking.")
        for hit in ranking:
            verify_hit(benchmark, question, hit)
            if hit.distance is None or not isfinite(hit.distance):
                raise ValueError("Invalid captured distance.")
        branches.append(ranking)
    return tuple(branches)


def usage(events, rows, source):
    counts = {}
    requests = [event for event in events if event["attempts"]]
    for key in ("input_tokens", "output_tokens", "total_tokens", "cached_input_tokens", "reasoning_tokens"):
        reportable = [event["usage"][key] for event in requests if event["usage"][key] is not None]
        counts[key] = {"reported_sum": sum(reportable) if reportable else None, "requests_with_value": len(reportable)}
    priced = [event["estimated_cost"] for event in requests if event["estimated_cost"]["amount"] is not None]
    total = sum((Decimal(item["amount"]) for item in priced), Decimal(0))
    complete = bool(requests) and len(priced) == len(requests) and all(event["attempts"] == 1 for event in requests)
    return {
        "source": source,
        "gateway_calls": len(events),
        "provider_attempts": sum(event["attempts"] for event in requests) if source == "live" else 0,
        "mock_provider_attempts": sum(event["attempts"] for event in requests) if source == "mock" else 0,
        "provider_outcomes": dict(Counter(event["fault"] or event["outcome"] for event in events)),
        "embedding_requests": sum(row["embedding_requests"] for row in rows),
        "embedded_queries": sum(row["embedded_queries"] for row in rows),
        "embedding_tokens_and_cost": "NOT VERIFIED",
        "generation_tokens": counts,
        "estimated_complete_generation_cost_usd": str(total) if complete and source == "live" else None,
        "estimated_priced_generation_cost_usd": str(total) if priced and source == "live" else None,
        "priced_generation_requests": len(priced),
        "pricing_revisions": sorted(set(item["pricing_revision"] for item in priced if item["pricing_revision"])),
    }


def summarize_strategy(benchmark, capture, method):
    baseline = capture["baseline"]
    limit = baseline["retrieval"]["top_k"]
    observations = {}
    details = {}
    for question in benchmark.questions:
        row = capture["rows"][question.id][method]
        branches = check_case(benchmark, question, method, row, limit)
        start = perf_counter()
        ranked = fuse(branches, limit)
        # Fusion is measured with the original capture and used as recorded on replay.
        if "fusion_ms" not in row:
            row["fusion_ms"] = (perf_counter() - start) * 1000 if len(branches) > 1 else 0.0
        retrieval_ms = sum(branch["retrieval_ms"] for branch in row["branches"])
        observations[question.id] = Observation(ranked, retrieval_ms)
        details[question.id] = {
            "original_query": question.question, "effective_queries": row["queries"],
            "validated_queries": row["validated_queries"], "method": method,
            "fallback_reason": row["failure"], "embedding_requests": row["embedding_requests"],
            "generated_alternates": len([query for query in row["validated_queries"] if query != question.question])
            if method == "multi" else None,
            "judgments": [judgment.model_dump() for judgment in question.judgments],
            "rewriting_ms": row["elapsed_ms"], "embedding_ms": row["embedding_ms"],
            "fusion_ms": row["fusion_ms"], "gateway": row["generation"],
            "end_to_end_ms": row["elapsed_ms"] + row["embedding_ms"] + retrieval_ms + row["fusion_ms"],
        }
    run = RetrievalRun(observations, baseline["authorization"], baseline["retrieval"])
    report = build_report(benchmark, run, {})
    if method == "original" and not replay_matches(report, baseline):
        raise ValueError("Saved original rankings do not match the baseline.")
    for item in report["questions"]:
        item.update(details[item["id"]])
    rows = [capture["rows"][question.id][method] for question in benchmark.questions]
    cases = report["questions"]
    failures = Counter(row["failure"] for row in rows if row["failure"])
    case_count = len(rows)
    report.update({
        "score_delta_vs_original": compare_baseline(report, baseline)["score_delta"],
        "correct_page": page_metrics(cases),
        "exact_names": {"questions": list(EXACT_CASES), "scores": aggregate(
            [item["metrics"] for item in cases if item["id"] in EXACT_CASES])},
        "no_evidence": {
            item["id"]: len(item["ranking"]) for item in cases if item["answerability"] == "unanswerable"
        },
        "rewriting": {
            "success_rate": 1 - failures.total() / case_count if method != "original" else None,
            "changed_queries": sum(list(item["effective_queries"]) != [item["original_query"]] for item in cases),
            "fallback_count": failures.total(), "fallback_rate": failures.total() / case_count,
            "timeout_rate": sum(failures[reason] for reason in TIMEOUTS) / case_count,
            "fallback_reasons": dict(failures), "semantic_rejections": failures["semantic_drift"],
            "semantic_review": "Deterministic comparison of ordered protected tokens and allowed edits",
            "mean_original_chars": fmean(len(item["original_query"]) for item in cases),
            "mean_effective_query_chars": fmean(len(query) for item in cases for query in item["effective_queries"]),
            "generated_alternates_per_case": [item["generated_alternates"] for item in cases] if method == "multi" else None,
            "mean_retrieval_queries": fmean(len(item["effective_queries"]) for item in cases),
        },
        "performance": {
            "first_case": {field: cases[0][field] for field in (
                "rewriting_ms", "embedding_ms", "retrieval_ms", "fusion_ms", "end_to_end_ms")},
            **{field: summarize_timings([
                row[field] for row in cases[1:] if field != "rewriting_ms" or method == "normalization"
                or (method in ("single", "multi") and any(event["attempts"] for event in row["gateway"]))
            ]) for field in ("rewriting_ms", "embedding_ms", "retrieval_ms", "fusion_ms", "end_to_end_ms")},
        },
        "provider": usage([event for row in rows for event in row["generation"]], rows, capture["source"]),
    })
    report["performance"]["embedding_request_ms"] = summarize_timings(
        [row["embedding_ms"] for row in rows if row["embedding_requests"]][1:]
    )
    return report


def comparison(benchmark, capture, mode):
    baseline = capture["baseline"]
    if (
        benchmark.sha256 != DATASET_SHA256 or capture["inputs"]["dataset_sha256"] != benchmark.sha256
        or baseline["dataset"]["sha256"] != benchmark.sha256 or not all(baseline["authorization"].values())
    ):
        raise ValueError("Captured baseline does not match the original judged corpus or scope.")
    methods = {key: summarize_strategy(benchmark, capture, key) for key in STRATEGIES}
    recommendation = "Retain original-query Gemini vector retrieval."
    live_vectors = len(capture["vectors"]) if capture["source"] == "live" else 0
    if not live_vectors:
        recommendation += " The run did not establish the effect of changed-query Gemini embeddings."
    elif max(method["summary"]["scores"]["ndcg"]["5"] for method in methods.values()) <= (
        methods["original"]["summary"]["scores"]["ndcg"]["5"]
    ):
        recommendation += " None of the rewriting strategies improved nDCG@5."
    else:
        recommendation += " Confirm any observed gain on a larger corpus and review intent, latency, and cost before a feature-flag experiment."
    return {
        "comparison_kind": KIND, "status": "PASS", "mode": mode, "source": capture["source"],
        "dataset": baseline["dataset"], "retrieval_configuration": baseline["retrieval"],
        "production_vector_reproduced": True, "authorization": baseline["authorization"],
        "configuration": {
            "max_query_chars": QUERY_LIMIT, "max_response_chars": RESPONSE_LIMIT,
            "maximum_alternates": ALTERNATE_LIMIT, "rrf_constant": RRF_K,
            "original_rrf_weight": PRIMARY_WEIGHT, "gateway": capture["gateway"],
            "json_envelope": capture.get("json_envelope", "bare_json_only"),
            "sdk_json_schema": capture.get("sdk_json_schema", False),
        },
        "live_changed_query_vectors": live_vectors, "live_capture_stopped": capture["live_capture_stopped"],
        "live_changed_query_quality": "MEASURED" if live_vectors else "NOT VERIFIED",
        "generation_abstention": "NOT VERIFIED", "production_scale_latency": "NOT VERIFIED",
        "methods": methods, "capture": capture, "recommendation": recommendation,
    }


def timings(entry):
    return " / ".join(number(entry[key]) for key in ("p50", "p95", "max")) if entry else "—"


def markdown(report):
    retrieval = report["retrieval_configuration"]
    dataset = report["dataset"]
    lines = [
        "# ResearchOS Phase 4 Stage 5 query rewriting", "",
        f"**PASS** · {report['source']} capture · {report['mode']} mode · exact Stage 1 baseline reproduced.", "",
        f"Live changed-query retrieval quality **{report['live_changed_query_quality']}**.", "",
        f"{dataset['questions']} questions, {dataset['documents']} documents, {dataset['passages']} passages, "
        f"{dataset['scopes']} scopes. Dataset SHA-256 {dataset['sha256']}.",
        f"{retrieval['embedding_model']}, {retrieval['dimensions']} dimensions, cosine cutoff "
        f"{retrieval['max_cosine_distance']}, scan cap {retrieval['candidate_limit']}, final top {retrieval['top_k']}.", "",
        "## Ranking quality", "",
        "Each score series uses @1 / @3 / @5 / @10. Stage 1 eligibility and final result depth apply.", "",
        "| Method | Recall | Precision | nDCG | Hit rate | MRR | Empty-result rate |",
        "| --- | --- | --- | --- | --- | ---: | ---: |",
    ]
    methods = report["methods"]
    for key, method in methods.items():
        scores = method["summary"]["scores"]
        series = " | ".join(top_values(scores, metric) for metric in RANK_METRICS)
        lines.append(f"| {LABELS[key]} | {series} | {number(scores['mrr'])} | {number(method['summary']['empty_result_rate'])} |")
    lines.extend(["", "### Category nDCG@5", "", "| Category | Original | Normalized | Single | Multi |",
                  "| --- | ---: | ---: | ---: | ---: |"])
    for category in ("paraphrase", "terminology", "multi_document", "misleading"):
        cells = [number(method["by_category"][category]["scores"]["ndcg"]["5"]) for method in methods.values()]
        lines.append(f"| {category} | " + " | ".join(cells) + " |")
    lines.append("| Exact names and acronyms | " + " | ".join(
        number(method["exact_names"]["scores"]["ndcg"]["5"]) for method in methods.values()) + " |")
    lines.append("| Correct-page Recall@5 | " + " | ".join(
        number(method["correct_page"]["recall"]["5"]) for method in methods.values()) + " |")
    lines.extend(["", "### No-evidence cases", "",
                  "| Method | " + " | ".join(methods["original"]["no_evidence"]) + " |",
                  "| --- | ---: | ---: | ---: | ---: |"])
    for key, method in methods.items():
        lines.append(f"| {LABELS[key]} | " + " | ".join(map(str, method["no_evidence"].values())) + " |")
    lines.extend(["", "Generation abstention is **NOT VERIFIED**.", "",
                  "## Semantic preservation and fallback", "",
                  "| Method | Changed | Success | Fallback | Timeout | Semantic rejections | Mean chars before / after | Mean query count |",
                  "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"])
    for key, method in methods.items():
        row = method["rewriting"]
        lines.append(f"| {LABELS[key]} | {row['changed_queries']} | {number(row['success_rate'])} | "
                     f"{row['fallback_count']} ({row['fallback_rate']:.1%}) | {row['timeout_rate']:.1%} | "
                     f"{row['semantic_rejections']} | {row['mean_original_chars']:.1f} / "
                     f"{row['mean_effective_query_chars']:.1f} | {number(row['mean_retrieval_queries'])} |")
    for key, method in methods.items():
        reasons = method["rewriting"]["fallback_reasons"]
        if reasons:
            lines.append(f"\n{LABELS[key]} fallback reasons · " + ", ".join(f"{reason} ({n})" for reason, n in reasons.items()) + ".")
    for key in ("normalization", "single", "multi"):
        example = next((row for row in methods[key]["questions"] if list(row["effective_queries"]) != [row["original_query"]]), None)
        if example:
            lines.extend(["", f"{LABELS[key]} example · {example['original_query']}",
                          "", *[f"- {value}" for value in example["effective_queries"]]])
    lines.extend(["", "## Performance and provider usage", "",
                  "Warm median / p95 / max in milliseconds exclude the first benchmark case per method. "
                  "The end-to-end measurement sums observed stages and includes fallbacks. The gateway rewrite column includes "
                  "only cases with generation attempts. Embedding request time and memoized processing are recorded separately in JSON.", "",
                  "| Method | Rewrite | Embedding processing | Retrieval | End-to-end | Provider attempts | Embedding API requests |",
                  "| --- | --- | --- | --- | --- | ---: | ---: |"])
    for key, method in methods.items():
        perf, provider = method["performance"], method["provider"]
        series = " | ".join(timings(perf[k]) for k in ("rewriting_ms", "embedding_ms", "retrieval_ms", "end_to_end_ms"))
        lines.append(f"| {LABELS[key]} | {series} | {provider['provider_attempts']} | {provider['embedding_requests']} |")
    gateway = report["configuration"]["gateway"]
    lines.extend(["", f"Gateway task {gateway['task']} · tier {gateway['tier']} · "
                  f"configured models {', '.join(model['id'] for model in gateway['models']) or 'unavailable'}.",
                  f"JSON envelope for this capture · {report['configuration']['json_envelope']}.",
                  f"Distinct measured changed-query Gemini vectors · {report['live_changed_query_vectors']}."])
    for key in ("single", "multi"):
        provider = methods[key]["provider"]
        tokens = provider["generation_tokens"]["total_tokens"]
        amount = provider["estimated_complete_generation_cost_usd"]
        price = f"${amount} USD" if amount is not None else "NOT VERIFIED"
        lines.append(f"{LABELS[key]} reported total tokens · {tokens['reported_sum'] if tokens['reported_sum'] is not None else 'NOT VERIFIED'} "
                     f"across {tokens['requests_with_value']} requests with usage. Complete configured-price estimate · {price}.")
    lines.extend([
                  "The JSON records observed token metadata, nullable configured-price estimates, exact settings, and per-query outcomes.",
                  "Production-scale latency and embedding billing are **NOT VERIFIED**. "
                  "Mock captures use the saved original vector for alternate queries and measure fixture execution only.",
                  "", "## Verification and recommendation", "",
                  "Cross-owner, sibling-project and branch provenance checks **PASS**.",
                  report["recommendation"], ""])
    return "\n".join(lines)
