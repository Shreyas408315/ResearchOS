from statistics import fmean
from uuid import UUID

from app.evaluation.compare_embeddings import DATASET_SHA256, replay_matches, summarize_timings, throughput
from app.evaluation.dataset import Benchmark
from app.evaluation.hybrid_report import EXACT_CASES, evidence_change, page_metrics, top_values
from app.evaluation.metrics import RANK_METRICS, aggregate
from app.evaluation.reports import build_report, compare_baseline, number
from app.evaluation.rerank_candidates import DEPTHS, verify_scope
from app.evaluation.reranker import (
    ARTIFACT_BYTES, ARTIFACT_FILE, ARTIFACT_REPOSITORY, ARTIFACT_REVISION, ARTIFACT_SHA256,
    CPU_ARCHIVE_SHA256, MODEL_ID, PAIR_TOKENS, RUNTIME_BUILD, RUNTIME_COMMIT, SPECIAL_TOKEN_RESERVE,
    UPSTREAM_REFERENCE, Candidate, rank_scores,
)
from app.evaluation.retrieval import Observation, RankedPassage, RetrievalRun, stable_id


def rows_to_candidates(benchmark, question, pool, titles):
    candidates = []
    for row in pool["candidates"]:
        stored = benchmark.catalog[row["key"]]
        candidates.append(Candidate(
            row["key"], UUID(row["chunk_id"]), row["document"], row["page"], row["scope"],
            UUID(row["owner_id"]), UUID(row["project_id"]), row["vector_rank"], row["distance"],
            f"{titles[stored.document]}\n{stored.text}",
        ))
    verify_scope(benchmark, question, candidates)
    return tuple(candidates)


def observation(items, timing):
    return Observation(tuple(RankedPassage(row.key, row.document, row.page, row.distance) for row in items), timing)


def retrieval_report(benchmark, observed, baseline):
    return build_report(
        benchmark, RetrievalRun(observed, baseline["authorization"], baseline["retrieval"]), {},
    )


def pool_evidence(benchmark, pools, cutoff):
    details = {}
    recalls = []
    for case in benchmark.questions:
        pool = pools[case.id][:cutoff]
        gold = {key for key, grade in case.grades.items() if grade > 0}
        retrieved = {hit.key for hit in pool}
        recall = len(gold & retrieved) / len(gold) if gold else None
        if recall is not None:
            recalls.append(recall)
        details[case.id] = {"candidates": len(pool), "positive": len(gold & retrieved),
                            "missing": sorted(gold - retrieved), "recall": recall}
    counts = [item["candidates"] for item in details.values()]
    return {
        "requested": cutoff, "min": min(counts), "mean": fmean(counts), "max": max(counts),
        "below_requested": sum(count < cutoff for count in counts),
        "evidence_recall": fmean(recalls), "eligibility_count": len(recalls), "by_question": details,
    }


def group_results(report, baseline):
    report["correct_page"] = page_metrics(report["questions"])
    report["exact_match_subset"] = {
        "questions": list(EXACT_CASES),
        "scores": aggregate([row["metrics"] for row in report["questions"] if row["id"] in EXACT_CASES]),
    }
    report["evidence_delta_vs_production"] = evidence_change(
        report["questions"], {row["id"]: row for row in baseline["questions"]},
    )
    report["unanswerable"] = {
        row["id"]: len(row["ranking"]) for row in report["questions"] if row["answerability"] == "unanswerable"
    }


