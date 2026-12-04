import json
from collections import Counter
from math import isfinite
from statistics import fmean, median

from app.evaluation.compare_embeddings import DATASET_SHA256, replay_matches, summarize_timings
from app.evaluation.compare_context_compression import restore_sources
from app.evaluation.compare_retrieval_readiness import KIND
from app.evaluation.compression_answers import prepare_prompt, validate_frozen_answer, visible_facts
from app.evaluation.context_compression_report import contrast_count
from app.evaluation.dataset import Answerability
from app.evaluation.hybrid_report import page_metrics
from app.evaluation.reports import build_report, number
from app.evaluation.retrieval import Observation, RankedPassage, RetrievalRun, stable_id
from app.evaluation.retrieval_tuning import Parameters, WARM_REPEATS, select_hits
from app.repositories.research import Passage


def reconstruct(benchmark, question, titles, entry, params):
    candidates = []
    seen = set()
    for row in entry["candidates"]:
        key = row["passage"]
        item = benchmark.catalog[key]
        if (
            key in seen or item.scope != question.scope or row["document"] != item.document or row["page"] != item.page
            or not isfinite(row["distance"]) or row["distance"] > params.distance
        ):
            raise ValueError("Candidate replay contains invalid scope or distance.")
        seen.add(key)
        candidates.append(Passage(
            stable_id(benchmark, "passage", key), stable_id(benchmark, "document", item.document),
            titles[item.document], item.page, item.text, row["distance"],
        ))
    if candidates != sorted(candidates, key=lambda item: (item.distance, item.id)) or len(candidates) > params.scan:
        raise ValueError("Candidate replay violates scan order or limits.")
    ranked, count, pruned = select_hits(candidates, params)
    original = {hit.id: saved for hit, saved in zip(candidates, entry["candidates"], strict=True)}
    if (
        [original[hit.id] for hit in ranked] != entry["ranking"] or count != entry["candidate_count"]
        or [original[hit.id]["passage"] for hit in pruned] != entry["overlap_pruned"]
    ):
        raise ValueError("Candidate replay produced a different ranking.")
    return Observation(tuple(RankedPassage(**row) for row in entry["ranking"]), median(entry["samples_ms"]))


def support(benchmark, question, ranking):
    present = {hit.passage: benchmark.catalog[hit.passage].text for hit in ranking}
    relevant = {key for key in present if question.grades[key] > 0}
    facts = visible_facts(question, present)
    if not present:
        state = "no_results"
    elif not relevant:
        state = "irrelevant_results"
    elif question.answerability is Answerability.AMBIGUOUS:
        state = "ambiguous_evidence"
    elif question.answerability is Answerability.PARTIAL or len(facts) < len(question.facts):
        state = "partial_evidence"
    else:
        state = "sufficient_for_annotated_facts"
    docs = {benchmark.catalog[key].document for key in relevant}
    expected_docs = {benchmark.catalog[key].document for key, grade in question.grades.items() if grade}
    return {
        "state": state, "known_facts": len(question.facts), "fact_ids_retained": sorted(facts),
        "relevant_document_coverage": len(docs) / len(expected_docs) if expected_docs else None,
        "confusable_passages": sum(item.confusable and item.passage in present for item in question.judgments),
    }


