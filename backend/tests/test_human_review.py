import json
import sqlite3
import subprocess
from contextlib import closing
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.evaluation.human_review.__main__ import decision_draft, run
from app.evaluation.human_review.journal import DATASETS, Journal, baseline_hashes, original_path, prepare_source, sign
from app.evaluation.human_review.records import (
    Adjudication, Answerability, Citation, Event, Fact, Principal, Question, QuestionChecklist, QuestionReview,
    Reference, Root, SignedEvent, SourceChecklist, SourceReview, canonical, now, sha,
)
from app.evaluation.human_review.reporting import evaluator_dataset, manifest, progress, verify_manifest


EXCERPT = "The public exhibit closes at 18:00 on weekdays."
SOURCE_META = {
    "title": "Synthetic test fixture", "description": "Temporary workflow test evidence",
    "provenance": "Test-only origin declaration", "reuse_basis": "Disposable test data", "owner": "Fixture",
    "origin": "real", "reviewer": "source-reader",
}


@pytest.fixture(scope="module")
def roster_and_keys(tmp_path_factory):
    directory = tmp_path_factory.mktemp("review-keys")
    keys = {}
    roster = []
    for actor, roles in {
        "author": ("submitter", "source_reviewer", "question_reviewer"),
        "source-reader": ("source_reviewer",),
        "reader-a": ("question_reviewer", "adjudicator"),
        "reader-b": ("question_reviewer",),
        "adjudicator": ("adjudicator",),
        "unassigned": ("question_reviewer",),
    }.items():
        path = directory / actor
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(path)],
                       capture_output=True, check=True)
        key = " ".join(path.with_suffix(".pub").read_text(encoding="ascii").split()[:2])
        roster.append(Principal(id=actor, name=actor, key=key, roles=roles, verified_by="test fixture",
                                verified_at=now()))
        keys[actor] = path
    return tuple(roster), keys


def checklist(model, approved=True):
    return model.model_validate(dict.fromkeys(model.model_fields, approved))


class Scenario:
    def __init__(self, directory, roster_and_keys):
        roster, self.keys = roster_and_keys
        self.journal = Journal(directory)
        self.root = Root(dataset_version="disposable-test", baseline=baseline_hashes(), roster=roster)
        self.root_hash = self.journal.initialize(self.root)
        self.source = Reference(id="source", revision=1)
        self.question = Reference(id="question", revision=1)
        self.raw = directory / "source.txt"
        self.raw.write_text(EXCERPT, encoding="utf-8")

    def submit(self, target, payload, *, previous=None, reason=None):
        event = Event(root=self.root_hash, target=target, signed_at=now(), actor="author", payload=payload,
                      subject=previous.digest if previous else None, change_reason=reason)
        self.journal.append([sign(event, self.keys[event.actor])])
        return event

    def decision(self, target, actor, payload, *, packet=None):
        if packet is None:
            workflow, _, _ = self.journal.read()
            packet = workflow.packet(payload.kind, target, actor)
        return Event(root=self.root_hash, target=target, signed_at=now(), actor=actor, payload=payload,
                     subject=packet["subject"], packet_sha256=sha(canonical(packet)))

    def append(self, event, *, signer=None):
        return self.journal.append([sign(event, self.keys[signer or event.actor])])

    def register_source(self, status="approved", **metadata):
        payload = prepare_source(self.journal.directory, self.raw, {**SOURCE_META, **metadata})
        self.submit(self.source, payload)
        if status != "pending_review":
            self.append(self.decision(
                self.source, "source-reader",
                SourceReview(decision=status, checklist=checklist(SourceChecklist), comments="Inspected original",
                             reason="Not suitable" if status != "approved" else None),
            ))
        return payload

    def question_payload(self, **changes):
        citation = Citation(id="citation", source=self.source, page=1, excerpt=EXCERPT)
        return Question.model_validate({
            "text": "When does the exhibit close on weekdays?", "expected_answer": "18:00 on weekdays",
            "facts": [Fact(id="closes", text="18:00 on weekdays", citations=["citation"])],
            "sources": [self.source], "citations": [citation], "category": "numeric_or_qualified",
            "answerability": "answerable", "difficulty": "basic", "reviewers": ("reader-a", "reader-b"),
            **changes,
        })

    def register_question(self, source_status="approved", **changes):
        self.register_source(source_status)
        return self.submit(self.question, self.question_payload(**changes))

    def vote(self, actor, target=None, **changes):
        review = QuestionReview.model_validate({
            "decision": "approved", "checklist": checklist(QuestionChecklist), "answerability": "answerable",
            "ambiguity": "none", "comments": "Checked all citations and qualifiers", **changes,
        })
        return self.decision(target or self.question, actor, review)

    def artifact(self):
        return manifest(*self.journal.read())

    def adjudication(self, actor="adjudicator", decision="approved"):
        workflow, _, _ = self.journal.read()
        packet = workflow.packet("adjudication", self.question, actor)
        payload = Adjudication.model_validate({
            **decision_draft(packet), "decision": decision, "comments": "Examined both decisions and evidence",
            "reason": "One reviewer found a material issue" if decision != "approved" else None,
        })
        return self.decision(self.question, actor, payload, packet=packet)


