"""Offline checks for the candidate-only preparation bundle."""

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, model_validator

from app.evaluation.dataset import Identifier, PageNumber, Record

from .human_review.journal import extract, file_digest
from .human_review.provenance import Publication, SHAREABLE, Text
from .human_review.records import Hash

Category = Literal["direct_factual", "multi_page", "multi_document", "paraphrased", "qualifier_sensitive",
                   "ambiguous", "contradictory_evidence", "partial_evidence", "unanswerable"]
ANSWERABILITY = {
    "ambiguous": "ambiguous",
    "partial_evidence": "partial",
    "unanswerable": "unanswerable",
}
DISTRIBUTION = {
    "direct_factual": 6, "multi_page": 5, "multi_document": 5, "paraphrased": 4, "qualifier_sensitive": 3,
    "ambiguous": 2, "contradictory_evidence": 2, "partial_evidence": 1, "unanswerable": 2,
}


class CandidatePaper(Record):
    id: Identifier
    publication: Publication
    local_pdf_path: str
    sha256: Hash
    file_size: Annotated[int, Field(strict=True, gt=0, le=25 * 1024 * 1024)]
    page_count: PageNumber
    candidate_status: Literal["candidate"] = "candidate"
    selection_reason: Text
    document_quality: Text
    suggested_question_areas: tuple[Text, ...]
    reviewer_attention: Text

    def path_in(self, evaluation_root):
        root = evaluation_root.resolve()
        pdf = (root / self.local_pdf_path).resolve()
        if not pdf.is_relative_to(root) or pdf.suffix.lower() != ".pdf":
            raise ValueError(f"{self.id}: PDF path must stay in the isolated evaluation directory")
        return pdf


class Evidence(Record):
    id: Identifier
    candidate_id: Identifier
    page: PageNumber
    section: Text
    excerpt: Text
    start: Annotated[int, Field(strict=True, ge=0)]
    end: Annotated[int, Field(strict=True, gt=0)]


class ExpectedFact(Record):
    text: Text
    citations: Annotated[tuple[Identifier, ...], Field(min_length=1)]


class DraftQuestion(Record):
    id: Identifier
    question: Text
    source_candidate_ids: Annotated[tuple[Identifier, ...], Field(min_length=1)]
    source_publication_titles: Annotated[tuple[Text, ...], Field(min_length=1)]
    expected_answer: Text
    expected_facts: tuple[ExpectedFact, ...]
    evidence: Annotated[tuple[Evidence, ...], Field(min_length=1)]
    expected_citations: Annotated[tuple[Identifier, ...], Field(min_length=1)]
    category: Category
    answerability: Literal["answerable", "partial", "ambiguous", "unanswerable"]
    difficulty: Literal["basic", "intermediate", "advanced"]
    qualifiers: Annotated[tuple[Text, ...], Field(min_length=1)]
    reviewer_notes: Text
    limitation: Text | None = None
    interpretations: tuple[Text, ...] = ()
    sections_checked: tuple[Text, ...] = ()
    status: Literal["draft_pending_human_review"] = "draft_pending_human_review"

    @model_validator(mode="after")
    def check_annotation(self):
        if self.answerability != ANSWERABILITY.get(self.category, "answerable"):
            raise ValueError("Category and answerability disagree")
        if self.category in {"partial_evidence", "contradictory_evidence", "ambiguous", "unanswerable"} and not self.limitation:
            raise ValueError("Record the evidence limitation")
        if self.category == "unanswerable":
            if self.expected_facts or not self.sections_checked:
                raise ValueError("An unanswerable draft requires checked scope and no asserted facts")
        elif not self.expected_facts:
            raise ValueError("A supported draft requires at least one cited expected fact")
        if self.category == "ambiguous" and len(set(self.interpretations)) < 2:
            raise ValueError("Explain at least two interpretations")
        if self.category == "contradictory_evidence":
            if len(self.expected_facts) != 2 or not set(self.expected_facts[0].citations).isdisjoint(
                self.expected_facts[1].citations
            ):
                raise ValueError("Record both divergent claims with their own evidence")
        if self.category == "multi_document" and len(set(self.source_candidate_ids)) < 2:
            raise ValueError("A multi-document draft requires multiple documents")
        if self.category == "multi_page" and len({(row.candidate_id, row.page) for row in self.evidence}) < 2:
            raise ValueError("A multi-page draft requires distinct cited pages")
        return self


def normalize(value: str) -> str:
    return " ".join(value.split())


