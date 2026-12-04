from statistics import fmean

from app.evaluation.compare_embeddings import summarize_timings
from app.evaluation.metrics import KS, RANK_METRICS, aggregate
from app.evaluation.reports import compare_baseline

# Keep this slice fixed across strategies. These cases name a concrete entity,
# location, instrument, route, or acronym in the unmodified Stage 1 corpus.
EXACT_CASES = (
    "alder-direct", "alder-misleading", "juniper-direct", "juniper-misleading",
    "linden-direct", "linden-misleading", "mica-terminology", "mica-misleading",
)


def overlap(questions: list[dict]) -> dict:
    rows = []
    for query in questions:
        vector = set(query["vector_candidates"]) - {None}
        lexical = set(query["lexical_candidates"]) - {None}
        union = vector | lexical
        rows.append({
            "id": query["id"], "vector": len(vector), "lexical": len(lexical),
            "common": len(vector & lexical), "union": len(union),
            "jaccard": len(vector & lexical) / len(union) if union else None,
        })
    nonempty = [row["jaccard"] for row in rows if row["jaccard"] is not None]
    return {**{f"mean_{key}": fmean(row[key] for row in rows) for key in ("vector", "lexical", "common", "union")},
            "mean_jaccard": fmean(nonempty) if nonempty else None, "by_question": rows}


def evidence_change(questions: list[dict], baseline: dict[str, dict]) -> dict:
    totals = {str(k): {"recovered": 0, "lost": 0} for k in KS}
    details = {}
    for item in questions:
        gold = {source["passage"] for source in item["expected_evidence"]}
        for k in KS:
            before = gold & {row["passage"] for row in baseline[item["id"]]["ranking"][:k]}
            after = gold & {row["passage"] for row in item["ranking"][:k]}
            recovered, lost = sorted(after - before), sorted(before - after)
            if recovered or lost:
                details.setdefault(item["id"], {})[str(k)] = {"recovered": recovered, "lost": lost}
                totals[str(k)]["recovered"] += len(recovered)
                totals[str(k)]["lost"] += len(lost)
    return {"counts": totals, "by_question": details}


def performance(questions: list[dict]) -> dict:
    groups = {
        "first_pass": [item["passes_ms"][0] for item in questions],
        "warm_passes": [time for item in questions for time in item["passes_ms"][1:]],
    }
    return {
        phase: {
            field: summarize_timings([item[field] for item in times if field in item])
            for field in ("total_ms", "lexical_ms", "vector_ms", "fusion_ms")
        }
        for phase, times in groups.items()
    }


def page_metrics(questions: list[dict]) -> dict:
    scored = [row for row in questions if row["expected_evidence"]]
    recalls = {}
    for k in KS:
        samples = []
        for row in scored:
            expected = {(item["document"], item["page"]) for item in row["expected_evidence"]}
            returned = {(item["document"], item["page"]) for item in row["ranking"][:k]}
            samples.append(len(expected & returned) / len(expected))
        recalls[str(k)] = fmean(samples)
    return {"recall": recalls, "eligible_questions": len(scored)}


def build_comparison(methods: dict, primary: str, resources: dict, passes: int, hashes: dict) -> dict:
    vector = methods["vector"]
    baseline = {item["id"]: item for item in vector["questions"]}
    negative = [item["id"] for item in vector["questions"] if item["answerability"] == "unanswerable"]
    for report in methods.values():
        questions = report["questions"]
        report["timing"] = performance(questions)
        report["candidate_overlap"] = overlap(questions)
        report["evidence_change_vs_vector"] = evidence_change(questions, baseline)
        report["metric_change_vs_vector"] = compare_baseline(report, vector)
        report["correct_page"] = page_metrics(questions)
        report["exact_match_subset"] = {
            "questions": list(EXACT_CASES),
            "scores": aggregate([item["metrics"] for item in questions if item["id"] in EXACT_CASES]),
        }
        report["unanswerable_cases"] = {
            item["id"]: {"returned": len(item["ranking"]), "relevant": 0}
            for item in questions if item["id"] in negative
        }
    clean = all(all(item["authorization"].values()) and item["repeated_rankings_match"] for item in methods.values())
    hybrid = methods[primary]
    change = hybrid["metric_change_vs_vector"]["score_delta"]
    sensitive = ("paraphrase", "terminology", "multi_document")
    subgroup_harm = any(
        hybrid["by_category"][key]["scores"]["recall"]["5"] < vector["by_category"][key]["scores"]["recall"]["5"]
        for key in sensitive
    )
    advances = (clean and change["recall"]["5"] >= 0 and change["ndcg"]["5"] > 0 and change["mrr"] > 0
                and not subgroup_harm)
    decision = (
        "Advance the primary hybrid to held-out evaluation and production-capacity review. Keep the current deployment in place."
        if advances else "Retain Gemini vector-only retrieval. This benchmark does not establish a compelling case for introducing hybrid retrieval."
    )
    return {
        "comparison_version": 1,
        "status": "PASS" if clean else "FAIL",
        "dataset": vector["dataset"],
        "production_vector_reproduced": True,
        "inputs": hashes,
        "metric_policy": vector["metric_policy"],
        "cutoffs": vector["cutoffs"],
        "retrieval_configuration": vector["retrieval"],
        "lexical_configuration": {
            "document": "stored title + passage text, one tsvector per configuration",
            "english-websearch": "pg_catalog.english with websearch_to_tsquery",
            "english-terms": "pg_catalog.english; any native lexeme for plain questions, websearch for explicit syntax",
            "simple-terms": "pg_catalog.simple; any native lexeme for plain questions, websearch for explicit syntax",
            "ranking": "ts_rank_cd with default normalization; score descending, stable chunk UUID ascending",
            "index": "GIN for English and simple in the disposable evaluation schema",
            "resources": resources,
        },
        "fusion": {
            "formula": "sum(1/(k + one-based rank)) over the source lists in which a passage occurs",
            "tie_break": "stable chunk UUID ascending",
            "primary_strategy": primary,
            "vector_pool": "Unchanged production vector results, sliced to the strategy candidate limit",
            "result_limit": vector["retrieval"]["top_k"],
        },
        "performance_protocol": {
            "passes": passes,
            "provider_calls": 0,
            "first_pass": "First query sweep after index construction within the same connected PostgreSQL session.",
            "warm_passes": "Later sweeps in the same session. Method order rotates by question and pass.",
            "database_cold_start": "NOT VERIFIED; PostgreSQL and OS caches were not reset.",
            "hybrid_total": "Measured wall time of sequential vector search, lexical search, and RRF in the same query execution.",
        },
        "unanswerable_question_ids": negative,
        "generation_abstention": "NOT VERIFIED",
        "methods": methods,
        "recommendation": decision,
    }