@pytest.fixture
def scenario(tmp_path, roster_and_keys):
    return Scenario(tmp_path, roster_and_keys)


@pytest.mark.parametrize("votes", [0, 1, 2])
def test_eligibility_requires_two_distinct_human_approvals(scenario, votes):
    scenario.register_question()
    for actor in ("reader-a", "reader-b")[:votes]:
        scenario.append(scenario.vote(actor))
    workflow, _, _ = scenario.journal.read()
    question = workflow.questions["question"][-1]
    assert workflow.question_status(question) == ["pending_review", "reviewed", "approved"][votes]
    artifact = scenario.artifact()
    assert bool(artifact["eligible_questions"]) is (votes == 2)
    assert progress(workflow, artifact)["status"] == "PARTIALLY COMPLETE"


def test_duplicate_vote_and_shared_key_do_not_count(scenario):
    scenario.register_question()
    vote = scenario.vote("reader-a")
    scenario.append(vote)
    with pytest.raises(ValueError, match="already exists"):
        scenario.append(vote)
    with pytest.raises(ValueError, match="key must be unique"):
        original = scenario.root.roster[0]
        Root(dataset_version="bad", baseline=scenario.root.baseline,
             roster=(original, original.model_copy(update={"id": "another"})))
    assert scenario.artifact()["eligible_questions"] == []


@pytest.mark.parametrize("status", ["pending_review", "rejected", "needs_revision"])
def test_source_status_blocks_question_approval(scenario, status):
    scenario.register_question(status)
    with pytest.raises(ValueError, match="approved_real_sources"):
        scenario.append(scenario.vote("reader-a"))
    assert scenario.artifact()["eligible_questions"] == []


@pytest.mark.parametrize("bad", ["missing", "wrong_page", "wrong_excerpt", "missing_fact_links"])
def test_evidence_checks_block_human_approval(scenario, bad):
    scenario.register_source()
    question = scenario.question_payload()
    edits = {
        "missing": {"citations": ()},
        "wrong_page": {"citations": [question.citations[0].model_copy(update={"page": 2})]},
        "wrong_excerpt": {"citations": [question.citations[0].model_copy(update={"excerpt": "fabricated"})]},
        "missing_fact_links": {"facts": [question.facts[0].model_copy(update={"citations": ()})]},
    }
    scenario.submit(scenario.question, scenario.question_payload(**edits[bad]))
    with pytest.raises(ValueError, match="valid_pages|complete_evidence"):
        scenario.append(scenario.vote("reader-a"))


def test_material_disagreement_requires_adjudication_and_keeps_both_votes(scenario):
    scenario.register_question()
    first = scenario.vote("reader-a")
    second = scenario.vote("reader-b", ambiguity="ambiguous", findings={"qualifiers": "Clarify weekday scope"})
    scenario.append(first)
    scenario.append(second)
    workflow, _, _ = scenario.journal.read()
    state = workflow.questions["question"][-1]
    assert workflow.question_status(state) == "disputed"
    assert state.conflicts == ("ambiguity", "findings")
    assert scenario.artifact()["eligible_questions"] == []
    with pytest.raises(ValueError, match="separate person"):
        scenario.adjudication(actor="reader-a")
    scenario.append(scenario.adjudication())
    workflow, _, _ = scenario.journal.read()
    assert workflow.questions["question"][-1].reviews == {"reader-a": first, "reader-b": second}
    assert scenario.artifact()["eligible_questions"][0]["adjudication"]["actor"] == "adjudicator"


def test_adjudicator_cannot_replace_missing_approval(scenario):
    scenario.register_question()
    scenario.append(scenario.vote("reader-a"))
    scenario.append(scenario.vote("reader-b", decision="rejected", reason="Fact has wrong scope"))
    with pytest.raises(ValueError, match="missing independent approval"):
        scenario.append(scenario.adjudication())
    scenario.append(scenario.adjudication(decision="needs_revision"))
    workflow, _, _ = scenario.journal.read()
    assert workflow.question_status(workflow.questions["question"][-1]) == "needs_revision"


