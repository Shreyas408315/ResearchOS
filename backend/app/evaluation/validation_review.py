"""Render and apply documented human review for the expanded evaluation cohort."""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from app.evaluation.dataset import Answerability, Identifier, Label, Record, require_unique
from app.evaluation.expanded_benchmark import ApprovedDocument, EvidenceJudgment
from app.services.research_grounding import quote_in_passage

STATUS = ("generated_candidate", "awaiting_human_review", "reviewed_accepted", "rejected")
CATEGORIES = Literal["direct", "paraphrase", "technical", "identifier", "numeric_date", "multi_page",
                     "multi_document", "comparison", "partial", "ambiguous", "contradictory", "unanswerable"]
NEXT = {
    "generated_candidate": {"awaiting_human_review"},
    "awaiting_human_review": {"reviewed_accepted", "rejected"},
    "reviewed_accepted": {"awaiting_human_review"},
    "rejected": {"awaiting_human_review"},
}


class SourceRating(EvidenceJudgment):
    evidence: Label | None = None

    @model_validator(mode="after")
    def quote_for_positive(self):
        if self.grade and not self.evidence:
            raise ValueError("Positive ratings require an exact source quote.")
        return self


class ReviewEvent(Record):
    status: Literal["awaiting_human_review", "reviewed_accepted", "rejected"]
    actor: Label
    actor_type: Literal["human", "automated"]
    timestamp: AwareDatetime
    notes: Label
    corrected_question: Label | None = None
    answerability: Answerability | None = None
    category: CATEGORIES | None = None
    judgments: tuple[SourceRating, ...] = ()
    ambiguity: Literal["none", "ambiguous", "contradictory"] | None = None


class Candidate(Record):
    id: Identifier
    question: Label
    author: Label
    origin: Literal["human_proposal", "generated_proposal"]
    source_documents: tuple[Identifier, ...] = Field(min_length=1)
    suggested_category: CATEGORIES
    events: tuple[ReviewEvent, ...] = ()

    @property
    def status(self):
        return self.events[-1].status if self.events else "generated_candidate"


class ReviewPacket(Record):
    version: Literal["1.0.0"]
    target: int = Field(ge=150, strict=True)
    documents: tuple[ApprovedDocument, ...]
    source_text: dict[Identifier, str]
    candidates: tuple[Candidate, ...]

    @model_validator(mode="after")
    def verify_corpus(self):
        require_unique([doc.id for doc in self.documents], "document")
        require_unique([row.id for row in self.candidates], "question")
        sources = {doc.id: doc for doc in self.documents}
        passages = {passage.id: (doc.id, passage.page, passage.text_sha256)
                    for doc in self.documents for passage in doc.passages}
        if len(passages) != sum(len(d.passages) for d in self.documents) or passages.keys() != self.source_text.keys():
            raise ValueError("The source text must match registered, unique passage IDs.")
        if any(hashlib.sha256(self.source_text[key].encode()).hexdigest() != props[2] for key, props in passages.items()):
            raise ValueError("Document evidence differs from its registered text hash.")
        self.check_candidates(sources, passages)
        return self

    def check_candidates(self, sources, passages):
        for row in self.candidates:
            require_unique(list(row.source_documents), "candidate source")
            if not set(row.source_documents) <= sources.keys():
                raise ValueError("Candidates must use sources with recorded reuse rights.")
            eligible = {key for key, props in passages.items() if props[0] in row.source_documents}
            previous, stamp = "generated_candidate", None
            for event in row.events:
                if event.status not in NEXT[previous] or (stamp is not None and event.timestamp <= stamp):
                    raise ValueError("Out-of-order review transition.")
                previous, stamp = event.status, event.timestamp
                if event.status in ("reviewed_accepted", "rejected") and (
                    event.actor_type != "human" or event.actor.casefold() == row.author.casefold()
                ):
                    raise ValueError("Only an independent human can accept or reject a review.")
                if event.status == "reviewed_accepted":
                    self.check_ratings(event, eligible, passages)

    def check_ratings(self, event, eligible, passages):
        if event.answerability is None or event.category is None or event.ambiguity is None:
            raise ValueError("Accepted questions require human answerability, category and ambiguity decisions.")
        require_unique([item.passage for item in event.judgments], "judgment")
        if {item.passage for item in event.judgments} != eligible:
            raise ValueError("Accepted questions need explicit positive or negative grades for the reviewed source set.")
        for item in event.judgments:
            if (item.document, item.page) != passages[item.passage][:2] or (
                item.evidence and not quote_in_passage(item.evidence, self.source_text[item.passage])
            ):
                raise ValueError("Evidence quote, page or document does not match the source.")
        if any(item.grade for item in event.judgments) == (event.answerability is Answerability.UNANSWERABLE):
            raise ValueError("Relevance grades do not match answerability.")

    def counts(self):
        return {status: sum(row.status == status for row in self.candidates) for status in STATUS}


def apply_event(packet, key, event):
    if not any(row.id == key for row in packet.candidates):
        raise ValueError("Unknown review candidate.")
    raw = packet.model_dump()
    for row in raw["candidates"]:
        if row["id"] == key:
            row["events"] = (*row["events"], event.model_dump())
    return ReviewPacket.model_validate(raw)


def queue_markdown(packet):
    counts = packet.counts()
    lines = [
        "# ResearchOS expanded benchmark review queue", "",
        f"Target {packet.target} independently reviewed questions. Approved sources {len(packet.documents)}.", "",
        "| Status | Count |", "| --- | ---: |",
        *[f"| {key} | {value} |" for key, value in counts.items()], "",
        "Only accepts recorded by an independent human qualify. Check source rights and source text before a question enters the queue.", "",
    ]
    for candidate in packet.candidates:
        lines.extend([f"## {candidate.id} · {candidate.status}", "", candidate.question, ""])
        for doc in packet.documents:
            if doc.id not in candidate.source_documents:
                continue
            lines.extend([f"### {doc.title}", "", f"Source reference {doc.source_url_or_reference}.", ""])
            for passage in doc.passages:
                lines.extend([f"**{passage.id} · Page {passage.page}**", "", packet.source_text[passage.id], ""])
        for event in candidate.events:
            lines.append(f"- {event.timestamp.isoformat()} · {event.actor} · {event.status} · {event.notes}")
        lines.append("")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--candidate")
    parser.add_argument("--event", type=Path)
    args = parser.parse_args(argv)
    try:
        packet = ReviewPacket.model_validate_json(args.packet.read_bytes())
        if bool(args.candidate) != bool(args.event):
            raise ValueError("Supply a candidate ID and an event together.")
        if args.event:
            updated = apply_event(packet, args.candidate, ReviewEvent.model_validate_json(args.event.read_bytes()))
            args.output.write_text(updated.model_dump_json(indent=2)+"\n", encoding="utf-8")
        else:
            args.output.write_text(queue_markdown(packet), encoding="utf-8")
        return 0
    except Exception as exc:
        print(f"Review workflow failed ({type(exc).__name__}). No labels published.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