def reranked_report(benchmark, capture, baseline, pools, depth):
    observed, control, details = {}, {}, {}
    vector_times, scoring_times, scoring_pairs, rerank_times, total_times = [], [], 0, [], []
    final_limit = baseline["retrieval"]["top_k"]
    runs = capture["runs"][str(depth)]
    for case in benchmark.questions:
        key = case.id
        hitset = pools[key][:depth]
        result = runs[key]
        saved_pool = capture["pools"][key]
        vector_ms = saved_pool["vector_ms"] if depth == 5 else saved_pool["candidate_ms"]
        if result["status"] == "scored":
            ranked = rank_scores(hitset, result["scores"], final_limit)
            scoring_times.append(result["model_ms"])
            scoring_pairs += len(hitset)
        elif result["status"] == "no_candidates" and not hitset:
            ranked = ()
        elif result["status"] == "vector_fallback" and not result["scores"] and result["failure"]:
            ranked = hitset[:final_limit]
        else:
            raise ValueError("Invalid reranker result status.")
        if [hit.key for hit in ranked] != result["ranking"]:
            raise ValueError("Saved ranking does not match the candidate and score snapshot.")
        observed[key] = observation(ranked, vector_ms + (result["rerank_ms"] or 0))
        control[key] = observation(hitset[:final_limit], vector_ms)
        by_key = {hit.key: index for index, hit in enumerate(hitset)}
        details[key] = {
            "inference_status": result["status"], "failure": result["failure"],
            "truncated_passages": result["truncated"], "candidate_count": len(hitset),
            "rerank_metadata": [
                {
                    "vector_rank": hit.vector_rank,
                    "score": result["scores"][by_key[hit.key]] if result["scores"] else None,
                    "chunk_id": str(hit.chunk_id),
                    "document_id": str(stable_id(benchmark, "document", hit.document)),
                    "owner_id": str(hit.owner_id),
                    "project_id": str(hit.project_id),
                    "scope": hit.scope,
                }
                for hit in ranked
            ],
        }
        vector_times.append(vector_ms)
        if result["rerank_ms"] is not None:
            rerank_times.append(result["rerank_ms"])
            total_times.append(vector_ms + result["rerank_ms"])
    report = retrieval_report(benchmark, observed, baseline)
    same_pool = retrieval_report(benchmark, control, baseline)
    if not replay_matches(same_pool, baseline):
        raise ValueError("Fixed final limit does not reproduce the unreranked same-pool control.")
    for item in report["questions"]:
        detail = details[item["id"]]
        for rank, metadata in zip(item["ranking"], detail.pop("rerank_metadata"), strict=True):
            rank.update(metadata)
        item.update(detail)
    group_results(report, baseline)
    report.update({
        "candidate_pool": pool_evidence(benchmark, pools, depth),
        "same_pool_vector_control": same_pool["summary"]["scores"],
        "score_delta_vs_same_pool_control": compare_baseline(report, same_pool)["score_delta"],
        "failures_falling_back_to_vector": sum(item["inference_status"] == "vector_fallback" for item in report["questions"]),
        "truncated_passages": sum(item["truncated_passages"] for item in report["questions"]),
        "timing": {
            "vector_ms": summarize_timings(vector_times),
            "model_scoring_ms": summarize_timings(scoring_times),
            "reranking_with_preparation_ms": summarize_timings(rerank_times),
            "query_total_ms": summarize_timings(total_times),
            "scored_pairs": scoring_pairs,
            "scored_pairs_per_s": throughput(scoring_pairs, sum(scoring_times)),
        },
    })
    return report


