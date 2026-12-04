import math
from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Float, and_, case, func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Project, ResearchChunk, ResearchDocument

CANDIDATE_MULTIPLIER = 4
OVERLAP_THRESHOLD = 0.85


def documents(owner: UUID, project_id: UUID):
    return (
        select(ResearchDocument)
        .join(Project, ResearchDocument.project_id == Project.id)
        .where(Project.id == project_id, Project.owner_id == owner)
    )


def owned_document(db: Session, owner: UUID, project_id: UUID, document_id: UUID, *, lock=False):
    query = documents(owner, project_id).where(ResearchDocument.id == document_id)
    if lock:
        query = query.with_for_update(of=ResearchDocument)
    document = db.scalar(query)
    if document is None:
        raise HTTPException(404, "Document not found.")
    return document


def current_index(config: Settings):
    return and_(
        ResearchDocument.status == "ready",
        ResearchDocument.embedding_model == config.research_embedding_model,
        ResearchDocument.embedding_dimensions == config.research_embedding_dimensions,
    )


@dataclass(frozen=True)
class Passage:
    id: UUID
    document_id: UUID
    title: str
    page: int
    content: str
    distance: float


def retrieve(db: Session, owner: UUID, project: UUID, vector: list[float], config: Settings):
    chunks = ResearchChunk
    docs = ResearchDocument
    query = (
        select(chunks.id, chunks.document_id, docs.title, chunks.page, chunks.content)
        .join(docs, and_(chunks.project_id == docs.project_id, chunks.document_id == docs.id))
        .join(Project, docs.project_id == Project.id)
        .where(Project.id == project, Project.owner_id == owner, current_index(config))
    )
    limit = config.research_top_k * CANDIDATE_MULTIPLIER
    if db.get_bind().dialect.name == "postgresql":
        # Qualify the operator to also support isolated schemas in the test suite.
        cosine = chunks.embedding.op("OPERATOR(public.<=>)", return_type=Float())(vector)
        distance = case((func.public.vector_dims(chunks.embedding) == config.research_embedding_dimensions, cosine))
        rows = db.execute(
            query.add_columns(distance).where(distance <= config.research_max_cosine_distance)
            .order_by(distance, chunks.id).limit(limit)
        )
        candidates = [Passage(*row) for row in rows]
    else:
        # SQLite supports the offline test database. Production uses PostgreSQL.
        candidates = [
            Passage(*row[:-1], cosine_distance(vector, row[-1]))
            for row in db.execute(query.add_columns(chunks.embedding))
        ]
        candidates = sorted(
            (row for row in candidates if row.distance <= config.research_max_cosine_distance),
            key=lambda row: (row.distance, row.id),
        )[:limit]
    selected = []
    for candidate in candidates:
        if any(overlapping(candidate, previous) for previous in selected):
            continue
        selected.append(candidate)
        if len(selected) == config.research_top_k:
            break
    return selected


def cosine_distance(first, second):
    if len(first) != len(second):
        return math.inf
    norm = math.hypot(*first) * math.hypot(*second)
    return 1 - sum(a * b for a, b in zip(first, second, strict=True)) / norm if norm else math.inf


def overlapping(first: Passage, second: Passage) -> bool:
    if first.document_id != second.document_id or first.page != second.page:
        return False
    first_words = first.content.casefold().split()
    second_words = second.content.casefold().split()
    first_set, second_set = set(first_words), set(second_words)
    return len(first_set & second_set) / max(1, min(len(first_set), len(second_set))) >= OVERLAP_THRESHOLD
