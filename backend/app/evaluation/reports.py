from collections import Counter
from math import ceil, isfinite
from statistics import fmean, median
from typing import Literal

from pydantic import model_validator

from app.evaluation.dataset import Answerability, Benchmark, Category, Identifier, PageNumber, Question, Record
from app.evaluation.metrics import KS, RANK_METRICS, aggregate, score
from app.evaluation.retrieval import Digest, Observation, RetrievalRun

REPORT_VERSION = 1
METRIC_POLICY = "positive-judgments-graded-dcg-fixed-k-v1"


class CitationObservation(Record):
    document: Identifier
    passage: Identifier
    page: PageNumber
    claim_review: Literal["unreviewed", "matches_fact", "unsupported"] = "unreviewed"
    fact: Identifier | None = None

    @model_validator(mode="after")
    def fact_requires_review(self):
        if bool(self.fact) != (self.claim_review == "matches_fact"):
            raise ValueError("Only a manually matched claim may name a fact.")
        return self


class CitationReview(Record):
    dataset_sha256: Digest
    questions: dict[Identifier, tuple[CitationObservation, ...]]


def citation_accuracy(benchmark: Benchmark, run: RetrievalRun, review: CitationReview | None) -> dict:
    if review is None:
        return {"status": "not_measured", "reason": "No manually reviewed generation citations supplied."}
    questions = {item.id: item for item in benchmark.questions}
    if review.dataset_sha256 != benchmark.sha256 or not review.questions.keys() <= run.questions.keys():
        raise ValueError("Citation review does not match the evaluated dataset and questions.")
    documents = {item.id: item for item in benchmark.documents}
    totals: Counter = Counter()
    for question_id, items in review.questions.items():
        question = questions[question_id]
        retrieved = {(hit.document, hit.passage, hit.page) for hit in run.questions[question_id].ranking}
        for item in items:
            doc = documents.get(item.document)
            valid_document = doc is not None and doc.scope == question.scope
            valid_page = valid_document and any(page.page == item.page for page in doc.pages)
            matching_passage = valid_page and any(
                page.id == item.passage and page.page == item.page for page in doc.pages
            )
            retrieved_evidence = matching_passage and (item.document, item.passage, item.page) in retrieved
            totals.update(
                citations=1, valid_document=int(valid_document), valid_page=int(valid_page),
                consistent_provenance=int(matching_passage), retrieved_evidence=int(retrieved_evidence),
            )
            if item.claim_review != "unreviewed":
                fact = question.facts_by_id.get(item.fact)
                if item.fact and fact is None:
                    raise ValueError("Manually matched citation must reference a labeled fact for its question.")
                supported = matching_passage and fact is not None and item.passage in fact.supports
                totals.update(reviewed_claims=1, claim_support=int(supported),
                              fully_supported=int(retrieved_evidence and supported))
    count, reviewed = totals["citations"], totals["reviewed_claims"]
    return {
        "status": "manual_review" if count else "not_measured",
        "citations": count,
        "reviewed_claims": reviewed,
        **{
            f"{field}_rate": totals[field] / count if count else None
            for field in ("valid_document", "valid_page", "consistent_provenance", "retrieved_evidence")
        },
        "claim_support_rate": totals["claim_support"] / reviewed if reviewed else None,
        "fully_supported_rate": totals["fully_supported"] / reviewed if reviewed else None,
    }


def summarize_questions(questions: list[dict]) -> dict:
    total = len(questions)
    timings = sorted(item["retrieval_ms"] for item in questions)
    empty = sum(not item["ranking"] for item in questions)
    missing = [item for item in questions if item["answerability"] == Answerability.UNANSWERABLE]
    return {
        "query_count": total,
        "relevance_query_count": sum(item["metrics"] is not None for item in questions),
        "retrieved_passages": sum(len(item["ranking"]) for item in questions),
        "empty_results": empty,
        "empty_result_rate": empty / total if total else None,
        "unsupported_passage_surface_rate": (
            sum(bool(item["ranking"]) for item in missing) / len(missing) if missing else None
        ),
        "retrieval_ms": {
            "mean": fmean(timings), "p50": median(timings), "p95": timings[ceil(.95 * total) - 1],
            "max": timings[-1],
        } if timings else None,
        "scores": aggregate([item["metrics"] for item in questions]),
    }