def method_report(benchmark, captured, name, parameters):
    cfg = Parameters(**parameters)
    baseline = captured["baseline"]
    titles = {doc.id: doc.title for doc in benchmark.documents}
    observed, details, times, counts = {}, {}, [], []
    for question in benchmark.questions:
        row = captured["observations"][name][question.id]
        samples = row["samples_ms"]
        if len(samples) != WARM_REPEATS or any(not isfinite(value) or value < 0 for value in samples):
            raise ValueError("Warm sample counts or timings changed.")
        answer = reconstruct(benchmark, question, titles, row, cfg)
        observed[question.id] = answer
        details[question.id] = support(benchmark, question, answer.ranking)
        times.extend(samples)
        counts.append(row["candidate_count"])
    retrieval = {**baseline["retrieval"], "top_k": cfg.top_k, "max_cosine_distance": cfg.distance,
                 "candidate_limit": cfg.scan, "overlap_threshold": cfg.overlap}
    run = RetrievalRun(observed, baseline["authorization"], retrieval)
    result = build_report(benchmark, run, {})
    if name == "production":
        if not replay_matches(result, baseline) or any(
            row["ranking"] != old["ranking"] for row, old in zip(result["questions"], baseline["questions"], strict=True)
        ):
            raise ValueError("Timed production control differs from the archived Stage 1 ranking.")
    for item in result["questions"]:
        item.update(details[item["id"]])
    multi = [item for item in result["questions"] if item["category"] == "multi_document"]
    missing = {row["id"]: {"state": row["state"], "result_count": len(row["ranking"])}
               for row in result["questions"] if row["answerability"] == "unanswerable"}
    result.update({
        "parameters": parameters, "supports": dict(Counter(item["state"] for item in details.values())),
        "confusable_passage_occurrences": sum(item["confusable_passages"] for item in details.values()),
        "correct_page": page_metrics(result["questions"]),
        "multi_document_coverage": fmean(item["relevant_document_coverage"] for item in multi),
        "no_evidence": missing, "local_warm_database_ms": summarize_timings(times),
        "scanned_candidates": {"min": min(counts), "mean": fmean(counts), "max": max(counts)},
        "overlap_relevant_passages_pruned": sum(
            question.grades[key] > 0 for question in benchmark.questions
            for key in captured["observations"][name][question.id]["overlap_pruned"]
        ),
    })
    return result


def fixture_checks(benchmark, baseline, captured):
    cases = captured["grounded_fixture"]
    available = [row for row in cases.values() if row is not None]
    no_evidence = [cases[question.id] for question in benchmark.questions if question.answerability is Answerability.UNANSWERABLE]
    retained = []
    for question, row in zip(benchmark.questions, baseline["questions"], strict=True):
        sources = restore_sources(benchmark, question, captured["frozen"][question.id], row["ranking"])
        text_by_key = {item["passage"]: benchmark.catalog[item["passage"]].text for item in row["ranking"]}
        retained.append(contrast_count(question, text_by_key, text_by_key))
        expected_citations = {(str(stable_id(benchmark, "passage", item["passage"])), item["page"],
                               str(stable_id(benchmark, "document", item["document"]))) for item in row["ranking"]}
        fixture = cases[question.id]
        if fixture is not None:
            _, context = prepare_prompt(question.question, tuple(item.passage for item in sources), 120_000)
            validated = validate_frozen_answer(json.dumps(fixture["model_output"]), context, context)
            if validated.status != fixture["status"] or [item.model_dump(mode="json") for item in validated.citations] != fixture["citations"]:
                raise ValueError("Fixture answer or citations changed in replay.")
        if fixture and not all(
            (item["chunk_id"], item["page"], item["document_id"]) in expected_citations
            for item in fixture["citations"]
        ):
            raise ValueError("Grounding fixture cited a source outside the baseline.")
    checks = captured["citation_limitations"]
    if not (checks["invented_quote_rejected"] and checks["unknown_reference_rejected"]):
        raise ValueError("Production citation rejection fixture failed.")
    matches = sum(row["status_matches"] for row in available)
    abstentions = sum(row["status"] == "insufficient_evidence" for row in no_evidence)
    if matches != len(available) or abstentions != len(no_evidence):
        raise ValueError("Grounded regression fixture did not produce its expected answerability outcome.")
    return {
        "source": "Stage 1 fact fixtures through the production prompt builder and validator",
        "checked_cases": len(available), "ambiguous_cases_without_gold_answer": len(cases) - len(available),
        "expected_status_matches": matches,
        "no_evidence_fixture_abstentions": abstentions,
        "checked_contrast_excerpts": sum(retained_count for _, retained_count in retained),
        "fixture_page_citations": sum(len(row["citations"]) for row in available),
        "fixture_invalid_citations": sum(row["invalid_citations"] for row in available),
        "live_grounded_generation": "NOT VERIFIED",
        "live_abstention": "NOT VERIFIED", "citation_semantics": checks,
        "live_grounded_case": captured.get("grounded_live", {"status": "NOT VERIFIED"}),
    }


