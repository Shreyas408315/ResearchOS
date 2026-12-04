from dataclasses import dataclass, field

from app.evaluation.dataset import Answerability

from .records import (
    AcquiredSource, Adjudication, Event, Question, QuestionReview, Reference, Root, Source, SourceReview,
    canonical, sha,
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


@dataclass
class RevisionState:
    submission: Event
    reviews: dict[str, Event] = field(default_factory=dict)
    adjudication: Event | None = None

    @property
    def conflicts(self):
        if len(self.reviews) != 2 or not isinstance(self.submission.payload, Question):
            return ()
        a, b = (item.payload.model_dump(mode="json") for item in self.reviews.values())
        fields = [key for key in ("decision", "answerability", "ambiguity", "findings") if a[key] != b[key]]
        fields.extend(f"checklist.{key}" for key in a["checklist"] if a["checklist"][key] != b["checklist"][key])
        return tuple(sorted(fields))

    @property
    def two_approvals(self):
        return len(self.reviews) == 2 and all(item.payload.decision == "approved" for item in self.reviews.values())


class Workflow:
    def __init__(self, root: Root, root_hash: str, synthetic):
        self.root = root
        self.root_hash = root_hash
        self.roster = {principal.id: principal for principal in root.roster}
        self.sources: dict[str, list[RevisionState]] = {}
        self.questions: dict[str, list[RevisionState]] = {}
        self.synthetic_source_ids = {row["id"] for row in synthetic["documents"]}
        self.synthetic_pages = {self._normalized(page["text"]) for row in synthetic["documents"]
                                for page in row["pages"]}
        self.synthetic_question_ids = {row["id"] for row in synthetic["questions"]}
        self.synthetic_questions = {self._normalized(row["question"]) for row in synthetic["questions"]}

    @staticmethod
    def _normalized(text):
        return " ".join(text.casefold().split())

    def current(self, group, target: Reference):
        versions = group.get(target.id, ())
        require(versions and len(versions) == target.revision, "The referenced revision is missing or superseded")
        return versions[-1]

    def role(self, actor, role):
        require(actor in self.roster and role in self.roster[actor].roles, f"Actor requires enrolled {role} authority")

    def source_status(self, state):
        return next(iter(state.reviews.values())).payload.decision if state.reviews else "pending_review"

    def source_ref(self, reference):
        revisions = self.sources.get(reference.id, ())
        return revisions[reference.revision - 1] if len(revisions) >= reference.revision else None

    def source_eligible(self, reference):
        state = self.source_ref(reference)
        return bool(state and state is self.sources[reference.id][-1]
                    and state.submission.payload.origin == "real" and self.source_status(state) == "approved")

    def require_approved_sources(self, question):
        require(all(self.source_eligible(ref) for ref in question.sources),
                "Question registration requires approved real sources")

    def question_checks(self, question: Question):
        references = set(question.sources)
        citations = {citation.id: citation for citation in question.citations}
        page_validity, excerpt_validity = [], []
        for citation in citations.values():
            state = self.source_ref(citation.source)
            pages = state.submission.payload.pages if state and citation.source in references else ()
            page_ok = citation.page <= len(pages)
            page_validity.append(page_ok)
            excerpt_validity.append(page_ok and citation.excerpt in pages[citation.page - 1])

        if question.answerability == Answerability.UNANSWERABLE:
            fact_links = not question.facts and bool(question.absence_reason)
        else:
            fact_links = (not question.absence_reason and bool(question.facts)
                          and all(fact.citations and set(fact.citations) <= citations.keys()
                                  for fact in question.facts))
        return {
            "approved_real_sources": all(self.source_eligible(ref) for ref in question.sources),
            "valid_pages": bool(page_validity) and all(page_validity),
            "complete_evidence": bool(citations) and bool(fact_links) and all(excerpt_validity),
        }

    def question_status(self, state):
        if state.adjudication:
            decision = state.adjudication.payload.decision
        elif state.conflicts:
            return "disputed"
        elif not state.reviews:
            return "pending_review"
        elif len(state.reviews) == 1:
            return "reviewed"
        else:
            decision = next(iter(state.reviews.values())).payload.decision
        if decision == "approved" and not all(self.question_checks(state.submission.payload).values()):
            return "needs_revision"
        return decision

    def _submit(self, event, group):
        self.role(event.actor, "submitter")
        require(event.packet_sha256 is None, "Submissions cannot carry review packet fingerprints")
        versions = group.get(event.target.id, [])
        require(event.target.revision == len(versions) + 1, "Submission must create the next revision")
        if versions:
            prior = versions[-1]
            require(event.actor == prior.submission.actor, "Only the original submitter may revise this item")
            require(event.change_reason and event.subject == prior.submission.digest,
                    "A revision requires its previous digest and a reason")
            if isinstance(event.payload, Question):
                require(self.question_status(prior) != "disputed", "Adjudicate this dispute before revising")
        else:
            require(event.subject is None and event.change_reason is None, "Initial submission has no revision parent")

        if isinstance(event.payload, Source):
            if self.root.acquisition_required:
                require(isinstance(event.payload, AcquiredSource), "Cohort requires signed acquisition provenance")
            self.role(event.payload.reviewer, "source_reviewer")
            require(event.actor != event.payload.reviewer, "Source submitters cannot review their work")
            if event.payload.origin == "real":
                require(event.target.id not in self.synthetic_source_ids
                        and not any(self._normalized(page) in self.synthetic_pages for page in event.payload.pages),
                        "Original synthetic fixture cannot be relabelled as real")
            for revisions in self.sources.values():
                for previous in revisions:
                    prior = previous.submission.payload
                    require(prior.file_sha256 != event.payload.file_sha256 or prior.origin == event.payload.origin,
                            "An archived file cannot change its real or synthetic provenance")
                    if (previous.submission.target.id != event.target.id
                            and isinstance(prior, AcquiredSource) and isinstance(event.payload, AcquiredSource)):
                        common = prior.publication.duplicate_keys().items() & event.payload.publication.duplicate_keys().items()
                        require(not common and prior.file_sha256 != event.payload.file_sha256,
                                "Duplicate acquired source")
        else:
            for reviewer in event.payload.reviewers:
                self.role(reviewer, "question_reviewer")
                require(event.actor != reviewer, "Question submitters cannot review their work")
            if self.root.acquisition_required:
                self.require_approved_sources(event.payload)
            else:
                require(all(self.source_ref(ref) for ref in event.payload.sources), "Sources must be registered first")
            require(event.target.id not in self.synthetic_question_ids
                    and self._normalized(event.payload.text) not in self.synthetic_questions,
                    "Original synthetic questions belong to the regression dataset")
        group.setdefault(event.target.id, []).append(RevisionState(event))

    def review_target(self, kind, target, actor):
        if kind == "source_review":
            self.role(actor, "source_reviewer")
            state = self.current(self.sources, target)
            require(actor == state.submission.payload.reviewer, "Source review is limited to the assigned reviewer")
        else:
            state = self.current(self.questions, target)
            if kind == "adjudication":
                self.role(actor, "adjudicator")
                require(actor not in (state.submission.actor, *state.submission.payload.reviewers),
                        "Adjudication requires a separate person")
                require(state.conflicts and state.adjudication is None, "No unresolved dispute is available")
                return state
            self.role(actor, "question_reviewer")
            require(actor in state.submission.payload.reviewers, "Question review is limited to assigned reviewers")
        require(actor not in state.reviews, "A decision already exists for this reviewer and revision")
        return state

    def apply(self, event):
        require(event.root == self.root_hash, "Event belongs to a different review dataset")
        payload = event.payload
        if isinstance(payload, Source):
            self._submit(event, self.sources)
        elif isinstance(payload, Question):
            self._submit(event, self.questions)
        else:
            state = self.review_target(payload.kind, event.target, event.actor)
            require(event.change_reason is None and event.subject == state.submission.digest,
                    "Decision must bind the exact submitted revision")
            packet = self.packet(payload.kind, event.target, event.actor)
            require(event.packet_sha256 == sha(canonical(packet)), "Decision must bind the exact evidence packet")
            require(event.signed_at >= state.submission.signed_at, "Decision predates the submission")
            if isinstance(payload, Adjudication):
                self._adjudicate(event, state)
                return
            if payload.decision == "approved":
                require(all(payload.checklist.model_dump().values()), "Approval requires every checklist item")
                if isinstance(payload, SourceReview):
                    require(state.submission.payload.extraction_status == "extracted",
                            "Approval requires readable extracted evidence")
                elif isinstance(payload, QuestionReview):
                    self._approve_question(payload, state.submission.payload)
            state.reviews[event.actor] = event

    def _approve_question(self, review, question):
        for check, passed in self.question_checks(question).items():
            require(passed, f"Question failed the {check} check")
        require(review.answerability == question.answerability, "Approval requires agreeing with the answerability label")

    def _adjudicate(self, event, state):
        payload = event.payload
        reviews = tuple(sorted(item.digest for item in state.reviews.values()))
        require(payload.reviews == reviews and payload.conflicts == state.conflicts,
                "Adjudication must bind both original reviews and their conflicting fields")
        require(all(event.signed_at >= item.signed_at for item in state.reviews.values()),
                "Adjudication predates an independent review")
        if payload.decision == "approved":
            require(state.two_approvals, "Adjudication cannot supply a missing independent approval")
            require(all(self.question_checks(state.submission.payload).values()), "Evidence no longer passes approval checks")
        state.adjudication = event

    def packet(self, kind, target, actor):
        state = self.review_target(kind, target, actor)
        submission = state.submission
        if isinstance(submission.payload, Source):
            references = (target,)
        else:
            references = submission.payload.sources
        sources = []
        for ref in references:
            source = self.source_ref(ref)
            sources.append({
                "reference": ref.model_dump(mode="json"),
                "status": self.source_status(source),
                "current": source is self.sources[ref.id][-1],
                "source": source.submission.payload.model_dump(mode="json"),
            })
        packet = {
            "kind": kind,
            "root": self.root_hash,
            "actor": actor,
            "target": target.model_dump(mode="json"),
            "subject": submission.digest,
            "submission": submission.model_dump(mode="json"),
            "sources": sources,
        }
        if kind == "adjudication":
            packet["conflicts"] = state.conflicts
            packet["reviews"] = [review.model_dump(mode="json")
                                 for review in sorted(state.reviews.values(), key=lambda item: item.digest)]
        return packet