def report_question(benchmark: Benchmark, case: Question, observed: Observation) -> dict:
    gold = {key: grade for key, grade in case.grades.items() if grade > 0}
    gold_documents = {benchmark.catalog[key].document for key in gold}
    gold_pages = {(benchmark.catalog[key].document, benchmark.catalog[key].page) for key in gold}
    confusable = {item.passage for item in case.judgments if item.confusable}
    ranking = [
        {"rank": index, "passage": hit.passage, "document": hit.document, "page": hit.page,
         "distance": hit.distance, "grade": case.grades.get(hit.passage)}
        for index, hit in enumerate(observed.ranking, start=1)
    ]
    found = {row["passage"] for row in ranking} & gold.keys()
    top_three = {row["passage"] for row in ranking[:3]}
    failures = []
    if any(row["passage"] is None for row in ranking):
        failures.append("project_scope_filtering_issue")
    if gold.keys() - found:
        failures.append("relevant_passage_not_retrieved")
    if found and (ranking[0]["passage"] not in gold or found - top_three):
        failures.append("relevant_passage_ranked_too_low")
    if any(row["passage"] in confusable for row in ranking):
        failures.append("semantically_similar_irrelevant_passage")
    if any(row["document"] in gold_documents and (row["document"], row["page"]) not in gold_pages for row in ranking):
        failures.append("correct_document_incorrect_page")
    if case.category == Category.MULTI_DOCUMENT and {benchmark.catalog[key].document for key in found} < gold_documents:
        failures.append("multi_document_evidence_incomplete")
    if not gold and ranking:
        failures.append("missing_evidence_detection_issue")
    return {
        "id": case.id, "scope": case.scope, "category": case.category.value,
        "answerability": case.answerability.value,
        "expected_evidence": [
            {"passage": key, "document": benchmark.catalog[key].document,
             "page": benchmark.catalog[key].page, "grade": grade}
            for key, grade in sorted(gold.items())
        ],
        "missing_passages": sorted(gold.keys() - found),
        "ranking": ranking, "retrieval_ms": observed.retrieval_ms,
        "metrics": score([row["passage"] for row in ranking], case.grades),
        "failures": failures,
    }


def build_report(
    benchmark: Benchmark, run: RetrievalRun, config: dict, review: CitationReview | None = None,
) -> dict:
    questions = [
        report_question(benchmark, case, run.questions[case.id])
        for case in benchmark.questions if case.id in run.questions
    ]
    return {
        "report_version": REPORT_VERSION, "metric_policy": METRIC_POLICY, "cutoffs": list(KS),
        "dataset": {"version": benchmark.version, "sha256": benchmark.sha256,
                    "scopes": len(benchmark.scopes), "documents": len(benchmark.documents),
                    "passages": len(benchmark.catalog), "questions": len(benchmark.questions)},
        "retrieval": {**config, **run.database},
        "authorization": run.authorization,
        "summary": summarize_questions(questions),
        "by_category": {
            category.value: summarize_questions([item for item in questions if item["category"] == category])
            for category in Category
        },
        "by_answerability": {
            status.value: summarize_questions([item for item in questions if item["answerability"] == status])
            for status in Answerability
        },
        "failure_counts": dict(sorted(Counter(flag for item in questions for flag in item["failures"]).items())),
        "citation_accuracy": citation_accuracy(benchmark, run, review),
        "questions": questions,
    }


def compare_baseline(current: dict, baseline: dict) -> dict:
    try:
        if (
            current["dataset"]["sha256"] != baseline["dataset"]["sha256"]
            or any(current[key] != baseline[key] for key in ("report_version", "metric_policy", "cutoffs"))
            or {item["id"] for item in current["questions"]} != {item["id"] for item in baseline["questions"]}
        ):
            raise ValueError
        source, target = baseline["summary"]["scores"], current["summary"]["scores"]
        if (source is None) != (target is None):
            raise ValueError
        delta = None
        if source is not None:
            delta = {
                metric: {str(k): difference(target[metric][str(k)], source[metric][str(k)]) for k in KS}
                for metric in RANK_METRICS
            }
            delta["mrr"] = difference(target["mrr"], source["mrr"])
        return {
            "score_delta": delta,
            "empty_result_rate_delta": difference(current["summary"]["empty_result_rate"],
                                                  baseline["summary"]["empty_result_rate"]),
        }
    except (KeyError, TypeError, ValueError):
        raise ValueError("Baseline is not comparable with this dataset, metric version and evaluated cases.") from None


def difference(current, baseline):
    if current is None and baseline is None:
        return None
    if not all(isinstance(value, (float, int)) and not isinstance(value, bool) and isfinite(value)
               for value in (current, baseline)):
        raise ValueError("Incompatible baseline metric.")
    return current - baseline


def number(value: float | None) -> str:
    return "—" if value is None else f"{value:.4f}"