def comparison(benchmark: Benchmark, capture: dict, mode: str) -> dict:
    if (
        benchmark.sha256 != DATASET_SHA256 or capture["dataset_sha256"] != benchmark.sha256
        or capture["capture_version"] != "stage4-reranking-v1"
    ):
        raise ValueError("Reranking capture does not match the Stage 1 dataset.")
    baseline = capture["baseline"]
    titles = {item.id: item.title for item in benchmark.documents}
    pools = {
        case.id: rows_to_candidates(benchmark, case, capture["pools"][case.id], titles)
        for case in benchmark.questions
    }
    baseline_check = {
        case.id: observation(pools[case.id][:capture["pools"][case.id]["production_count"]],
                             capture["pools"][case.id]["vector_ms"])
        for case in benchmark.questions
    }
    if not replay_matches(retrieval_report(benchmark, baseline_check, baseline), baseline):
        raise ValueError("Candidate capture differs from the archived vector ranking.")

    reranked = {str(depth): reranked_report(benchmark, capture, baseline, pools, depth) for depth in DEPTHS}
    group_results(baseline, baseline)
    baseline["candidate_pool"] = pool_evidence(benchmark, pools, 5)
    base_scores = baseline["summary"]["scores"]
    best = max(reranked, key=lambda key: reranked[key]["summary"]["scores"]["ndcg"]["5"])
    best_scores = reranked[best]["summary"]["scores"]
    ndcg_delta = best_scores["ndcg"]["5"] - base_scores["ndcg"]["5"]
    mrr_delta = best_scores["mrr"] - base_scores["mrr"]
    status = (
        "PASS" if all(baseline["authorization"].values())
        and capture["runtime"]["run_status"] == "started"
        and capture["score_reproducibility"]["status"] == "PASS"
        and not any(report["failures_falling_back_to_vector"] for report in reranked.values()) else "FAIL"
    )
    recommendation = "Retain Gemini vector-only retrieval in production."
    if status == "FAIL":
        recommendation += " The comparison could not establish a reproducible reranking result."
    elif ndcg_delta > 0 and mrr_delta >= 0 and best_scores["recall"]["5"] >= base_scores["recall"]["5"]:
        recommendation += " The candidate merits a held-out quality and CPU serving-budget test before promotion."
    elif ndcg_delta > 0:
        recommendation += " The ranking gain came with an MRR or Recall@5 regression."
    else:
        recommendation += " The candidate did not improve the primary nDCG@5 metric and adds CPU inference to each query."
    return {
        "comparison_kind": "stage4-reranking", "status": status, "mode": mode,
        "dataset": baseline["dataset"], "retrieval_configuration": baseline["retrieval"],
        "model": {
            "id": MODEL_ID, "upstream_reference": UPSTREAM_REFERENCE,
            "repository": ARTIFACT_REPOSITORY, "revision": ARTIFACT_REVISION, "artifact": ARTIFACT_FILE,
            "artifact_bytes": ARTIFACT_BYTES, "artifact_sha256": ARTIFACT_SHA256,
            "quantization": "Q5_K_M", "runtime": "llama.cpp", "runtime_build": RUNTIME_BUILD,
            "runtime_commit": RUNTIME_COMMIT, "cpu_archive_sha256": CPU_ARCHIVE_SHA256,
            "pair_context": PAIR_TOKENS, "special_token_reserve": SPECIAL_TOKEN_RESERVE,
            "tokenizer": "Pinned GGUF XLM-R tokenizer, native paired query/document framing",
            "formatting": "Original question and original document title plus newline plus passage text",
            "score": "Finite raw cross-encoder relevance logit, ordered highest first",
            "tie_break": "Original vector rank, then stable chunk UUID",
        },
        "vector": baseline, "reranked": reranked, "capture": capture,
        "generation_abstention": "NOT VERIFIED", "cost": "NOT VERIFIED",
        "best_pool_by_ndcg_at_5": best,
        "best_delta": {"ndcg_at_5": ndcg_delta, "mrr": mrr_delta},
        "recommendation": recommendation,
    }


def timings(stats):
    return " / ".join(number(stats[key]) for key in ("p50", "p95", "max")) if stats else "—"


