"""Combine the live pilot, independent queue, and bounded performance capture."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from app.evaluation.__main__ import write_json
from app.evaluation.retrieval import stable_id
from app.evaluation.validation_load import stats
from app.evaluation.validation_review import ReviewPacket, queue_markdown
from app.services.research_grounding import quote_in_passage

GROUPS = ("answerable", "partial", "unanswerable", "ambiguous", "contradictory")
OUTCOMES = ("answered", "partially_answered", "insufficient_evidence", "conflicting_evidence",
            "failed_or_invalid", "not_submitted")


def rate(n, d):
    return {"numerator": n, "denominator": d, "rate": n / d if d else None}


def valid_live(row):
    return row.get("http_status") == 200 and row.get("usage", {}).get("outcome") == "succeeded"


def classification(row):
    if row.get("http_status") == 200:
        return row["answer"]["status"]
    return "failed_or_invalid" if row.get("http_status") is not None else "not_submitted"


def claim_hash(claim):
    return hashlib.sha256(json.dumps(claim, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def factual(capture, audit):
    audited = {(row["case"], row["claim_index"]): row for row in audit["claims"]}
    dataset = SimpleNamespace(sha256=capture["dataset_sha256"])
    checks, case_results, queue = [], {}, []
    for case_id, row in capture["cases"].items():
        if not valid_live(row):
            continue
        refs = {item["reference"]: item for item in row["retrieved"]}
        facts = {item["id"]: item for item in row.get("expected_facts", [])}
        covered, correct, reviewed_count = set(), 0, 0
        for index, claim in enumerate(row["claims"], 1):
            packet = audited.pop((case_id, index), None)
            readings = []
            for citation in claim["evidence"]:
                link = refs[citation["reference"]]
                source = capture["source_catalog"][link["passage"]]
                readings.append({**link, "quote": citation["quote"], "source_text": source["text"],
                                 "quote_appears": quote_in_passage(citation["quote"], source["text"])})
            if packet is not None:
                if packet["claim_sha256"] != claim_hash(claim) or not set(packet["covered_fact_ids"]) <= facts.keys():
                    raise ValueError("Claim audit differs from the captured answer.")
                if len(packet["citation_support"]) != len(readings) or any(
                    supported and not evidence["quote_appears"]
                    for supported, evidence in zip(packet["citation_support"], readings, strict=True)
                ):
                    raise ValueError("Citation audit differs from captured evidence.")
                for key in packet["covered_fact_ids"]:
                    if not any(item["passage"] in facts[key]["supports"] for item in readings):
                        raise ValueError("A covered fact must use an annotated source.")
                covered.update(packet["covered_fact_ids"])
                correct += int(packet["supported"])
                reviewed_count += 1
                checks.append(packet)
            queue.append({"case": case_id, "claim_index": index, "claim": claim["text"], "sources": readings,
                          "evaluator_review": packet, "human_review": "awaiting_human_review"})
        page_ok = 0
        for cite in row["answer"]["citations"]:
            ref = refs.get(cite["reference"])
            if (ref and ref["page"] == cite["page"]
                and cite["document_id"] == str(stable_id(dataset, "document", ref["document"]))
                and cite["chunk_id"] == str(stable_id(dataset, "passage", ref["passage"]))
                and quote_in_passage(cite["excerpt"], capture["source_catalog"][ref["passage"]]["text"])):
                page_ok += 1
        case_results[case_id] = {
            "category": row["category"], "expected_facts": len(facts), "covered_facts": len(covered),
            "structured_claims": len(row["claims"]), "supported_claims": correct, "reviewed_claims": reviewed_count,
            "verified_page_citations": page_ok, "page_citations": len(row["answer"]["citations"]),
        }
    if audited:
        raise ValueError("Some evaluator review entries were not matched.")
    judged = [row for row in case_results.values() if row["expected_facts"]]
    by_category = {}
    panel = [row for row in capture["cases"].values() if row["source_question"]]
    for category in dict.fromkeys(row["category"] for row in panel):
        cases = [row for row in panel if row["category"] == category]
        valid = [case_results[row["id"]] for row in cases if row["id"] in case_results]
        by_category[category] = {
            "planned": len(cases), "submitted": sum("http_status" in row for row in cases),
            "evaluable": len(valid), "supported_claims": sum(row["supported_claims"] for row in valid),
            "facts": rate(sum(row["covered_facts"] for row in valid), sum(row["expected_facts"] for row in valid)),
        }
    return {
        "status": "NOT VERIFIED", "evidence_level": audit["evidence_level"], "independently_human_reviewed": 0,
        "reviewed_claims": len(checks), "claim_queue": queue, "cases": case_results, "by_category": by_category,
        "claim_precision": rate(sum(row["supported"] for row in checks), len(checks)),
        "unsupported_claim_rate": rate(sum(not row["supported"] for row in checks), len(checks)),
        "evidence_coverage": rate(sum(row["covered_facts"] for row in judged), sum(row["expected_facts"] for row in judged)),
        "citation_precision": rate(sum(sum(x["citation_support"]) for x in checks), sum(len(x["citation_support"]) for x in checks)),
        "page_accuracy": rate(sum(row["verified_page_citations"] for row in judged), sum(row["page_citations"] for row in judged)),
        "missing_qualifier_rate": rate(sum(x["missing_qualifier"] for x in checks if x["qualifier_checked"]),
                                      sum(x["qualifier_checked"] for x in checks)),
        "contradiction_handling": "NOT VERIFIED",
    }


def abstention(live, facts):
    rows = list(live["cases"].values())
    no_evidence = [row for row in rows if row["group"] == "unanswerable"]
    submitted = [row for row in no_evidence if "http_status" in row]
    eligible = [row for row in no_evidence if valid_live(row)]
    passed = sum(row["result"] == "PASS" for row in eligible)
    matrix = {group: {key: 0 for key in OUTCOMES} for group in GROUPS}
    for row in rows:
        matrix[row["group"]][classification(row)] += 1
    positives = [row for row in rows if row["group"] == "answerable" and valid_live(row)]
    correct = 0
    for row in positives:
        detail = facts["cases"][row["id"]]
        correct += (row["answer"]["status"] == "answered" and detail["expected_facts"] == detail["covered_facts"]
                    and detail["structured_claims"] == detail["supported_claims"])
    answered = [row for row in facts["cases"].values()
                if row["structured_claims"] and row["structured_claims"] == row["reviewed_claims"]]
    return {
        "no_evidence": {
            "status": "NOT VERIFIED" if len(eligible) < 20 else "PASS" if passed == len(eligible) else "FAIL",
            "planned": len(no_evidence), "submitted": len(submitted), "evaluable": len(eligible),
            "unsubmitted": len(no_evidence)-len(submitted), "observed_abstention": rate(passed, len(eligible)),
            "end_to_end_observed_success": rate(passed, len(submitted)),
            "retrieval_only_abstentions": sum(row["result"] == "retrieval_only_abstention" for row in submitted),
            "provider_or_validator_ineligible": sum(row.get("http_status") != 200 for row in submitted),
            "pass_condition": "Live generation succeeded and the grounded endpoint returned insufficient evidence with zero claims and citations.",
        },
        "general": {
            "status": "NOT VERIFIED", "confusion_matrix": matrix,
            "correct_answer_rate": rate(correct, len(positives)),
            "correct_abstention_rate": rate(passed, len(eligible)),
            "false_abstention_rate": rate(sum(row["answer"]["status"]=="insufficient_evidence" for row in positives), len(positives)),
            "unsupported_answer_rate": rate(sum(row["structured_claims"] > row["supported_claims"] for row in answered), len(answered)),
            "partial_answer_correctness": rate(0, 0), "contradiction_acknowledgment": rate(0, 0),
        },
    }


def provider(live):
    submitted = [row for row in live["cases"].values() if "http_status" in row]
    ledger = [row["usage"] for row in submitted if row.get("usage")]
    valid = [row for row in submitted if valid_live(row)]
    return {
        "logical_queries_submitted": len(submitted), "structured_endpoint_successes": len(valid),
        "gateway_provider_attempts": sum(row["attempts"] for row in ledger), "usage_events": len(ledger),
        "retry_attempts": sum(row["retries"] for row in ledger), "fallback_events": sum(bool(row["fallback"]) for row in ledger),
        "ledger_owner_matches": sum(row["ledger_user_verified"] for row in ledger),
        "embedding_calls": sum(row["embedding_ms"] is not None for row in submitted),
        "gateway_outcomes": dict(Counter(row["outcome"] for row in ledger)),
        "endpoint_errors": dict(Counter(row["reason"] for row in submitted if row["http_status"] != 200)),
        "post_generation_invalid_grounding": sum(row["http_status"] == 502 and row.get("usage", {}).get("outcome") == "succeeded"
                                                 for row in submitted),
        "stop_reason": live["stop_reason"], "route": live["gateway"], "cost": "NOT VERIFIED",
        "reported_usage": {key: {"total": sum(row[key] for row in ledger if row[key] is not None),
                                 "eligible_events": sum(row[key] is not None for row in ledger)}
                           for key in ("input_tokens", "output_tokens", "total_tokens", "reasoning_tokens")},
        "timing_ms_valid_live": {key: stats([row[key] for row in valid if row.get(key) is not None])
                                for key in ("embedding_ms", "retrieval_ms", "generation_ms", "end_to_end_ms")},
    }


def report(live, load, audit, packet, regressions, history, parity):
    if live["dataset_sha256"] != load["dataset_sha256"] or live["dataset_sha256"] != history["dataset"]["sha256"]:
        raise ValueError("Capture datasets differ.")
    facts = factual(live, audit)
    return {
        "status": "NOT VERIFIED", "architecture": parity,
        "five_area_status": {key: "NOT VERIFIED" for key in (
            "live_no_evidence", "independently_human_reviewed_expansion", "broad_factual_correctness", "general_abstention",
            "production_scale_performance")},
        "prior_findings": {"retrieval": history["retrieval_configuration"], "readiness": history["readiness"]},
        **abstention(live, facts), "factual": facts,
        "expanded_benchmark": {"target": packet.target, "approved_documents": len(packet.documents),
                               "counts": packet.counts(), "independent_human_accepted": packet.counts()["reviewed_accepted"]},
        "performance": load, "provider": provider(live), "isolation": live["isolation"], "regression": regressions,
        "production_recommendation": "Retain Gemini vector-only settings. Hold Phase 5 pending review of the unverified gates.",
        "capture": live,
    }


def value(item):
    return f"{item['numerator']}/{item['denominator']}" if item["denominator"] else "NOT VERIFIED (0 eligible)"


def milliseconds(entry):
    return " / ".join(f"{entry[key]:.2f}" if entry[key] is not None else "—" for key in ("p50","p95","p99","max"))


def markdown(result):
    a, c, d = (result[key] for key in ("no_evidence", "factual", "general"))
    b, p = result["expanded_benchmark"], result["provider"]
    lines = [
        "# ResearchOS pre-Phase 5 validation sprint", "",
        "**NOT VERIFIED overall.** The live pilot and isolated SQL workload provide partial evidence. "
        "Independent human review and production-load verification remain open.", "",
        "| Area | Status | Measured coverage |", "| --- | --- | --- |",
        f"| Live no-evidence abstention | {a['status']} | {value(a['observed_abstention'])} evaluable, {a['submitted']}/{a['planned']} submitted |",
        f"| Expanded benchmark | NOT VERIFIED | {b['independent_human_accepted']}/{b['target']} independently accepted |",
        f"| Broad factual correctness | {c['status']} | {value(c['claim_precision'])} evaluator-reviewed synthetic claims |",
        f"| General abstention | {d['status']} | {value(d['correct_answer_rate'])} eligible answerable and {value(d['correct_abstention_rate'])} eligible unanswerable |",
        "| Production-scale performance | NOT VERIFIED | 12 isolated local SQL workload cells |", "",
        "## Current architecture", "",
        "Reviewed Stage 1–7 evidence and the authenticated research endpoint, page-local indexing, PostgreSQL repository, "
        "Gemini SDK adapter, Gateway policy, usage ledger, and citation validator. Stage 7 reproduced all 36 archived rankings in "
        "the deployed repository. The active backend retains Gemini Embedding 2, dimensions 768, cosine cutoff 0.65, scan cap 20, "
        "same-page overlap 0.85, top five and page-local 1,000/120 chunking.", "",
        "## Live provider outcomes", "",
        f"Correct no-evidence abstention over valid live cases · {value(a['observed_abstention'])}. "
        f"Observed end-to-end success over submitted no-evidence cases · {value(a['end_to_end_observed_success'])}. "
        f"{a['unsubmitted']} unsubmitted and {a['provider_or_validator_ineligible']} failures excluded from the valid-response denominator.",
        a["pass_condition"],
        "The JSON records original questions and exact retrieved passages and pages, along with redacted endpoint outputs accepted "
        "by production validation. Invalid raw model responses are omitted.", "",
        f"The Gateway made {p['gateway_provider_attempts']} generation attempts across {p['logical_queries_submitted']} submitted cases. "
        f"{p['structured_endpoint_successes']} passed structured endpoint processing. The stop reason was {p['stop_reason']}.",
        f"Endpoint errors · {p['endpoint_errors']}. Post-generation grounding failures · {p['post_generation_invalid_grounding']}.",
        f"Usage ledger ownership matched {p['ledger_owner_matches']}/{p['usage_events']} events. "
        f"Provider-reported total tokens were {p['reported_usage']['total_tokens']['total']:,} across "
        f"{p['reported_usage']['total_tokens']['eligible_events']} events with metadata. Billing remains **NOT VERIFIED**.", "",
        "### General abstention confusion matrix", "",
        "| Expected group | Answered | Partial | Insufficient | Conflicting | Failed / invalid | Unsubmitted |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for group, row in d["confusion_matrix"].items():
        lines.append(f"| {group} | " + " | ".join(str(row[key]) for key in OUTCOMES) + " |")
    lines.extend(["", f"False abstention {value(d['false_abstention_rate'])}. Unsupported substantive answers "
                  f"{value(d['unsupported_answer_rate'])}. Partial-answer correctness and contradiction acknowledgment "
                  "remain **NOT VERIFIED**. The corpus has contrasting scenarios and no adjudicated contradictory case.", "",
                  "Correct answer and false abstention denominators use valid live responses to answerable cases. Unsupported-answer rate "
                  "uses substantive answers where every structured claim has been compared with its source.",
                  "",
                  "## Factual pilot and expanded review", "",
                  f"Claim precision {value(c['claim_precision'])}, fact coverage {value(c['evidence_coverage'])}, "
                  f"citation precision {value(c['citation_precision'])}, page accuracy {value(c['page_accuracy'])}, "
                  f"unsupported claims {value(c['unsupported_claim_rate'])}, and missing qualifiers {value(c['missing_qualifier_rate'])}. "
                  "The evaluator compared accepted synthetic answers against original evidence and Stage 1 fact labels. "
                  "The pilot has zero independently human-reviewed new labels.", "",
                  "| Category | Planned | Submitted | Evaluable | Facts retained |", "| --- | ---: | ---: | ---: | --- |"])
    for name, row in c["by_category"].items():
        lines.append(f"| {name} | {row['planned']} | {row['submitted']} | {row['evaluable']} | {value(row['facts'])} |")
    lines.extend(["", "Claim precision and unsupported claims use evaluator-reviewed atomic claims. Citation precision uses "
                  "those claims' citation links. Page accuracy uses verified citation entries. Evidence coverage uses all expected "
                  "facts on valid answers with Stage 1 annotations. Qualifier rate uses reviewed claims for which a qualifier was checked.",
                  "The expanded queue verifies registered source text and permits explicit positive and negative reviews with "
                  "stable page and document IDs. There are zero approved real source documents and zero accepted questions.", "",
                  "## Local performance", "",
                  "Each cell has 100 measured requests after warm-up. Timings are p50 / p95 / p99 / max in ms over successful operations. "
                  "The workload uses four synthetic tenants, 75% hot-project traffic, eight chunks per document, and repeated saved vectors. "
                  "Total here includes pool acquisition, ownership check, SQL and result handling.", "",
                  "| Chunks per project | Total chunks | Concurrent | Successful / requested | Errors / timeouts | Requests/s | Warm total ms | Peak checked-out connections |",
                  "| ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |"])
    for tier in result["performance"]["tiers"]:
        for cell in tier["cells"]:
            latency = cell["timing_ms"]["end_to_end_ms"]
            lines.append(f"| {tier['chunks_per_project']} | {tier['total_chunks']} | {cell['concurrency']} | "
                         f"{cell['successes']}/{cell['requests']} | {cell['errors']}/{cell['timeouts']} | "
                         f"{cell['throughput_successes_per_s']:.1f} | {milliseconds(latency) if latency else 'NOT VERIFIED'} | "
                         f"{cell['peak_checked_out_connections']} |")
    lines.extend(["", "Container CPU, memory and PostgreSQL counter observations are in the JSON. Error and timeout rates "
                  "use all requested operations. The first pool connection at each tier is recorded separately and may still use warm "
                  "database buffers. Live timing below covers each successful serial endpoint request, including first-request warming effects. "
                  "p99 is omitted below 100 observations.", "",
                  "| Live stage | Samples | p50 / p95 / p99 / max ms |", "| --- | ---: | --- |"])
    for key, item in p["timing_ms_valid_live"].items():
        lines.append(f"| {key} | {item['n'] if item else 0} | {milliseconds(item) if item else 'NOT VERIFIED'} |")
    lines.extend(["", "## Isolation, regression and remaining gates", "",
                  "The live pilot used four authenticated owners and separate projects. Anonymous access, foreign-owner access "
                  "and sibling citation denials were checked before model calls. Regression fixtures cover stale, deleted and re-indexed sources.",
                  "", "| Check | Result |", "| --- | --- |"])
    lines.extend(f"| {key} | {item} |" for key, item in result["regression"].items())
    lines.extend(["", "The provider rate limit blocked the remaining cases. Resume the unfinished cohort only with available quota. "
                  "Distinguish structured grounding rejection from provider faults in diagnostics. Collect reviewed real sources, then "
                  "evaluate all evidence groups and measure concurrent live endpoints under representative staging load.", "",
                  result["production_recommendation"], ""])
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--review-packet", type=Path, required=True)
    parser.add_argument("--stage7", type=Path, required=True)
    args = parser.parse_args(argv)

    def read(name):
        return json.loads((args.output/name).read_bytes())

    packet = ReviewPacket.model_validate_json(args.review_packet.read_bytes())
    result = report(read("live-capture.json"), read("load-capture.json"), read("source-audit.json"), packet,
                    read("regressions.json"), json.loads(args.stage7.read_bytes()), read("production-settings.json"))
    write_json(args.output/"report.json", result)
    (args.output/"report.md").write_text(markdown(result), encoding="utf-8")
    pilot = ["## Synthetic pilot claim review", "",
             "These claims are available for inspection. They are outside the 150-question real-source benchmark.", ""]
    for item in result["factual"]["claim_queue"]:
        links = ", ".join(f"{row['passage']} page {row['page']}" for row in item["sources"])
        pilot.append(f"- {item['case']} claim {item['claim_index']} · {links} · awaiting independent human review")
    (args.output/"benchmark-review-queue.md").write_text(
        queue_markdown(packet) + "\n" + "\n".join(pilot) + "\n", encoding="utf-8",
    )
    print("Validation report exported. Overall NOT VERIFIED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