def decision(configuration):
    values = configuration["retrieval"]
    return [
        ("Gemini Embedding 2 / 768 dimensions", "Provisionally validated", "Best measured embedding quality on the original corpus."),
        ("Cosine distance", "Validated", "Exact scoped PostgreSQL rankings reproduced with the archived embeddings."),
        (f"Distance cutoff {values['max_cosine_distance']}", "Provisionally validated", "Current operating point retains all annotated baseline evidence."),
        (f"Candidate scan {values['candidate_limit']}", "Provisionally validated", "Small-corpus evidence gives no production-load benefit for a change."),
        (f"Same-page overlap {values['overlap_threshold']}", "Provisionally validated", "Synthetic stress fixture verifies suppression and boundary behavior."),
        (f"Final top {values['top_k']}", "Provisionally validated", "Top five retrieves all labeled evidence in the original corpus."),
        (f"Page-local chunks {values['chunk_chars']} / {values['chunk_overlap']} characters", "Provisionally validated",
         "Existing scope and page metadata verified. Long-document quality still needs reviewed cases."),
        ("Original query and full context", "Provisionally validated", "Stage 5 and Stage 6 provided insufficient evidence for changes."),
        ("Exact page citations and stale-source check", "Validated", "Source identity and quote checks pass. Re-indexed chunks receive fresh IDs."),
        ("Semantic claim support and live abstention", "Not verified", "The validator checks citation text. Live claim correctness requires independent evaluation."),
        ("Existing embedding and Gateway timeout policies", "Provisionally validated", "Offline tests cover failures and ambiguous timeouts. Production behavior at scale is unverified."),
        ("Tighter distance and scan variants", "Experimental", "Candidates require larger reviewed validation before considering a setting change."),
        ("Production monitoring and capacity", "Not verified", "Track embedding and SQL latency separately, outcome codes, result count, citation rejection and judged abstention."),
    ]


def live_statistics(raw):
    warm = [sample for sample in raw["samples"] if sample["warm"] and sample["outcome"] == "succeeded"]
    return {
        **raw, "requested": len(raw["samples"]), "warm_successes": len(warm),
        "warm": {key: summarize_timings([sample[key] for sample in warm])
                 for key in ("embedding_ms", "database_ms", "total_ms")},
        "billing": "NOT VERIFIED", "production_scale": "NOT VERIFIED",
    }


def deployment_status(benchmark, captured):
    active = captured.get("deployment")
    if active is None:
        return {"status": "NOT VERIFIED"}
    baseline = captured["baseline"]
    if active["dataset_sha256"] != benchmark.sha256 or active["rankings"].keys() != captured["frozen"].keys():
        raise ValueError("Deployment capture belongs to another benchmark.")
    titles = {doc.id: doc.title for doc in benchmark.documents}
    differences = []
    for question, control in zip(benchmark.questions, baseline["questions"], strict=True):
        expected = [{
            "passage": item["passage"], "document": item["document"], "page": item["page"],
            "distance": item["distance"], "title": titles[item["document"]],
            "chunk_id": str(stable_id(benchmark, "passage", item["passage"])),
            "document_id": str(stable_id(benchmark, "document", item["document"])),
        } for item in control["ranking"]]
        if active["rankings"][question.id] != expected:
            differences.append(question.id)
    checkout = baseline["retrieval"]
    same_settings = all(checkout[field] == value for field, value in active["settings"].items())
    different_paths = sorted(key for key, head in active.get("checkout_hashes", {}).items()
                             if active["readiness_hashes"].get(key) != head)
    passed = not differences and same_settings and all(active["authorization"].values())
    return {
        "status": "PASS" if passed else "FAIL",
        "exact_cases": len(benchmark.questions) - len(differences), "different_cases": differences,
        "settings_match": same_settings, "different_source_modules": different_paths,
        "whole_deployment_parity": "NOT VERIFIED" if different_paths else "MATCHED CHECKED FILES",
        "authorization": active["authorization"],
    }


