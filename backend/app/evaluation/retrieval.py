import hashlib
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Annotated
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from pydantic import Field, StringConstraints
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateSchema

from app.core.config import Settings
from app.evaluation.dataset import Benchmark, Record
from app.models import Project, ResearchChunk, ResearchDocument, User
from app.repositories import projects, research
from app.services.research_embeddings import Embedder, passage_input, question_input, validate_vector
from app.services.research_pdf import chunk_pages

BACKEND = Path(__file__).resolve().parents[2]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Coordinate = Annotated[float, Field(strict=True, allow_inf_nan=False)]


class VectorSnapshot(Record):
    dataset_sha256: Digest
    model: str
    dimensions: Annotated[int, Field(strict=True, ge=1, le=3072)]
    passages: dict[str, list[Coordinate]]
    queries: dict[str, list[Coordinate]]

    def validate_for(self, benchmark: Benchmark, config: Settings) -> None:
        if (
            self.dataset_sha256 != benchmark.sha256
            or self.model != config.research_embedding_model
            or self.dimensions != config.research_embedding_dimensions
            or self.passages.keys() != benchmark.catalog.keys()
            or self.queries.keys() != {question.id for question in benchmark.questions}
        ):
            raise ValueError("Embedding snapshot does not match the dataset and embedding configuration.")
        for vector in [*self.passages.values(), *self.queries.values()]:
            validate_vector(vector, self.dimensions)


@dataclass(frozen=True)
class RankedPassage:
    passage: str | None
    document: str | None
    page: int | None
    distance: float | None


@dataclass(frozen=True)
class Observation:
    ranking: tuple[RankedPassage, ...]
    retrieval_ms: float


@dataclass(frozen=True)
class RetrievalRun:
    questions: dict[str, Observation]
    authorization: dict[str, bool]
    database: dict


@dataclass(frozen=True)
class Scope:
    owner: UUID
    project: UUID
    canary_project: UUID
    canary_chunk: UUID


def payloads(benchmark: Benchmark, config: Settings):
    for document in benchmark.documents:
        indexed = chunk_pages(
            [page.text for page in document.pages],
            config.research_chunk_chars,
            config.research_chunk_overlap,
        )
        if indexed != [(page.page, page.text) for page in document.pages]:
            raise ValueError("A labeled page no longer maps to one passage under the configured chunker.")
        yield document


async def capture_vectors(benchmark: Benchmark, config: Settings, embedder: Embedder) -> VectorSnapshot:
    documents = tuple(payloads(benchmark, config))
    passages = {}
    queries = {}
    for document in documents:
        for start in range(0, len(document.pages), 8):
            pages = document.pages[start:start + 8]
            result = await embedder.embed_many([passage_input(document.title, page.text) for page in pages])
            passages.update((page.id, vector) for page, vector in zip(pages, result, strict=True))
    for question in benchmark.questions:
        vector, = await embedder.embed_many([question_input(question.question)])
        queries[question.id] = vector
    snapshot = VectorSnapshot(
        dataset_sha256=benchmark.sha256, model=config.research_embedding_model,
        dimensions=config.research_embedding_dimensions, passages=passages, queries=queries,
    )
    snapshot.validate_for(benchmark, config)
    return snapshot


def stable_id(benchmark: Benchmark, kind: str, key: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"researchos:retrieval-evaluation:{benchmark.sha256}:{kind}:{key}")


def document_row(
    config: Settings, project: UUID, document_id: UUID, key: str, title: str, pages: int,
) -> ResearchDocument:
    return ResearchDocument(
        id=document_id, project_id=project, filename=f"{key}.txt", title=title,
        sha256=hashlib.sha256(key.encode()).hexdigest(), size_bytes=len(title.encode()),
        page_count=pages, chunk_count=pages, status="ready",
        embedding_model=config.research_embedding_model,
        embedding_dimensions=config.research_embedding_dimensions,
    )


def seed(db: Session, benchmark: Benchmark, vectors: VectorSnapshot, config: Settings) -> dict[str, Scope]:
    documents = tuple(payloads(benchmark, config))
    scopes = {
        key: Scope(
            stable_id(benchmark, "user", key), stable_id(benchmark, "project", key),
            stable_id(benchmark, "shadow-project", key), stable_id(benchmark, "shadow-passage", key),
        )
        for key in benchmark.scopes
    }
    for key, scope in scopes.items():
        db.add(User(id=scope.owner, full_name=f"Benchmark {key}", email=f"{key}@example.invalid",
                    hashed_password="benchmark-account-cannot-authenticate"))
    db.flush()
    for key, scope in scopes.items():
        db.add_all([
            Project(id=scope.project, owner_id=scope.owner, name=f"Benchmark {key}"),
            Project(id=scope.canary_project, owner_id=scope.owner, name=f"Benchmark {key} isolation check"),
        ])
    db.flush()
    for document in documents:
        project_id = scopes[document.scope].project
        document_id = stable_id(benchmark, "document", document.id)
        db.add(document_row(config, project_id, document_id, document.id, document.title, len(document.pages)))
        db.flush()
        db.add_all([
            ResearchChunk(
                id=stable_id(benchmark, "passage", page.id), project_id=project_id,
                document_id=document_id, page=page.page, position=position, content=page.text,
                embedding=vectors.passages[page.id],
            )
            for position, page in enumerate(document.pages)
        ])
    for key, scope in scopes.items():
        first = next(document.pages[0] for document in documents if document.scope == key)
        canary_document = stable_id(benchmark, "shadow-document", key)
        db.add(document_row(config, scope.canary_project, canary_document, key, "Synthetic isolation canary", 1))
        db.flush()
        db.add(ResearchChunk(
            id=scope.canary_chunk, project_id=scope.canary_project, document_id=canary_document,
            page=1, position=0, content="Synthetic isolation canary.", embedding=vectors.passages[first.id],
        ))
    db.flush()
    return scopes


