import hashlib
import json
import re
from dataclasses import dataclass
from enum import StrEnum
from functools import cached_property
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

def quote_in_passage(quote: str, content: str) -> bool:
    if not quote or not any(character.isalnum() for character in quote):
        return False
    prefix = r"(?<!\w)" if quote[0].isalnum() else ""
    suffix = r"(?!\w)" if quote[-1].isalnum() else ""
    return re.search(prefix + re.escape(quote) + suffix, " ".join(content.split())) is not None

Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,63}$")]
Label = Annotated[str, StringConstraints(min_length=1, max_length=240)]
PageNumber = Annotated[int, Field(strict=True, ge=1, le=200)]


class Category(StrEnum):
    DIRECT = "direct"
    MULTI_PAGE = "multi_page"
    MULTI_DOCUMENT = "multi_document"
    PARAPHRASE = "paraphrase"
    TERMINOLOGY = "terminology"
    NO_EVIDENCE = "no_evidence"
    PARTIAL = "partial"
    AMBIGUOUS = "ambiguous"
    MISLEADING = "misleading"


class Answerability(StrEnum):
    ANSWERABLE = "answerable"
    PARTIAL = "partial"
    UNANSWERABLE = "unanswerable"
    AMBIGUOUS = "ambiguous"


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True, hide_input_in_errors=True)


class Page(Record):
    id: Identifier
    page: PageNumber
    text: Annotated[str, StringConstraints(min_length=1, max_length=2400)]


class Document(Record):
    id: Identifier
    scope: Identifier
    title: Label
    pages: Annotated[tuple[Page, ...], Field(min_length=1, max_length=200)]


class Judgment(Record):
    passage: Identifier
    grade: Annotated[int, Field(strict=True, ge=0, le=2)]
    confusable: bool = False


class Fact(Record):
    id: Identifier
    statement: Label
    excerpt: Label
    supports: Annotated[tuple[Identifier, ...], Field(min_length=1)]


class Question(Record):
    id: Identifier
    scope: Identifier
    category: Category
    answerability: Answerability
    question: Annotated[str, StringConstraints(min_length=3, max_length=1200)]
    judgments: Annotated[tuple[Judgment, ...], Field(min_length=1)]
    facts: tuple[Fact, ...] = ()

    @cached_property
    def grades(self) -> dict[str, int]:
        return {judgment.passage: judgment.grade for judgment in self.judgments}

    @cached_property
    def facts_by_id(self) -> dict[str, Fact]:
        return {fact.id: fact for fact in self.facts}


@dataclass(frozen=True)
class Provenance:
    scope: str
    document: str
    page: int
    text: str


class Benchmark(Record):
    version: Annotated[str, StringConstraints(pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$")]
    title: Label
    documents: Annotated[tuple[Document, ...], Field(min_length=1)]
    questions: Annotated[tuple[Question, ...], Field(min_length=1)]

    @cached_property
    def catalog(self) -> dict[str, Provenance]:
        return {
            page.id: Provenance(document.scope, document.id, page.page, page.text)
            for document in self.documents
            for page in document.pages
        }

    @cached_property
    def scopes(self) -> tuple[str, ...]:
        return tuple(sorted({document.scope for document in self.documents}))

    @cached_property
    def sha256(self) -> str:
        canonical = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()

    @model_validator(mode="after")
    def valid_ground_truth(self):
        require_unique([document.id for document in self.documents], "document")
        require_unique([page.id for document in self.documents for page in document.pages], "passage")
        require_unique([question.id for question in self.questions], "question")
        require_unique([(question.scope, question.question.casefold()) for question in self.questions], "question text")
        for document in self.documents:
            if [page.page for page in document.pages] != list(range(1, len(document.pages) + 1)):
                raise ValueError("Document pages must be sequential and start at one.")

        for question in self.questions:
            require_unique([item.passage for item in question.judgments], "passage judgment")
            require_unique([fact.id for fact in question.facts], "fact")
            scoped_passages = {key for key, value in self.catalog.items() if value.scope == question.scope}
            if question.grades.keys() != scoped_passages:
                raise ValueError("Judge every passage in the question scope exactly once.")
            if not scoped_passages:
                raise ValueError("Question must use a defined scope.")
            positive = {key for key, grade in question.grades.items() if grade > 0}
            if bool(positive) == (question.answerability == Answerability.UNANSWERABLE):
                raise ValueError("Positive judgments must agree with expected answerability.")
            expected = {
                Category.NO_EVIDENCE: Answerability.UNANSWERABLE,
                Category.PARTIAL: Answerability.PARTIAL,
                Category.AMBIGUOUS: Answerability.AMBIGUOUS,
            }.get(question.category, Answerability.ANSWERABLE)
            if question.answerability != expected:
                raise ValueError("Question category contradicts expected answerability.")
            relevant = [self.catalog[key] for key in positive]
            if question.category == Category.MULTI_DOCUMENT and len({entry.document for entry in relevant}) < 2:
                raise ValueError("Multi-document cases require evidence from distinct documents.")
            if question.category == Category.MULTI_PAGE and not any(
                len({other.page for other in relevant if other.document == entry.document}) > 1
                for entry in relevant
            ):
                raise ValueError("Multi-page cases require distinct pages in a single document.")
            if question.category == Category.MISLEADING and not any(item.confusable for item in question.judgments):
                raise ValueError("Misleading cases require a manually flagged distractor.")
            if any(item.confusable and item.grade for item in question.judgments):
                raise ValueError("Only irrelevant passages may be flagged as confusable.")
            for fact in question.facts:
                require_unique(fact.supports, "fact support")
                if not set(fact.supports) <= positive:
                    raise ValueError("A fact must reference relevant passages in its scope.")
                if not all(quote_in_passage(fact.excerpt, self.catalog[key].text) for key in fact.supports):
                    raise ValueError("Manually supplied fact excerpt is missing from its supporting passage.")
        return self


def require_unique(items, kind: str):
    if len(set(items)) != len(items):
        raise ValueError(f"Duplicate {kind} identifier.")


def load_dataset(path: Path) -> Benchmark:
    return Benchmark.model_validate_json(path.read_bytes())