def report(benchmark, captured, mode):
    baseline = captured["baseline"]
    if (
        benchmark.sha256 != DATASET_SHA256 or captured["inputs"]["dataset_sha256"] != benchmark.sha256
        or baseline["dataset"]["sha256"] != benchmark.sha256
        or not all(baseline["authorization"].values()) or not all(captured["lifecycle"].values())
    ):
        raise ValueError("Benchmark or scoped lifecycle verification failed.")
    methods = {name: method_report(benchmark, captured, name, params) for name, params in captured["parameters"].items()}
    control = methods["production"]
    reduced_noise = []
    stable = []
    for name, method in methods.items():
        if name == "production":
            continue
        if replay_matches(method, control):
            stable.append(name)
        if (
            method["summary"]["scores"] == control["summary"]["scores"]
            and method["multi_document_coverage"] >= control["multi_document_coverage"]
            and method["confusable_passage_occurrences"] < control["confusable_passage_occurrences"]
        ):
            reduced_noise.append(name)
    deployed = deployment_status(benchmark, captured)
    return {
        "kind": KIND, "status": "PASS", "mode": mode, "dataset": baseline["dataset"],
        "baseline_reproduced": True, "retrieval_configuration": baseline["retrieval"],
        "deployed_baseline": deployed,
        "methods": methods, "identical_ranking_alternatives": stable, "reduced_confusable_alternatives": reduced_noise,
        "answerability": fixture_checks(benchmark, baseline, captured),
        "live_embedding_probe": live_statistics(captured["live_embedding"]),
        "configuration_decisions": decision(baseline),
        "judged_expansion": captured["expanded_benchmark"], "verification": captured.get("verification", {}),
        "readiness": {
            "technical_correctness": "VALIDATED IN LOCAL FIXTURES",
            "benchmark_performance": "PROVISIONALLY VALIDATED ON THE ORIGINAL 36 QUESTIONS",
            "production_scale_and_live_grounded_answer_readiness": "NOT VERIFIED",
        },
        "recommendation": "Retain the existing Gemini Embedding 2 vector-only retrieval configuration.",
        "capture": captured,
    }


def timing(entry):
    return " / ".join(f"{entry[key]:.3f}" for key in ("p50", "p95", "max")) if entry else "NOT VERIFIED"