def bibliographic_text(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", value).casefold())


def validate_metadata(source: CandidatePaper, pages):
    publication = source.publication
    first = bibliographic_text(pages[0])
    if bibliographic_text(publication.title) not in first:
        raise ValueError(f"{source.id}: first-page title mismatch")
    if not all(bibliographic_text(author) in first for author in publication.authors):
        raise ValueError(f"{source.id}: first-page author mismatch")
    if str(publication.publication_year) not in first:
        raise ValueError(f"{source.id}: first-page publication year mismatch")


def verify_source(evaluation_root, source):
    if source.publication.permission_class not in SHAREABLE:
        raise ValueError(f"{source.id}: missing permission to include this PDF in shared preparation")
    path = source.path_in(evaluation_root)
    if path.stat().st_size != source.file_size or file_digest(path) != source.sha256:
        raise ValueError(f"{source.id}: full-text fingerprint mismatch")
    data = extract(path, "pdf")
    if data["physical_pages"] != source.page_count or data["extraction_status"] != "extracted":
        raise ValueError(f"{source.id}: unreadable PDF or incorrect page count")
    validate_metadata(source, data["pages"])
    return tuple(map(normalize, data["pages"]))


def source_index(sources):
    seen = set()
    indexed = {}
    for source in sources:
        publication = source.publication
        keys = {("candidate ID", source.id), ("full-text hash", source.sha256), *publication.duplicate_keys().items()}
        duplicates = seen & keys
        if duplicates:
            raise ValueError(f"{source.id}: duplicate " + ", ".join(sorted(key for key, _ in duplicates)))
        seen.update(keys)
        indexed[source.id] = source
    return indexed


def validate_draft(question, sources, pages):
    ids = question.source_candidate_ids
    if len(ids) != len(set(ids)) or any(source_id not in sources for source_id in ids):
        raise ValueError(f"{question.id}: unknown or duplicate source candidate")
    if question.source_publication_titles != tuple(sources[source_id].publication.title for source_id in ids):
        raise ValueError(f"{question.id}: publication titles do not correspond to the source IDs")
    if set(ids) != {row.candidate_id for row in question.evidence}:
        raise ValueError(f"{question.id}: citations must cover every declared source")
    citations = {row.id for row in question.evidence}
    if len(citations) != len(question.evidence) or tuple(row.id for row in question.evidence) != question.expected_citations:
        raise ValueError(f"{question.id}: invalid or duplicate citation IDs")
    if question.expected_facts and {cid for fact in question.expected_facts for cid in fact.citations} != citations:
        raise ValueError(f"{question.id}: missing or unknown fact citations")
    for evidence in question.evidence:
        document = pages[evidence.candidate_id]
        if evidence.page > len(document):
            raise ValueError(f"{question.id}: cited page does not exist")
        page = document[evidence.page - 1]
        if not (evidence.start < evidence.end <= len(page)
                and page[evidence.start:evidence.end] == evidence.excerpt):
            raise ValueError(f"{question.id}: excerpt does not match the normalized PDF page at its recorded location")


def validate_bundle(evaluation_root, sources, questions):
    indexed = source_index(sources)
    if len(indexed) != 15 or Counter(item.category for item in questions) != DISTRIBUTION:
        raise ValueError("Preparation bundle must contain 15 candidates and the planned 30-draft distribution")
    if len({item.id for item in questions}) != 30 or len({normalize(item.question).casefold() for item in questions}) != 30:
        raise ValueError("Draft IDs and question texts must be distinct")
    if set(indexed) != {key for item in questions for key in item.source_candidate_ids}:
        raise ValueError("All 15 candidate papers must be represented in the draft bank")
    with ThreadPoolExecutor(max_workers=4) as pool:
        pages = dict(zip(indexed, pool.map(lambda row: verify_source(evaluation_root, row), indexed.values()), strict=True))
    for question in questions:
        validate_draft(question, indexed, pages)
    return {"candidate_sources": len(sources), "draft_questions": len(questions),
            "evidence_checks": sum(len(question.evidence) for question in questions),
            "categories": dict(sorted(Counter(item.category for item in questions).items()))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Path to the preparation bundle in the evaluation directory")
    args = parser.parse_args()
    try:
        source_path = args.directory / "sources" / "candidates.json"
        question_path = args.directory / "questions" / "draft-question-bank.json"
        source_data = json.loads(source_path.read_bytes())
        question_data = json.loads(question_path.read_bytes())
        if source_data["kind"] != "candidate_papers" or question_data["kind"] != "draft_question_bank":
            raise ValueError("The preparation checker requires candidate records and draft questions")
        sources = [CandidatePaper.model_validate(item) for item in source_data["candidates"]]
        questions = [DraftQuestion.model_validate(item) for item in question_data["drafts"]]
        print(json.dumps(validate_bundle(args.directory.parent, sources, questions), sort_keys=True))
    except (ValueError, OSError, KeyError) as exc:
        print(f"Preparation verification failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
