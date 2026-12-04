import hashlib
import json
from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, StrictBool, StringConstraints, model_validator

from app.evaluation.dataset import Answerability, Category, Identifier, PageNumber, Record
from app.evaluation.expanded_benchmark import CATEGORIES

from .provenance import Publication, SHAREABLE

Hash = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Note = Annotated[str, StringConstraints(min_length=1, max_length=4000)]
Revision = Annotated[int, Field(strict=True, ge=1)]
Role = Literal["submitter", "source_reviewer", "question_reviewer", "adjudicator"]
Decision = Literal["approved", "rejected", "needs_revision"]
CATEGORY_NAMES = frozenset((*CATEGORIES, *(value.value for value in Category), "unanswerable"))
TARGET = 150


def now():
    return datetime.now(timezone.utc)


def canonical(value) -> bytes:
    if isinstance(value, Record):
        value = value.model_dump(mode="json")
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


class Principal(Record):
    id: Identifier
    name: Note
    key: Annotated[str, StringConstraints(pattern=r"^ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI[A-Za-z0-9+/]{43}$")]
    roles: Annotated[tuple[Role, ...], Field(min_length=1)]
    verified_by: Note
    verified_at: AwareDatetime


class Root(Record):
    schema_version: Literal[1] = 1
    dataset_version: Identifier
    target: Literal[150] = TARGET
    baseline: dict[str, Hash]
    roster: tuple[Principal, ...]
    acquisition_required: StrictBool = False

    @model_validator(mode="after")
    def distinct_principals(self):
        if len({p.id for p in self.roster}) != len(self.roster) or len({p.key for p in self.roster}) != len(self.roster):
            raise ValueError("Each enrolled identity and key must be unique")
        return self


class Reference(Record):
    id: Identifier
    revision: Revision


class Source(Record):
    kind: Literal["source"] = "source"
    title: Note
    description: Note
    provenance: Note
    owner: Note | None = None
    reuse_basis: Note
    origin: Literal["real", "synthetic"]
    file_sha256: Hash
    file_type: Literal["pdf", "txt"]
    size: Annotated[int, Field(strict=True, gt=0, le=25 * 1024 * 1024)]
    physical_pages: PageNumber | None
    extraction_status: Literal["extracted", "failed"]
    pages: Annotated[tuple[str, ...], Field(max_length=200)]
    reviewer: Identifier

    @model_validator(mode="after")
    def extraction_shape(self):
        if self.extraction_status == "extracted":
            expected = self.physical_pages if self.file_type == "pdf" else 1
            if len(self.pages) != expected or not any(self.pages):
                raise ValueError("Extracted pages must match the original file")
        elif self.pages or self.physical_pages is not None:
            raise ValueError("Failed extraction cannot claim verified pages")
        if self.file_type == "txt" and self.physical_pages is not None:
            raise ValueError("Plain text has a logical page, not physical pages")
        return self


class AcquiredSource(Source):
    kind: Literal["acquired_source"] = "acquired_source"
    publication: Publication

    @model_validator(mode="after")
    def eligible_for_review(self):
        if self.origin != "real" or self.title != self.publication.title:
            raise ValueError("Acquisition submissions must match a real publication")
        if self.publication.permission_class not in SHAREABLE or self.extraction_status != "extracted":
            raise ValueError("Shared review requires documented reuse clearance and extractable full text")
        return self


class Citation(Record):
    id: Identifier
    source: Reference
    page: PageNumber
    excerpt: Note


class Fact(Record):
    id: Identifier
    text: Note
    citations: tuple[Identifier, ...]


class Question(Record):
    kind: Literal["question"] = "question"
    text: Note
    expected_answer: Note
    facts: tuple[Fact, ...]
    sources: Annotated[tuple[Reference, ...], Field(min_length=1)]
    citations: tuple[Citation, ...]
    category: str
    answerability: Answerability
    difficulty: Literal["basic", "intermediate", "advanced"]
    absence_reason: Note | None = None
    reviewers: tuple[Identifier, Identifier]

    @model_validator(mode="after")
    def validate_labels(self):
        if self.category not in CATEGORY_NAMES:
            raise ValueError("Unknown question category")
        for values in ([ref.id for ref in self.sources], [fact.id for fact in self.facts],
                       [citation.id for citation in self.citations], self.reviewers):
            if len(set(values)) != len(values):
                raise ValueError("Question references, fact IDs, citation IDs and reviewers must be distinct")
        return self


class SourceChecklist(Record):
    authenticity: StrictBool
    readability: StrictBool
    pages: StrictBool
    suitability: StrictBool
    meaningful_evidence: StrictBool
    sensitivity_and_reuse: StrictBool


class QuestionChecklist(Record):
    clear_intent: StrictBool
    approved_sources: StrictBool
    factual_support: StrictBool
    complete_facts: StrictBool
    accurate_excerpts: StrictBool
    correct_pages: StrictBool
    correct_answerability: StrictBool
    preserved_qualifiers: StrictBool
    sufficient_citations: StrictBool


class DecisionRecord(Record):
    decision: Decision
    comments: Note
    reason: Note | None = None

    @model_validator(mode="after")
    def explain_decision(self):
        if self.decision != "approved" and not self.reason:
            raise ValueError("A rejection or revision request requires a reason")
        return self


class SourceReview(DecisionRecord):
    kind: Literal["source_review"] = "source_review"
    checklist: SourceChecklist


class QuestionReview(DecisionRecord):
    kind: Literal["question_review"] = "question_review"
    checklist: QuestionChecklist
    answerability: Answerability
    ambiguity: Literal["none", "ambiguous", "conflicting"]
    findings: dict[Literal["expected_facts", "pages", "qualifiers", "unsupported_claims",
                           "evidence", "classification", "other"], Note] = Field(default_factory=dict)


class Adjudication(DecisionRecord):
    kind: Literal["adjudication"] = "adjudication"
    conflicts: tuple[str, ...]
    reviews: tuple[Hash, Hash]


Payload = Annotated[Source | AcquiredSource | Question | SourceReview | QuestionReview | Adjudication,
                    Field(discriminator="kind")]


class Event(Record):
    root: Hash
    actor: Identifier
    target: Reference
    signed_at: AwareDatetime
    subject: Hash | None = None
    packet_sha256: Hash | None = None
    change_reason: Note | None = None
    payload: Payload

    @property
    def digest(self):
        return sha(canonical(self))


class SignedEvent(Record):
    event: Event
    signature: Annotated[str, StringConstraints(min_length=80, max_length=4096)]