def markdown(result):
    cap = result["capture"]
    base = result["methods"]["production"]
    d = result["dataset"]
    r = result["retrieval_configuration"]
    lines = [
        "# ResearchOS Phase 4 Stage 7 retrieval readiness", "",
        f"**PASS** · {result['mode']} · exact archived rankings, scores and source metadata reproduced.",
        result["recommendation"], "",
        "Technical checks passed locally. Benchmark performance is provisional. Production-scale performance and live "
        "grounded answer readiness remain **NOT VERIFIED**.", "",
        "## Architecture and frozen baseline", "",
        f"Gemini Embedding 2 · {r['dimensions']} dimensions · pgvector exact cosine · distance limit "
        f"{r['max_cosine_distance']} · scan cap {r['candidate_limit']} · same-page overlap {r['overlap_threshold']} · final top {r['top_k']}.",
        f"Page-local chunks are {r['chunk_chars']} characters with {r['chunk_overlap']} characters of overlap. "
        "Published chunks require a ready document and the configured embedding model and dimension.",
        "Production authenticates owners and scopes retrieval to a single project. Grounded answers recheck current source IDs "
        "before returning page citations. PDF parsing runs in a bounded subprocess and indexing publishes replacement chunks under a job lease.",
        f"The benchmark covers {d['questions']} questions, {d['documents']} documents, {d['passages']} passages and {d['scopes']} scopes. "
        f"Dataset SHA-256 {d['sha256']}.", "",
        "## Stage 1–6 decisions", "",
    ]
    deployed = result["deployed_baseline"]
    if deployed["status"] != "NOT VERIFIED":
        lines.insert(-2, f"Deployed backend replay **{deployed['status']}** with {deployed['exact_cases']}/{d['questions']} "
                     "exact ranking and source matches. Effective retrieval settings "
                     + ("matched." if deployed["settings_match"] else "differed."))
        if deployed["different_source_modules"]:
            lines.insert(-2, "Deployed source fingerprints differ for "
                         + ", ".join(deployed["different_source_modules"]) + ". Full deployment parity remains **NOT VERIFIED**.")
    h = {key: item.get("findings", {}) for key, item in cap["history"].items()}
    lines.extend([
        f"- Stage 1 established nDCG@5 {number(h['stage1']['scores']['ndcg']['5'])} and MRR {number(h['stage1']['scores']['mrr'])}.",
        f"- Stage 2 retained Gemini. The tested quantized BGE model reached nDCG@5 {number(h['stage2']['tested_bge_ndcg_at_5'])}.",
        f"- Stage 3 rejected hybrid retrieval. Best tested hybrid nDCG@5 was {number(h['stage3']['best_hybrid_ndcg_at_5'])}.",
        f"- Stage 4 rejected reranking. Best nDCG@5 was {number(h['stage4']['best_ndcg_at_5'])} with median total retrieval "
        f"{h['stage4']['best_median_ms']:.0f} ms.",
        f"- Stage 5 retained original queries after {h['stage5']['live_attempts']} provider attempts and zero changed live embeddings. "
        f"Mock rewrites exercised {h['stage5']['mock_changed']} questions.",
        f"- Stage 6 retained full context. Focused extraction saved {h['stage6']['context_reduction']:.2%} of context and "
        f"{h['stage6']['prompt_reduction']:.2%} of the assembled prompt.", "",
        "## Parameter experiments", "",
        "The production control uses the actual repository. The tuning query first reproduces its exact results, then varies one "
        "setting per run. Two planned combinations follow the single-variable runs. Every result in this table uses the original "
        "Stage 1 metric eligibility rules.", "",
        "| Method | Recall@5 | nDCG@5 | MRR | Correct-page Recall@5 | Multi-doc coverage | Confusable hits | Empty results | Mean candidates | Warm DB ms |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ])
    for name, method in result["methods"].items():
        s = method["summary"]
        row = s["scores"]
        lines.append(f"| {name} | {number(row['recall']['5'])} | {number(row['ndcg']['5'])} | {number(row['mrr'])} | "
                     f"{number(method['correct_page']['recall']['5'])} | {number(method['multi_document_coverage'])} | "
                     f"{method['confusable_passage_occurrences']} | {s['empty_results']} | "
                     f"{method['scanned_candidates']['mean']:.2f} | {timing(method['local_warm_database_ms'])} |")
    lines.extend(["", "Warm DB timings are p50 / p95 / maximum across two measured passes after warm-up. Candidate count is "
                  "the number of rows returned by the scoped vector query before page-overlap filtering.",
                  "Equivalent alternatives · " + (", ".join(result["identical_ranking_alternatives"]) or "none") + ".",
                  "Identical aggregate metrics with fewer confusable passages · "
                  + (", ".join(result["reduced_confusable_alternatives"]) or "none") + ".",
                  "The original corpus has one indexed chunk per judged page and nine chunks per scope. Its results offer limited "
                  "evidence for overlap policy and larger scan caps.", "",
                  "### Page-local chunk sensitivity", "",
                  "| Size / overlap | Chunks | Documents with changed boundaries | Ranking effect |",
                  "| --- | ---: | ---: | --- |"])
    for row in cap["chunking"]:
        lines.append(f"| {row['chunk_chars']} / {row['overlap_chars']} | {row['chunks']} | "
                     f"{row['documents_with_changed_text_or_boundaries']} | {row['ranking_effect']} |")
    expand = result["judged_expansion"]
    lines.extend(["", "The 160-character row is a structural diagnostic outside the supported production size range. Changed layouts "
                  "require new passage vectors and revised passage-level judgments.", "",
                  "## Expanded benchmark", "",
                  f"Target {expand['target']} independently reviewed questions. Approved documents {expand['approved_documents']}. "
                  f"Reviewed questions {expand['reviewed_questions']}. Scored questions {expand['scored']}. "
                  "The new manifest and validator require source rights, stable passage and page IDs, relevance grades and human review records.", "",
                  "## Answerability and citations", "",
                  "Baseline retrieval outcomes · " + ", ".join(f"{key} {value}" for key,value in base["supports"].items()) + ".",
                  "No-evidence cases · " + ", ".join(f"{key} returned {value['result_count']}" for key, value in base["no_evidence"].items()) + "."])
    answers = result["answerability"]
    lines.extend([
        f"Grounding fixtures matched {answers['expected_status_matches']}/{answers['checked_cases']} expected statuses and "
        f"abstained on {answers['no_evidence_fixture_abstentions']} no-evidence questions. "
        f"Verified {answers['fixture_page_citations']} fixture page citations and {answers['checked_contrast_excerpts']} contrast excerpts.",
        "The validator rejected an invented quote and an unknown reference. It accepted an unrelated claim paired with an authentic "
        "quote in the fixture. Semantic entailment and general live abstention remain **NOT VERIFIED**.",
    ])
    sample = answers["live_grounded_case"]
    if sample.get("case"):
        lines.append(f"Single live grounded case {sample['case']} · **{sample['status']}** · "
                     f"{sample.get('answer_status', sample.get('reason', 'unverified'))} · "
                     f"{sample['attempts']} attempt(s) · {sample.get('elapsed_ms', '—')} ms.")
    lines.extend(["", "## Performance and operations", ""])
    live = result["live_embedding_probe"]
    lines.extend([
        f"Live embedding latency probe · {live['status']} · {live['requested']} attempts, {live['warm_successes']} warm successes.",
        f"Latency source · {live.get('source', 'checkout pipeline if requested')}.",
        f"Warm embedding ms · {timing(live['warm']['embedding_ms'])}.",
        f"Warm embedding plus retrieval ms · {timing(live['warm']['total_ms'])}.",
        "Live query timings use isolated synthetic scopes. The existing embedding adapter receives each question independently with a "
        "12-second timeout and one SDK attempt. The application has no query-embedding cache.",
        "PostgreSQL uses scoped joins and cosine sorting. Read-only index inventory and sanitized EXPLAIN ANALYZE data are included in JSON. "
        "The workspace catalog and isolated query plan describe different data sizes. [PostgreSQL 16 EXPLAIN guide](https://www.postgresql.org/docs/16/using-explain.html)", "",
        "## Scope and lifecycle", "",
        "Cross-owner, sibling-project, processing-state, stale-index, replacement-page, deleted-source and repeated-ranking checks **PASS**.",
        "Chunk IDs stay stable for the same index. Re-indexing replaces chunk IDs, so stale citations are invalidated.", "",
        "## Production choices", "", "| Area | Classification | Evidence |", "| --- | --- | --- |",
    ])
    lines.extend(f"| {area} | {classification} | {reason} |" for area, classification, reason in result["configuration_decisions"])
    lines.extend(["", "## Regression and reproducibility", "",
                  "Replay reconstructs ranks and metrics from ordered candidates, saved timing samples, and the original judged dataset "
                  "without PostgreSQL or provider calls. The capture records hashes for the Stage 1 vectors and Stage 1–6 reports. "
                  "See docs/phase-4-final-retrieval-architecture.md for commands and benchmark intake.", ""])
    if result["verification"]:
        lines.extend(["| Check | Result |", "| --- | --- |"])
        lines.extend(f"| {check} | {value} |" for check, value in result["verification"].items())
        lines.append("")
    lines.append(result["recommendation"])
    return "\n".join(lines) + "\n"