def test_revisions_preserve_the_baseline_and_require_fresh_votes(scenario):
    original = scenario.register_question()
    for actor in ("reader-a", "reader-b"):
        scenario.append(scenario.vote(actor))
    saved = scenario.artifact()
    next_version = Reference(id="question", revision=2)
    scenario.submit(next_version, scenario.question_payload(text="At what time does the exhibit close on weekdays?"),
                    previous=original, reason="Clarify phrasing")
    assert scenario.artifact()["eligible_questions"] == []
    workflow, _, _ = scenario.journal.read()
    first, second = workflow.questions["question"]
    assert first.submission == original and first.two_approvals
    assert second.reviews == {}
    assert evaluator_dataset(scenario.journal, saved, expected_root=saved["root_sha256"],
                             expected_head=saved["head_sha256"])["questions"][0]["text"] == original.payload.text


def test_revised_source_invalidates_questions_pinned_to_old_version(scenario):
    scenario.register_question()
    for actor in ("reader-a", "reader-b"):
        scenario.append(scenario.vote(actor))
    workflow, _, _ = scenario.journal.read()
    current = workflow.sources["source"][0].submission
    scenario.submit(Reference(id="source", revision=2), current.payload, previous=current, reason="New provenance")
    assert scenario.artifact()["eligible_questions"] == []


def test_automatic_output_wrong_keys_and_undeclared_actor_cannot_approve(scenario):
    scenario.register_question()
    event = scenario.vote("reader-a")
    automated = event.model_dump(mode="json")
    automated["payload"]["actor_type"] = "human"
    with pytest.raises(ValidationError):
        SignedEvent.model_validate({"event": automated, "signature": "x" * 80})
    with pytest.raises(ValueError, match="Signature does not match"):
        scenario.append(event, signer="author")
    with pytest.raises(ValueError, match="absent from the enrolled human roster"):
        scenario.append(event.model_copy(update={"actor": "automated"}), signer="author")
    assert scenario.artifact()["eligible_questions"] == []


def test_synthetic_sources_and_original_synthetic_questions_are_excluded(scenario):
    source = scenario.register_source(origin="synthetic")
    scenario.submit(scenario.question, scenario.question_payload())
    with pytest.raises(ValueError, match="approved_real_sources"):
        scenario.append(scenario.vote("reader-a"))
    with pytest.raises(ValueError, match="cannot change its real or synthetic provenance"):
        scenario.submit(Reference(id="source-copy", revision=1), source.model_copy(update={"origin": "real"}))
    original = json.loads((DATASETS / "retrieval-v1.json").read_bytes())["questions"][0]
    with pytest.raises(ValueError, match="Original synthetic questions"):
        scenario.submit(Reference(id=original["id"], revision=1), scenario.question_payload())
    report = progress(scenario.journal.read()[0], scenario.artifact())
    assert report["sources"]["approved"]["count"] == 0
    assert report["sources"]["synthetic"]["count"] == 1


def test_no_source_or_question_self_review(scenario):
    source = prepare_source(scenario.journal.directory, scenario.raw, {**SOURCE_META, "reviewer": "author"})
    with pytest.raises(ValueError, match="Source submitters"):
        scenario.submit(scenario.source, source)
    scenario.register_source()
    with pytest.raises(ValueError, match="Question submitters"):
        scenario.submit(scenario.question, scenario.question_payload(reviewers=("author", "reader-b")))
    with pytest.raises(ValueError, match="distinct"):
        scenario.question_payload(reviewers=("reader-a", "reader-a"))


def test_review_history_is_append_only_and_pins_detect_truncation(scenario):
    scenario.register_question()
    scenario.append(scenario.vote("reader-a"))
    artifact = scenario.artifact()
    with closing(sqlite3.connect(scenario.journal.path)) as conn, conn:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute("UPDATE events SET data = x'00' WHERE sequence = 4")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute("DELETE FROM events WHERE sequence = 4")
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            conn.execute("DELETE FROM root")
        conn.execute("DROP TRIGGER events_lock_delete")
        conn.execute("DELETE FROM events WHERE sequence = 4")
    with pytest.raises(ValueError, match="Pinned journal head is missing"):
        verify_manifest(scenario.journal, artifact, expected_root=scenario.root_hash,
                        expected_head=artifact["head_sha256"])


def test_manifest_deterministic_reproducible_and_filters_pending(scenario):
    scenario.register_question()
    scenario.submit(Reference(id="pending", revision=1), scenario.question_payload())
    for reviewer in ("reader-a", "reader-b"):
        scenario.append(scenario.vote(reviewer))
    artifact = scenario.artifact()
    pins = {"expected_root": scenario.root_hash, "expected_head": artifact["head_sha256"]}
    assert canonical(artifact) == canonical(scenario.artifact())
    dataset = evaluator_dataset(scenario.journal, artifact, **pins)
    assert [row["id"] for row in dataset["questions"]] == ["question"]
    assert dataset["sources"][0]["pages"] == (EXCERPT,)
    with pytest.raises(ValueError, match="Manifest does not match"):
        verify_manifest(scenario.journal, {**artifact, "eligible_questions": []}, **pins)
    with pytest.raises(ValueError, match="roster pin"):
        verify_manifest(scenario.journal, artifact, expected_root="0" * 64, expected_head=pins["expected_head"])


