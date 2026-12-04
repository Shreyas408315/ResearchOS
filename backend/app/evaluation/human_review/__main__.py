import argparse
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

from .journal import Journal, baseline_hashes, original_path, prepare_source, sign, verify_original
from .records import (
    AcquiredSource, Adjudication, Event, Principal, Question, QuestionReview, Reference, Root, SignedEvent, Source,
    SourceReview, canonical, now, sha,
)
from .reporting import evaluator_dataset, manifest, markdown, progress, queue_markdown, verify_manifest
from .workflow import require

DECISIONS = {"source_review": SourceReview, "question_review": QuestionReview, "adjudication": Adjudication}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def output(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(value if isinstance(value, str) else json.dumps(value, indent=2, ensure_ascii=True) + "\n")


def decision_draft(packet):
    kind = packet["kind"]
    draft = {"kind": kind, "decision": None, "comments": "", "reason": None}
    if kind == "adjudication":
        return dict(draft, conflicts=packet["conflicts"],
                    reviews=sorted(Event.model_validate(review).digest for review in packet["reviews"]))
    fields = DECISIONS[kind].model_fields["checklist"].annotation.model_fields
    draft["checklist"] = dict.fromkeys(fields, False)
    if kind == "question_review":
        draft.update(answerability=None, ambiguity=None, findings={})
    return draft


def sign_review(args):
    packet = read_json(args.packet)
    payload = DECISIONS[packet["kind"]].model_validate_json(args.decision.read_bytes().lstrip(b"\xef\xbb\xbf"))
    require(payload.kind == packet["kind"], "Decision type differs from the assigned packet")
    subject = Event.model_validate(packet["submission"])
    require(subject.digest == packet["subject"], "Submission differs from the packet fingerprint")
    if payload.decision == "approved":
        for item in packet["sources"]:
            source_data = item["source"]
            source_type = AcquiredSource if source_data["kind"] == "acquired_source" else Source
            source = source_type.model_validate(source_data)
            verify_original(original_path(args.originals, source), source)
        confirmation = f"approve {subject.target.id} r{subject.target.revision}"
    else:
        confirmation = f"{payload.decision} {subject.target.id} r{subject.target.revision}"
    print(f"Recording {packet['kind']} as {packet['actor']}. Inspect the assigned packet and originals first.")
    require(sys.stdin.isatty() and input(f"Type '{confirmation}' to sign: ") == confirmation,
            "A reviewer must confirm their decision interactively")
    event = Event(root=packet["root"], actor=packet["actor"], target=subject.target, signed_at=now(),
                  subject=subject.digest, packet_sha256=sha(canonical(packet)), payload=payload)
    output(args.out, sign(event, args.key).model_dump(mode="json"))


def sign_submission(args):
    draft = read_json(args.draft)
    require(draft["payload"]["kind"] in ("source", "acquired_source", "question"), "Use sign-review for a human decision")
    event = Event.model_validate({**draft, "signed_at": now()})
    output(args.out, sign(event, args.key).model_dump(mode="json"))


def run(args):
    if args.command == "sign-review":
        return sign_review(args)
    if args.command == "sign-submission":
        return sign_submission(args)
    journal = Journal(args.workspace)
    if args.command == "init":
        roster = () if args.roster is None else tuple(Principal.model_validate(row) for row in read_json(args.roster))
        root = Root(dataset_version=args.version, baseline=baseline_hashes(), roster=roster,
                    acquisition_required=args.acquisition_required)
        print(journal.initialize(root))
        return
    if args.command == "append":
        print(journal.append([SignedEvent.model_validate(read_json(path)) for path in args.events]))
        return
    if args.command in ("verify", "export"):
        artifact = read_json(args.manifest)
        pins = {"expected_root": args.root, "expected_head": args.head}
        if args.command == "verify":
            verify_manifest(journal, artifact, **pins)
            print("Verified manifest against the supplied root and head.")
        else:
            output(args.out, evaluator_dataset(journal, artifact, **pins))
        return
    workflow, head, receipts = journal.read()
    if args.command == "report":
        out = args.out
        out.mkdir(parents=True, exist_ok=True)
        artifact = manifest(workflow, head, receipts)
        report = progress(workflow, artifact)
        output(out / "approval-manifest.json", artifact)
        output(out / "report.json", report)
        output(out / "report.md", markdown(report))
        output(out / "benchmark-review-queue.md", queue_markdown(workflow))
        return
    target = Reference(id=args.id, revision=args.revision)
    if args.command == "packet":
        packet = workflow.packet(args.kind, target, args.actor)
        output(args.out, packet)
        output(args.out.with_suffix(".decision.json"), decision_draft(packet))
        return
    workflow.role(args.actor, "submitter")
    metadata = read_json(args.metadata)
    if args.command == "source-draft":
        require(not workflow.root.acquisition_required, "Use the source acquisition CLI to draft this submission")
        payload = prepare_source(args.workspace, args.file, metadata)
        group = workflow.sources
    else:
        payload = Question.model_validate(metadata)
        if workflow.root.acquisition_required:
            workflow.require_approved_sources(payload)
        group = workflow.questions
    previous = group.get(target.id, ())
    require(len(previous) + 1 == target.revision, "Draft must use the next revision number")
    output(args.out, {
        "root": workflow.root_hash, "actor": args.actor, "target": target.model_dump(mode="json"),
        "subject": previous[-1].submission.digest if previous else None, "change_reason": args.reason,
        "payload": payload.model_dump(mode="json"),
    })


def main():
    parser = argparse.ArgumentParser(description="Local source approval and independent benchmark review")
    parser.add_argument("--workspace", default=Path("../.local/retrieval-evaluation/human-review"), type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init")
    init.add_argument("--version", required=True)
    init.add_argument("--roster", type=Path)
    init.add_argument("--acquisition-required", action="store_true")
    for kind in ("source-draft", "question-draft", "packet"):
        command = commands.add_parser(kind)
        command.add_argument("--id", required=True)
        command.add_argument("--revision", type=int, default=1)
        command.add_argument("--actor", required=True)
        command.add_argument("--out", type=Path, required=True)
        if kind == "packet":
            command.add_argument("--kind", choices=DECISIONS, required=True)
        else:
            command.add_argument("--metadata", type=Path, required=True)
            command.add_argument("--reason")
            if kind == "source-draft":
                command.add_argument("--file", type=Path, required=True)
    for kind in ("sign-submission", "sign-review"):
        command = commands.add_parser(kind)
        command.add_argument("--key", type=Path, required=True)
        command.add_argument("--out", type=Path, required=True)
        if kind == "sign-submission":
            command.add_argument("--draft", type=Path, required=True)
        else:
            command.add_argument("--packet", type=Path, required=True)
            command.add_argument("--decision", type=Path, required=True)
            command.add_argument("--originals", type=Path, required=True)
    commands.add_parser("append").add_argument("events", type=Path, nargs="+")
    commands.add_parser("report").add_argument("--out", type=Path, required=True)
    for kind in ("verify", "export"):
        command = commands.add_parser(kind)
        command.add_argument("--manifest", type=Path, required=True)
        command.add_argument("--root", required=True)
        command.add_argument("--head", required=True)
        if kind == "export":
            command.add_argument("--out", type=Path, required=True)
    try:
        run(parser.parse_args())
    except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError, KeyError, EOFError) as exc:
        parser.exit(1, f"Review workflow: {exc}\n")


if __name__ == "__main__":
    main()