def execute(db: Session, benchmark: Benchmark, vectors: VectorSnapshot, config: Settings) -> RetrievalRun:
    vectors.validate_for(benchmark, config)
    scopes = seed(db, benchmark, vectors, config)
    known = {stable_id(benchmark, "passage", key): key for key in benchmark.catalog}
    owner_denied = True
    canaries_excluded = True
    for key, scope in scopes.items():
        first = next(document.pages[0] for document in benchmark.documents if document.scope == key)
        vector = vectors.passages[first.id]
        another_owner = next((item.owner for item in scopes.values() if item.owner != scope.owner), uuid4())
        try:
            projects.get_owned(db, another_owner, scope.project)
        except HTTPException as exc:
            owner_denied &= exc.status_code == 404
        else:
            owner_denied = False
        owner_denied &= not research.retrieve(db, another_owner, scope.project, vector, config)
        shadow = research.retrieve(db, scope.owner, scope.canary_project, vector, config)
        visible = research.retrieve(db, scope.owner, scope.project, vector, config)
        canaries_excluded &= [item.id for item in shadow] == [scope.canary_chunk] and bool(visible) and all(
            item.id in known and benchmark.catalog[known[item.id]].scope == key for item in visible
        )

    observations = {}
    for question in benchmark.questions:
        scope = scopes[question.scope]
        projects.get_owned(db, scope.owner, scope.project)
        start = perf_counter()
        selected = research.retrieve(db, scope.owner, scope.project, vectors.queries[question.id], config)
        elapsed = (perf_counter() - start) * 1000
        ranking = []
        for row in selected:
            passage = known.get(row.id)
            entry = benchmark.catalog[passage] if passage else None
            if (
                entry is None or entry.scope != question.scope or entry.page != row.page
                or stable_id(benchmark, "document", entry.document) != row.document_id
            ):
                ranking.append(RankedPassage(None, None, None, None))
            else:
                ranking.append(RankedPassage(passage, entry.document, entry.page, row.distance))
        observations[question.id] = Observation(tuple(ranking), elapsed)
    engine = db.get_bind().dialect.name
    database = {"engine": engine, "distance": "cosine"}
    if engine == "postgresql":
        database.update(
            server_version=db.scalar(text("SHOW server_version")),
            pgvector=db.scalar(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")),
            alembic_revision=db.scalar(text("SELECT version_num FROM alembic_version")),
        )
    return RetrievalRun(observations, {
        "cross_owner_rejected": owner_denied,
        "scope_canaries_excluded": canaries_excluded,
        "rankings_stayed_in_scope": all(
            hit.passage is not None for item in observations.values() for hit in item.ranking
        ),
    }, database)


@contextmanager
def isolated_database(config: Settings) -> Iterator[Session]:
    engine = create_engine(config.database_url, hide_parameters=True, poolclass=NullPool)
    try:
        with engine.connect() as connection, connection.begin() as transaction:
            try:
                installed = connection.scalar(text(
                    "SELECT EXISTS (SELECT 1 FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace "
                    "WHERE e.extname = 'vector' AND n.nspname = 'public')"
                ))
                if not installed:
                    raise ValueError("pgvector must already be installed in public.")
                schema = "retrieval_eval_" + uuid4().hex
                connection.execute(CreateSchema(schema))
                connection.execute(text(f"SET LOCAL search_path TO {schema}"))
                if connection.scalar(text("SELECT current_schema()")) != schema:
                    raise RuntimeError("Could not isolate the evaluation schema.")
                alembic = Config(str(BACKEND / "alembic.ini"))
                alembic.set_main_option("script_location", (BACKEND / "alembic").as_posix())
                alembic.attributes["connection"] = connection
                command.upgrade(alembic, "head")
                with Session(connection, join_transaction_mode="rollback_only") as session:
                    yield session
            finally:
                if transaction.is_active:
                    transaction.rollback()
    finally:
        engine.dispose()