def test_blind_packet_is_unchanged_by_the_other_review(scenario):
    scenario.register_question()
    workflow, _, _ = scenario.journal.read()
    target = scenario.question
    before = workflow.packet("question_review", target, "reader-b")
    scenario.append(scenario.vote("reader-a", comments="Private first reviewer findings"))
    workflow, _, _ = scenario.journal.read()
    after = workflow.packet("question_review", target, "reader-b")
    assert before == after
    assert "Private first reviewer findings" not in canonical(after).decode()
    assert "reviews" not in after and "adjudication" not in after
    assert after["sources"][0]["source"]["pages"] == [EXCERPT]
    assert decision_draft(after)["decision"] is None
    with pytest.raises(ValueError, match="assigned reviewers"):
        workflow.packet("question_review", target, "unassigned")
    with pytest.raises(ValueError, match="No unresolved dispute"):
        workflow.packet("adjudication", target, "adjudicator")
    with pytest.raises(ValueError, match="exact evidence packet"):
        vote = scenario.vote("reader-b")
        scenario.append(vote.model_copy(update={"packet_sha256": "f" * 64}))


def test_source_extraction_and_original_file_are_verified(scenario):
    source = prepare_source(scenario.journal.directory, scenario.raw, SOURCE_META)
    with pytest.raises(ValueError, match="Signed extraction"):
        scenario.submit(scenario.source, source.model_copy(update={"pages": ("made up",)}))
    scenario.submit(scenario.source, source)
    original_path(scenario.journal.directory, source).write_text("Damaged original", encoding="utf-8")
    with pytest.raises(ValueError, match="Original evidence file"):
        scenario.journal.read()


def test_unanswerable_review_uses_context_and_requires_explained_absence(scenario):
    scenario.register_question(category="unanswerable", answerability=Answerability.UNANSWERABLE, facts=[],
                               text="What brand is the exhibit's clock?",
                               expected_answer="The source does not say.", absence_reason="Only hours are stated")
    for actor in ("reader-a", "reader-b"):
        scenario.append(scenario.vote(actor, answerability="unanswerable"))
    assert scenario.artifact()["eligible_questions"]


def test_packet_command_exports_a_private_packet_and_blank_decision(scenario, tmp_path):
    scenario.register_question()
    path = tmp_path / "reader-a.json"
    run(SimpleNamespace(command="packet", workspace=scenario.journal.directory, out=path,
                        kind="question_review", id="question", actor="reader-a", revision=1))
    assert json.loads(path.read_bytes())["actor"] == "reader-a"
    assert json.loads(path.with_suffix(".decision.json").read_bytes())["decision"] is None


def test_pdf_citations_keep_physical_page_numbers(scenario):
    from test_research import pdf_bytes

    path = scenario.journal.directory / "source.pdf"
    path.write_bytes(pdf_bytes("First page", "", EXCERPT))
    source = prepare_source(scenario.journal.directory, path, SOURCE_META)
    assert source.physical_pages == 3 and source.pages == ("First page", "", EXCERPT)
    scenario.submit(scenario.source, source)
    scenario.append(scenario.decision(
        scenario.source, "source-reader",
        SourceReview(decision="approved", checklist=checklist(SourceChecklist), comments="Physical pages verified"),
    ))
    question = scenario.question_payload()
    scenario.submit(scenario.question, scenario.question_payload(
        citations=[question.citations[0].model_copy(update={"page": 3})],
    ))
    for actor in ("reader-a", "reader-b"):
        scenario.append(scenario.vote(actor))
    assert scenario.artifact()["eligible_questions"]


def test_beginning_review_requires_valid_original_bytes(scenario, monkeypatch, tmp_path):
    scenario.register_question()
    packet_path = tmp_path / "private-packet.json"
    run(SimpleNamespace(command="packet", workspace=scenario.journal.directory, out=packet_path,
                        kind="question_review", id="question", actor="reader-a", revision=1))
    response = tmp_path / "answer.json"
    response.write_bytes(canonical(scenario.vote("reader-a").payload))
    signed_path = tmp_path / "signed.json"
    args = SimpleNamespace(command="sign-review", packet=packet_path, decision=response,
                           originals=tmp_path / "missing-originals", key=scenario.keys["reader-a"], out=signed_path)
    with pytest.raises(ValueError, match="Original evidence file"):
        run(args)
    assert not signed_path.exists()
    args.originals = scenario.journal.directory
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "approve question r1")
    run(args)
    signed = SignedEvent.model_validate_json(signed_path.read_bytes())
    scenario.journal.append([signed])
    assert scenario.artifact()["eligible_questions"] == []
