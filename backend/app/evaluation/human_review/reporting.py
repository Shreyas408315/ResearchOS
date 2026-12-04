from .records import Reference, TARGET, canonical, sha
from .workflow import require


def stamp(event, receipts):
    return {"actor": event.actor, "timestamp": event.signed_at.isoformat(), "event_sha256": event.digest,
            "receipt_sha256": receipts[event.digest]}


def manifest(workflow, head, receipts):
    documents = {}
    questions = []
    for identifier, revisions in sorted(workflow.questions.items()):
        current = revisions[-1]
        if workflow.question_status(current) != "approved":
            continue
        question = current.submission.payload
        for ref in question.sources:
            state = workflow.source_ref(ref)
            source = state.submission.payload
            documents[ref.id] = {
                **ref.model_dump(mode="json"), "file_sha256": source.file_sha256,
                "submission": stamp(state.submission, receipts),
                "approval": stamp(next(iter(state.reviews.values())), receipts),
            }
        questions.append({
            "id": identifier, "revision": current.submission.target.revision,
            "original_submission": stamp(revisions[0].submission, receipts),
            "submission": stamp(current.submission, receipts),
            "sources": [ref.model_dump(mode="json") for ref in question.sources],
            "approvals": [stamp(event, receipts) for _, event in sorted(current.reviews.items())],
            "adjudication": stamp(current.adjudication, receipts) if current.adjudication else None,
        })
    body = {"schema_version": 1, "dataset_version": workflow.root.dataset_version,
            "baseline": workflow.root.baseline, "root_sha256": workflow.root_hash, "head_sha256": head,
            "target": TARGET, "eligible_sources": list(dict(sorted(documents.items())).values()),
            "eligible_questions": questions}
    return {**body, "manifest_sha256": sha(canonical(body))}


def verify_manifest(journal, artifact, *, expected_root, expected_head):
    workflow, head, receipts = journal.read(at_head=expected_head)
    require(workflow.root_hash == expected_root, "Manifest root does not match the independently saved roster pin")
    require(canonical(manifest(workflow, head, receipts)) == canonical(artifact), "Manifest does not match the journal")
    return workflow


def evaluator_dataset(journal, artifact, *, expected_root, expected_head):
    workflow = verify_manifest(journal, artifact, expected_root=expected_root, expected_head=expected_head)
    return {
        "dataset_version": workflow.root.dataset_version,
        "manifest_sha256": artifact["manifest_sha256"],
        "sources": [{"reference": {"id": row["id"], "revision": row["revision"]},
                     "title": source.title, "file_sha256": source.file_sha256, "pages": source.pages}
                    for row in artifact["eligible_sources"]
                    for source in (workflow.source_ref(Reference(id=row["id"], revision=row["revision"])).submission.payload,)],
        "questions": [{"id": row["id"], "revision": row["revision"],
                       **workflow.questions[row["id"]][-1].submission.payload.model_dump(
                           mode="json", exclude={"kind", "reviewers"}
                       )}
                      for row in artifact["eligible_questions"]],
    }


def measure(number, total):
    return {"count": number, "denominator": total, "percent": round(100 * number / total, 2) if total else None}


def progress(workflow, artifact):
    sources = [versions[-1] for versions in workflow.sources.values()]
    real = [row for row in sources if row.submission.payload.origin == "real"]
    questions = [versions[-1] for versions in workflow.questions.values()]
    checks = [workflow.question_checks(row.submission.payload) for row in questions]
    states = [workflow.question_status(row) for row in questions]
    eligible = len(artifact["eligible_questions"])
    return {
        "status": "PASS" if eligible == TARGET and len(questions) == TARGET else "PARTIALLY COMPLETE",
        "dataset_version": workflow.root.dataset_version,
        "target": TARGET,
        "roster_size": len(workflow.roster),
        "manifest_sha256": artifact["manifest_sha256"],
        "root_sha256": workflow.root_hash,
        "head_sha256": artifact["head_sha256"],
        "sources": {
            "submitted": len(sources),
            "real": measure(len(real), len(sources)),
            "synthetic": measure(len(sources) - len(real), len(sources)),
            **{status: measure(sum(workflow.source_status(row) == status for row in real), len(real))
               for status in ("approved", "rejected", "needs_revision", "pending_review")},
        },
        "questions": {
            "registered": len(questions),
            "zero_reviews": measure(sum(not row.reviews for row in questions), len(questions)),
            "one_review": measure(sum(len(row.reviews) == 1 for row in questions), len(questions)),
            "two_distinct_approvals": measure(sum(row.two_approvals for row in questions), len(questions)),
            "disagreements": measure(sum(bool(row.conflicts) for row in questions), len(questions)),
            "awaiting_adjudication": measure(states.count("disputed"), len(questions)),
            "rejected": measure(states.count("rejected"), len(questions)),
            "needs_revision": measure(states.count("needs_revision"), len(questions)),
            "linked_to_unapproved_source": measure(sum(not row["approved_real_sources"] for row in checks), len(questions)),
        },
        "integrity": {
            **{key: measure(sum(row[key] for row in checks), len(questions))
               for key in ("approved_real_sources", "complete_evidence", "valid_pages")},
            "eligible": measure(eligible, TARGET),
        },
    }


def queue_markdown(workflow):
    lines = ["# Benchmark review queue", "", "## Real source intake", "", "| Source | Revision | Status |",
             "| --- | ---: | --- |"]
    for identifier, versions in sorted(workflow.sources.items()):
        row = versions[-1]
        if row.submission.payload.origin == "real":
            lines.append(f"| {identifier} | {len(versions)} | {workflow.source_status(row)} |")
    lines.extend(["", "## Questions", "", "| Question | Revision | Status | Reviews |",
                  "| --- | ---: | --- | ---: |"])
    for identifier, versions in sorted(workflow.questions.items()):
        row = versions[-1]
        lines.append(f"| {identifier} | {len(versions)} | {workflow.question_status(row)} | {len(row.reviews)} |")
    if not workflow.questions:
        lines.extend(["", "The intake contains zero questions. The target remains 150."])
    return "\n".join(lines) + "\n"


def markdown(report):
    lines = ["# ResearchOS human-review milestone", "", f"**{report['status']}**", "",
             f"Enrolled human identities: {report['roster_size']}. Target: {report['target']} eligible questions."]
    for key, title in (("sources", "Source intake and human decisions on real sources"),
                       ("questions", "Independent question review"),
                       ("integrity", "Eligibility and automated evidence checks")):
        lines += ["", f"## {title}", "", "| Check | Count | Percent |", "| --- | ---: | ---: |"]
        for name, value in report[key].items():
            label = name.replace("_", " ").capitalize()
            if isinstance(value, int):
                lines.append(f"| {label} | {value} | — |")
            else:
                percent = "—" if value["percent"] is None else f"{value['percent']:.2f}%"
                lines.append(f"| {label} | {value['count']} / {value['denominator']} | {percent} |")
    lines += ["", f"Manifest SHA-256: `{report['manifest_sha256']}`.", ""]
    return "\n".join(lines)
