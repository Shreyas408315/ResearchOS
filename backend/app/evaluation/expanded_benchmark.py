from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from app.evaluation.dataset import Answerability, Identifier, Label, PageNumber, Record, require_unique

BACKEND = Path(__file__).resolve().parents[2]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]

DEFAULT_EXPANDED = BACKEND / "evaluation" / "datasets" / "retrieval-expanded-v1.json"
CATEGORIES = (
    "direct", "technical_terminology", "exact_identifier", "paraphrase", "multi_document", "multi_page",
    "comparison", "numeric_or_qualified", "confusable", "no_evidence", "ambiguous", "conflicting",
)
Category = Literal[
    "direct", "technical_terminology", "exact_identifier", "paraphrase", "multi_document", "multi_page",
    "comparison", "numeric_or_qualified", "confusable", "no_evidence", "ambiguous", "conflicting",
]


class PassageRegistration(Record):
    id: Identifier
    page: PageNumber
    text_sha256: Digest


class ApprovedDocument(Record):
    id: Identifier
    title: Label
    source_url_or_reference: Label
    distribution_rights_basis: Literal["public_domain", "explicit_license", "documented_permission"]
    rights_evidence_reference: Label
    rights_reviewed_by: Label
    rights_reviewed_on: date
    original_bytes_sha256: Digest
    passages: tuple[PassageRegistration, ...] = Field(min_length=1)


class EvidenceJudgment(Record):
    passage: Identifier
    document: Identifier
    page: PageNumber
    grade: Annotated[int, Field(strict=True, ge=0, le=2)]


class HumanReview(Record):
    status: Literal["draft", "reviewed", "adjudicated"]
    author: Label
    reviewer: Label | None = None
    reviewed_on: date | None = None
    notes: Label | None = None

    @model_validator(mode="after")
    def independent_review(self):
        if self.status != "draft" and (
            not self.reviewer or self.author.casefold() == self.reviewer.casefold() or self.reviewed_on is None
        ):
            raise ValueError("Reviewed labels require another named reviewer and a date.")
        if self.status == "adjudicated" and not self.notes:
            raise ValueError("Adjudicated labels require a decision note.")
        return self


class ReviewedQuestion(Record):
    id: Identifier
    question: Label
    category: Category
    answerability: Answerability
    sources: tuple[Identifier, ...] = Field(min_length=1)
    judgments: tuple[EvidenceJudgment, ...]
    review: HumanReview


class ExpandedBenchmark(Record):
    version: Literal["1.0.0"]
    target_reviewed_questions: int = Field(ge=150, strict=True)
    documents: tuple[ApprovedDocument, ...]
    questions: tuple[ReviewedQuestion, ...]

    @model_validator(mode="after")
    def validate_references(self):
        require_unique([doc.id for doc in self.documents], "document")
        require_unique([q.id for q in self.questions], "question")
        require_unique([q.question.casefold() for q in self.questions], "question text")
        sources = {doc.id: doc for doc in self.documents}
        passages = {p.id: (doc.id, p.page) for doc in self.documents for p in doc.passages}
        if len(passages) != sum(len(doc.passages) for doc in self.documents):
            raise ValueError("Passage IDs must be globally unique.")
        for q in self.questions:
            require_unique(list(q.sources), "question source")
            require_unique([row.passage for row in q.judgments], "judged passage")
            if not set(q.sources) <= sources.keys():
                raise ValueError("Question sources require documented rights.")
            for item in q.judgments:
                if item.document not in q.sources or passages.get(item.passage) != (item.document, item.page):
                    raise ValueError("Judgment passage or page is outside its reviewed source set.")
            if q.review.status != "draft":
                positive = any(item.grade > 0 for item in q.judgments)
                if not q.judgments or positive == (q.answerability is Answerability.UNANSWERABLE):
                    raise ValueError("Reviewed judgments must agree with answerability.")
        return self

    def summary(self):
        reviewed = [q for q in self.questions if q.review.status != "draft"]
        return {
            "version": self.version, "target": self.target_reviewed_questions,
            "approved_documents": len(self.documents),
            "registered_passages": sum(len(doc.passages) for doc in self.documents),
            "draft_questions": len(self.questions) - len(reviewed), "reviewed_questions": len(reviewed),
            "reviewed_by_category": {name: sum(q.category == name for q in reviewed) for name in CATEGORIES},
            "scored": 0, "target_met": len(reviewed) >= self.target_reviewed_questions,
        }


def load_expanded(path: Path = DEFAULT_EXPANDED) -> ExpandedBenchmark:
    return ExpandedBenchmark.model_validate_json(path.read_bytes())