def markdown(report: dict) -> str:
    dataset, summary, config = report["dataset"], report["summary"], report["retrieval"]
    lines = [
        "# ResearchOS retrieval evaluation", "",
        f"Dataset **{dataset['version']}** · {dataset['scopes']} scopes · {dataset['documents']} documents · "
        f"{dataset['passages']} passages · {summary['query_count']} queries", "",
        f"Dataset SHA-256: `{dataset['sha256']}`", "",
        "## Retrieval configuration", "",
        *[f"- {key.replace('_', ' ')}: `{value}`" for key, value in config.items()], "",
        "## Overall results", "",
        f"{summary['retrieved_passages']} passages returned across {summary['query_count']} queries. "
        f"{summary['empty_results']} queries returned no passages. "
        f"Rank metrics cover {summary['relevance_query_count']} queries with positively judged evidence.", "",
        "| Metric | @1 | @3 | @5 | @10 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    results = summary["scores"]
    for metric in RANK_METRICS:
        values = [number(results[metric][str(k)] if results else None) for k in KS]
        lines.append("| " + " | ".join([metric.replace("_", " "), *values]) + " |")
    lines.extend([
        "", f"MRR: **{number(results['mrr'] if results else None)}**.", "",
        "Precision uses K as its denominator. Unfilled positions contribute zero. "
        "Cutoffs above the configured top K measure the returned shortlist.", "",
        "### Retrieval latency (milliseconds)", "",
        "This measures the repository call, including the database query and overlap filtering.", "",
        "| Mean | p50 | p95 | Max |", "| ---: | ---: | ---: | ---: |",
        "| " + " | ".join(number((summary["retrieval_ms"] or {}).get(key)) for key in ("mean", "p50", "p95", "max")) + " |",
        "", "### By expected answerability", "",
        "| Group | Queries | No results | Recall@5 | MRR | Passages surfaced without gold evidence |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ])
    for label, group in report["by_answerability"].items():
        outcomes = group["scores"]
        lines.append(
            f"| {label} | {group['query_count']} | {group['empty_results']} | "
            f"{number(outcomes['recall']['5'] if outcomes else None)} | "
            f"{number(outcomes['mrr'] if outcomes else None)} | {number(group['unsupported_passage_surface_rate'])} |"
        )
    lines.extend(["", "### By question category", "",
                  "| Category | Queries | Recall@5 | nDCG@5 | MRR |",
                  "| --- | ---: | ---: | ---: | ---: |"])
    for label, group in report["by_category"].items():
        outcomes = group["scores"]
        lines.append(
            f"| {label} | {group['query_count']} | {number(outcomes['recall']['5'] if outcomes else None)} | "
            f"{number(outcomes['ndcg']['5'] if outcomes else None)} | {number(outcomes['mrr'] if outcomes else None)} |"
        )
    lines.extend(["", "## Authorization and citation review", ""])
    lines.extend(f"- {key.replace('_', ' ')}: **{'PASS' if value else 'FAIL'}**"
                 for key, value in report["authorization"].items())
    lines.extend(["", f"Citation review: **{report['citation_accuracy']['status']}**."])
    if report["citation_accuracy"]["status"] == "manual_review":
        lines.extend(f"- {key.replace('_', ' ')}: {number(value)}"
                     for key, value in report["citation_accuracy"].items() if key.endswith("_rate"))
    lines.extend(["", "## Failure analysis", "",
                  "A missing-evidence flag means retrieval surfaced passages for a question with no positive judgments. "
                  "This run does not evaluate answer generation or abstention accuracy.", ""])
    lines.extend(f"- {key.replace('_', ' ')}: {value}" for key, value in report["failure_counts"].items())
    for item in report["questions"]:
        if not item["failures"]:
            continue
        rankings = ", ".join(
            f"{row['rank']}. {row['passage'] or '[scope violation]'} "
            f"(p. {row['page'] or '—'}, grade {row['grade'] if row['grade'] is not None else '—'}, "
            f"distance {number(row['distance'])})" for row in item["ranking"]
        )
        lines.extend(["", f"**{item['id']}** · {', '.join(flag.replace('_', ' ') for flag in item['failures'])}",
                      f"- Missing evidence: {', '.join(item['missing_passages']) or '—'}",
                      f"- Ranking: {rankings or 'no passages'}"])
    if comparison := report.get("comparison"):
        lines.extend(["", "## Baseline comparison", "",
                      f"MRR delta: {number((comparison['score_delta'] or {}).get('mrr'))}. "
                      f"Empty-result rate delta: {number(comparison['empty_result_rate_delta'])}."])
    return "\n".join(lines) + "\n"