def markdown(report: dict) -> str:
    dataset, model, retrieval = report["dataset"], report["model"], report["retrieval_configuration"]
    baseline = report["vector"]
    methods = {"vector-only": baseline, **{f"rerank-{key}": item for key, item in report["reranked"].items()}}
    resources = report["capture"]["runtime"]
    replay = report["capture"]["score_reproducibility"]
    lines = [
        "# ResearchOS Phase 4 Stage 4 cross-encoder reranking", "",
        f"**{report['status']}** · Stage 1 vector baseline reproduced · mode {report['mode']}.", "",
        f"Dataset {dataset['version']} · {dataset['questions']} questions · {dataset['documents']} documents · "
        f"{dataset['passages']} passages · {dataset['scopes']} scopes · SHA-256 {dataset['sha256']}.",
        f"{retrieval['embedding_model']} at {retrieval['dimensions']} dimensions · PostgreSQL {retrieval['server_version']} · "
        f"pgvector {retrieval['pgvector']} · cosine limit {retrieval['max_cosine_distance']} · "
        f"candidate scan cap {retrieval['candidate_limit']} · final top {retrieval['top_k']}.", "",
        "## Model and controls", "",
        f"{model['id']} · {model['quantization']} · artifact revision {model['revision']} · {model['artifact_bytes']:,} bytes.",
        f"Artifact SHA-256 {model['artifact_sha256']}. Runtime {model['runtime_build']} at commit {model['runtime_commit']}.",
        "The reranker scored native XLM-R query/document pairs with the original question and title plus passage. "
        "A 512-token context preserves the question and clips only the passage tail when necessary. "
        "Scores determine order within each authorized pool. Original vector rank and stable chunk ID break ties.",
        "The same unreranked pool returns the same top-five control at each depth. "
        "The experiment retains the production distance cutoff, candidate scan cap, and overlap filter.",
        "", "## Ranking quality", "",
        "Each series uses @1 / @3 / @5 / @10. Five final passages are requested at every pool depth. "
        "The @10 scores treat unfilled positions according to the Stage 1 metric definitions.", "",
        "| Method | Recall | Precision | nDCG | Hit Rate | MRR | Empty rate |",
        "| --- | --- | --- | --- | --- | ---: | ---: |",
    ]
    for label, result in methods.items():
        scores = result["summary"]["scores"]
        series = " | ".join(top_values(scores, name) for name in RANK_METRICS)
        lines.append(f"| {label} | {series} | {number(scores['mrr'])} | {number(result['summary']['empty_result_rate'])} |")
    lines.extend(["", "## Candidate-pool evidence and failure analysis", "",
                  "| Method | Requested | Actual min / mean / max | Full-pool recall | Added / lost evidence@5 | Low-rank flags | Wrong-page flags | Confusable flags |",
                  "| --- | ---: | --- | ---: | --- | ---: | ---: | ---: |"])
    for label, result in methods.items():
        pool = result["candidate_pool"]
        changed = result["evidence_delta_vs_production"]["counts"]["5"]
        failures = result["failure_counts"]
        lines.append(f"| {label} | {pool['requested']} | {pool['min']} / {pool['mean']:.2f} / {pool['max']} | "
                     f"{number(pool['evidence_recall'])} | {changed['recovered']} / {changed['lost']} | "
                     f"{failures.get('relevant_passage_ranked_too_low', 0)} | "
                     f"{failures.get('correct_document_incorrect_page', 0)} | "
                     f"{failures.get('semantically_similar_irrelevant_passage', 0)} |")
    lines.extend(["", "### Category nDCG@5", "",
                  "| Category | Vector | Rerank 5 | Rerank 10 | Rerank 20 |",
                  "| --- | ---: | ---: | ---: | ---: |"])
    categories = ("paraphrase", "terminology", "multi_document", "multi_page", "misleading")
    for name in categories:
        cells = [number(item["by_category"][name]["scores"]["ndcg"]["5"]) for item in methods.values()]
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    exact = [number(item["exact_match_subset"]["scores"]["ndcg"]["5"]) for item in methods.values()]
    lines.append("| Exact names/acronyms | " + " | ".join(exact) + " |")
    page = [number(item["correct_page"]["recall"]["5"]) for item in methods.values()]
    lines.append("| Correct-page Recall@5 | " + " | ".join(page) + " |")
    best = report["reranked"][report["best_pool_by_ndcg_at_5"]]
    before = {item["id"]: item for item in baseline["questions"]}
    changed = []
    for item in best["questions"]:
        old = before[item["id"]]
        if old["metrics"] and item["metrics"]:
            delta = item["metrics"]["ndcg"]["5"] - old["metrics"]["ndcg"]["5"]
            if delta:
                changed.append((delta, old, item))
    if changed:
        lines.extend(["", "### Largest ranking changes for the best pool", ""])
        for delta, old, item in sorted(changed, key=lambda row: (-abs(row[0]), row[2]["id"]))[:6]:
            previous = ", ".join(row["passage"] for row in old["ranking"][:3])
            current = ", ".join(row["passage"] for row in item["ranking"][:3])
            lines.append(f"- {item['id']} · nDCG@5 {delta:+.4f} · vector {previous} · reranked {current}")
    lines.extend(["", "### Unanswerable cases", "",
                  "The four cases have no labeled supporting passages. Counts show returned passages. "
                  "Generation abstention is **NOT VERIFIED**.", "",
                  "| Method | " + " | ".join(baseline["unanswerable"]) + " |",
                  "| --- | " + " | ".join("---:" for _ in baseline["unanswerable"]) + " |"])
    for label, result in methods.items():
        lines.append(f"| {label} | " + " | ".join(map(str, result["unanswerable"].values())) + " |")
    lines.extend(["", "## Latency and resource use", "",
                  "Milliseconds are median / p95 / maximum. Warm cases use measured local runtime calls. "
                  "The total sums vector retrieval and complete reranking for each case. It excludes embedding inference and application routing.", "",
                  "| Method | Vector | Model scoring | Rerank incl. preparation | Query total | Pairs/s |",
                  "| --- | --- | --- | --- | --- | ---: |"])
    lines.append(f"| vector-only | {timings(baseline['summary']['retrieval_ms'])} | — | — | "
                 f"{timings(baseline['summary']['retrieval_ms'])} | — |")
    for depth, item in report["reranked"].items():
        info = item["timing"]
        lines.append(f"| rerank-{depth} | " + " | ".join([
            timings(info["vector_ms"]), timings(info["model_scoring_ms"]), timings(info["reranking_with_preparation_ms"]),
            timings(info["query_total_ms"]), number(info["scored_pairs_per_s"]),
        ]) + " |")
    if resources.get("run_status") == "started":
        peak = resources["peak_sampled_process_tree_rss_bytes"]
        wall, cpu = resources["warm_scoring_wall_s"], resources["server_cpu_seconds"]
        lines.extend(["", f"CPU {resources['hardware']['cpu']} · threads {resources['threads']} · zero VRAM allocation.",
                      f"Cold process/model load {number(resources['cold_load_ms'])} ms. "
                      f"First scoring request {number(resources['cold_first_scoring_ms'])} ms.",
                      f"Sampled peak process-tree working set {peak:,} bytes." if peak else "Peak memory **NOT VERIFIED**.",
                      f"CPU time {number(cpu)} seconds across {number(wall)} seconds of warm scoring, "
                      f"or {number(cpu / wall if cpu is not None else None)} average busy cores.",
                      f"Runtime directory footprint {resources['runtime_directory_bytes']:,} bytes, plus the model artifact."])
    scope_verdict = "PASS" if all(baseline["authorization"].values()) else "FAIL"
    lines.extend(["", "Billing and hosting costs are **NOT VERIFIED**. The benchmark ran a local quantized CPU build on a small synthetic corpus.", "",
                  "## Verification and recommendation", "",
                  f"Cross-owner, sibling-project and returned provenance checks **{scope_verdict}**. "
                  f"Score reproducibility **{replay['status']}** with {replay['observed_pairs']} repeated scores "
                  f"and maximum difference {replay['max_absolute_delta']}.",
                  f"Best observed nDCG@5 used pool {report['best_pool_by_ndcg_at_5']}. "
                  f"Delta vs vector was {number(report['best_delta']['ndcg_at_5'])} nDCG@5 and {number(report['best_delta']['mrr'])} MRR.",
                  report["recommendation"], "",
                  "See docs/phase-4-reranking.md for the pinned assets and offline result replay."])
    return "\n".join(lines) + "\n"