def n(value: float | None) -> str:
    return "—" if value is None else f"{value:.4f}"


def top_values(scores, metric):
    return " / ".join(n(scores[metric][str(k)]) for k in KS)


def timed(method, field: str, phase: str = "warm_passes"):
    sample = method["timing"][phase][field]
    return " / ".join(n(sample[key]) for key in ("p50", "p95", "max")) if sample else "—"


def markdown(report: dict) -> str:
    methods = report["methods"]
    baseline = methods["vector"]
    main = report["fusion"]["primary_strategy"]
    primary = methods[main]
    settings = report["retrieval_configuration"]
    sizes = report["lexical_configuration"]["resources"]
    lines = [
        "# ResearchOS Phase 4 Stage 3 hybrid retrieval comparison", "",
        f"**{report['status']}** · Stage 1 vector rankings and scores reproduced from saved Gemini vectors.", "",
        f"Dataset {report['dataset']['version']} · {report['dataset']['questions']} questions · "
        f"{report['dataset']['documents']} documents · {report['dataset']['passages']} passages · SHA-256 {report['dataset']['sha256']}.",
        f"PostgreSQL {settings['server_version']} · pgvector {settings['pgvector']} · "
        f"{settings['embedding_model']} at {settings['dimensions']} dimensions · cosine distance.",
        f"Production top K {settings['top_k']} · distance limit {settings['max_cosine_distance']} · "
        f"oversampled candidate cap {settings['candidate_limit']} · overlap threshold {settings['overlap_threshold']}.", "",
        "## Lexical search and fusion", "",
        "PostgreSQL full-text search uses GIN-indexed English and simple tsvectors over the stored title and passage text. "
        "English applies stemming and stop-word removal. Simple preserves token forms. "
        "English websearch provides the native strict baseline. The any-term modes use native lexemes joined by OR "
        "for plain questions and preserve websearch phrase and operator syntax. Ranking uses ts_rank_cd cover density.",
        f"The isolated lexical relation held {sizes['rows']} rows including scope canaries. "
        f"Heap and indexes occupied {sizes['heap_bytes']:,} and {sizes['index_bytes']:,} bytes. "
        f"Index preparation took {n(sizes['build_ms'])} ms.",
        f"RRF sums 1/(k + rank) for each source containing a passage. Stable chunk UUIDs break ties. Primary strategy **{main}**.", "",
        "## Ranking metrics", "",
        "Each slash-separated series uses cutoffs @1 / @3 / @5 / @10. The configured result limit is five. "
        "Precision counts unfilled ranks as zero. Rank aggregates keep the Stage 1 positive-judgment eligibility rule.", "",
        "| Method | Recall | Precision | nDCG | Hit rate | MRR | Empty rate |",
        "| --- | --- | --- | --- | --- | ---: | ---: |",
    ]
    for label, item in methods.items():
        scores = item["summary"]["scores"]
        series = " | ".join(top_values(scores, metric) for metric in RANK_METRICS)
        lines.append(f"| {label} | {series} | {n(scores['mrr'])} | {n(item['summary']['empty_result_rate'])} |")
    lines.extend(["", "## Evidence changes and overlap", "",
                  "Evidence changes count positively judged question–passage pairs. Jaccard is the mean across nonempty candidate unions.", "",
                  "| Hybrid | Avg vector / lexical / shared candidates | Jaccard | Recovered@5 | Lost@5 |",
                  "| --- | --- | ---: | ---: | ---: |"])
    for name, item in methods.items():
        if item["strategy"]["rank_constant"] is None:
            continue
        pools = item["candidate_overlap"]
        evidence = item["evidence_change_vs_vector"]["counts"]["5"]
        counts = " / ".join(n(pools[f"mean_{k}"]) for k in ("vector", "lexical", "common"))
        lines.append(f"| {name} | {counts} | {n(pools['mean_jaccard'])} | {evidence['recovered']} | {evidence['lost']} |")
    lines.extend(["", "### Category results", "",
                  "| Category | Vector R@5 / nDCG@5 | English lexical R@5 / nDCG@5 | Primary hybrid R@5 / nDCG@5 |",
                  "| --- | --- | --- | --- |"])

    def pair(bucket):
        return f"{n(bucket['recall']['5'])} / {n(bucket['ndcg']['5'])}" if bucket else "—"

    for label in baseline["by_category"]:
        values = [pair(item["by_category"][label]["scores"]) for item in (baseline, methods["lexical-english-terms"], primary)]
        lines.append(f"| {label} | " + " | ".join(values) + " |")
    for label, values in (
        ("exact names / acronym subset", [pair(item["exact_match_subset"]["scores"]) for item in (baseline, methods["lexical-english-terms"], primary)]),
        ("correct page Recall@5", [n(item["correct_page"]["recall"]["5"]) for item in (baseline, methods["lexical-english-terms"], primary)]),
    ):
        lines.append(f"| {label} | " + " | ".join(values) + " |")
    lines.extend(["", "### Unanswerable cases", "",
                  "These four questions have zero positively judged passages. Counts below show returned passages. "
                  "Generation abstention is **NOT VERIFIED**.", "",
                  "| Method | " + " | ".join(report["unanswerable_question_ids"]) + " |",
                  "| --- | " + " | ".join("---:" for _ in report["unanswerable_question_ids"]) + " |"])
    for label, item in methods.items():
        found = [str(entry["returned"]) for entry in item["unanswerable_cases"].values()]
        lines.append(f"| {label} | " + " | ".join(found) + " |")
    lines.extend(["", "### Failure labels", "",
                  "| Label | Gemini vector | English lexical | Primary hybrid |",
                  "| --- | ---: | ---: | ---: |"])
    failures = set().union(*(item["failure_counts"] for item in methods.values()))
    for flag in sorted(failures):
        counts = [str(item["failure_counts"].get(flag, 0)) for item in (baseline, methods["lexical-english-terms"], primary)]
        lines.append(f"| {flag.replace('_', ' ')} | " + " | ".join(counts) + " |")
    changed = primary["evidence_change_vs_vector"]["by_question"]
    if changed:
        lines.extend(["", "### Primary hybrid passage changes", ""])
        ordered = sorted(changed, key=lambda key: ("5" not in changed[key], key))
        for key in ordered[:6]:
            cutoff = min(changed[key], key=lambda k: abs(int(k) - 5))
            delta = changed[key][cutoff]
            lines.append(f"- {key} at @{cutoff} · gained {', '.join(delta['recovered']) or 'none'} · "
                         f"lost {', '.join(delta['lost']) or 'none'}")
    lines.extend(["", "## Performance and isolation", "",
                  f"Each method ran {report['performance_protocol']['passes']} passes. Milliseconds are median / p95 / maximum. "
                  "The first sweep followed index construction. Later sweeps share the same session. "
                  "A true cold database start is **NOT VERIFIED**.", "",
                  "| Method | First total | Warm total | Warm vector | Warm lexical | Warm fusion | Scope | Replay |",
                  "| --- | --- | --- | --- | --- | --- | --- | --- |"])
    for label, item in methods.items():
        columns = [timed(item, "total_ms", "first_pass"), timed(item, "total_ms"),
                   timed(item, "vector_ms"), timed(item, "lexical_ms"), timed(item, "fusion_ms")]
        verdict = "PASS" if all(item["authorization"].values()) else "FAIL"
        stability = "PASS" if item["repeated_rankings_match"] else "FAIL"
        lines.append(f"| {label} | " + " | ".join([*columns, verdict, stability]) + " |")
    lines.extend(["", "Timings exclude embedding API calls, SQL connection setup, and the HTTP application. "
                  "Both retrieval sources run sequentially in the hybrid measurement.", "",
                  "## Recommendation", "", report["recommendation"], "",
                  "This corpus has four small synthetic projects and one passage per page. Results characterize the fixed benchmark, "
                  "with production traffic, concurrent workloads, and larger document libraries left for separate evaluation.", "",
                  "See docs/phase-4-hybrid-retrieval.md for the exact CLI and reproducibility steps."])
    return "\n".join(lines) + "\n"
