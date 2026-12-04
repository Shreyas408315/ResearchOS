import re
from dataclasses import dataclass
from time import perf_counter
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Float, and_, case, func, select, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.evaluation.dataset import Benchmark, Question
from app.evaluation.reranker import Candidate
from app.evaluation.retrieval import VectorSnapshot, isolated_database, seed, stable_id
from app.models import Project, ResearchChunk, ResearchDocument
from app.repositories import projects, research

DEPTHS = (5, 10, 20)


@dataclass(frozen=True)
class CandidatePool:
    production: tuple[Candidate, ...]
    candidates: tuple[Candidate, ...]
    vector_ms: float
    candidate_ms: float


@dataclass(frozen=True)
class CandidateSnapshot:
    questions: dict[str, CandidatePool]
    authorization: dict[str, bool]
    database: dict


def require_isolated(db: Session):
    if db.get_bind().dialect.name != "postgresql":
        raise ValueError("Deeper retrieval requires an isolated PostgreSQL benchmark schema.")
    schema = db.scalar(text("SELECT current_schema()"))
    if not isinstance(schema, str) or not re.fullmatch(r"retrieval_eval_[0-9a-f]{32}", schema):
        raise ValueError("Deeper retrieval requires an isolated PostgreSQL benchmark schema.")


def _candidate_query(db: Session, config: Settings, owner: UUID, project: UUID, vector: list[float]):
    # The production query exposes only its final shortlist. For the two deeper
    # pool experiments, materialize its existing candidate window before the
    # final top_k cut. Prefix equivalence to the production call is checked below.
    chunks, docs = ResearchChunk, ResearchDocument
    cosine = chunks.embedding.op("OPERATOR(public.<=>)", return_type=Float())(vector)
    distance = case((func.public.vector_dims(chunks.embedding) == config.research_embedding_dimensions, cosine))
    query = (
        select(chunks.id, chunks.document_id, docs.title, chunks.page, chunks.content, distance)
        .join(docs, and_(chunks.project_id == docs.project_id, chunks.document_id == docs.id))
        .join(Project, docs.project_id == Project.id)
        .where(Project.id == project, Project.owner_id == owner, research.current_index(config))
        .where(distance <= config.research_max_cosine_distance)
        .order_by(distance, chunks.id)
        .limit(config.research_top_k * research.CANDIDATE_MULTIPLIER)
    )
    selected = []
    for row in db.execute(query):
        item = research.Passage(*row)
        if not any(research.overlapping(item, previous) for previous in selected):
            selected.append(item)
    return selected


def deeper_vector_search(db: Session, config: Settings, owner: UUID, project: UUID, vector: list[float]):
    require_isolated(db)
    return _candidate_query(db, config, owner, project, vector)


def verify_scope(benchmark: Benchmark, question: Question, candidates) -> None:
    owner = stable_id(benchmark, "user", question.scope)
    project = stable_id(benchmark, "project", question.scope)
    documents = {item.id: item for item in benchmark.documents}
    seen = set()
    for rank, hit in enumerate(candidates, 1):
        entry = benchmark.catalog.get(hit.key)
        if (
            entry is None or entry.scope != question.scope or hit.scope != question.scope
            or hit.owner_id != owner or hit.project_id != project or hit.chunk_id in seen
            or hit.document != entry.document or hit.page != entry.page or hit.vector_rank != rank
            or hit.chunk_id != stable_id(benchmark, "passage", hit.key)
            or hit.content != f"{documents[entry.document].title}\n{entry.text}"
        ):
            raise ValueError("Candidate scope or provenance verification failed.")
        seen.add(hit.chunk_id)


def checks_for_project(db, config, scopes, benchmark, vectors, key) -> dict:
    scope = scopes[key]
    outsider = next((other.owner for other in scopes.values() if other.owner != scope.owner), UUID(int=0))
    page = next(item.pages[0] for item in benchmark.documents if item.scope == key)
    vector = vectors.passages[page.id]
    denied = False
    try:
        projects.get_owned(db, outsider, scope.project)
    except HTTPException as exc:
        denied = exc.status_code == 404
    cross_owner = denied and not _candidate_query(db, config, outsider, scope.project, vector)
    positive = _candidate_query(db, config, scope.owner, scope.canary_project, vector)
    own = _candidate_query(db, config, scope.owner, scope.project, vector)
    sibling = [row.id for row in positive] == [scope.canary_chunk] and bool(own) and all(
        row.id != scope.canary_chunk for row in own
    )
    return {"cross_owner_rejected": cross_owner, "sibling_project_isolated": sibling}


def capture_pools(benchmark: Benchmark, vectors: VectorSnapshot, config: Settings) -> CandidateSnapshot:
    vectors.validate_for(benchmark, config)
    identities = {stable_id(benchmark, "passage", key): key for key in benchmark.catalog}
    questions = {}
    authorization = {"cross_owner_rejected": True, "sibling_project_isolated": True, "all_candidates_in_scope": True}
    with isolated_database(config) as db:
        require_isolated(db)
        scopes = seed(db, benchmark, vectors, config)
        for index, question in enumerate(benchmark.questions):
            scope = scopes[question.scope]
            projects.get_owned(db, scope.owner, scope.project)
            vector = vectors.queries[question.id]
            measured = {}
            sources = ((research.retrieve, "production"), (_candidate_query, "deep"))
            if index % 2:
                sources = sources[::-1]
            for search, label in sources:
                start = perf_counter()
                if label == "production":
                    rows = search(db, scope.owner, scope.project, vector, config)
                else:
                    rows = search(db, config, scope.owner, scope.project, vector)
                measured[label] = (rows, (perf_counter() - start) * 1000)
            production, vector_ms = measured["production"]
            deep, candidate_ms = measured["deep"]
            if production != deep[:config.research_top_k]:
                raise ValueError("Candidate prefix differs from the production vector query.")
            candidates = []
            for rank, row in enumerate(deep, 1):
                entry_key = identities.get(row.id)
                entry = benchmark.catalog.get(entry_key)
                if entry is None or stable_id(benchmark, "document", entry.document) != row.document_id:
                    raise ValueError("Candidate scope or provenance verification failed.")
                candidates.append(Candidate(
                    entry_key, row.id, entry.document, row.page, entry.scope, scope.owner, scope.project,
                    rank, row.distance, f"{row.title}\n{row.content}",
                ))
            if len({candidate.chunk_id for candidate in candidates}) != len(candidates):
                raise ValueError("Duplicate candidate identity.")
            verify_scope(benchmark, question, candidates)
            snapshot = tuple(candidates)
            questions[question.id] = CandidatePool(snapshot[:len(production)], snapshot, vector_ms, candidate_ms)
        for key in scopes:
            for label, passed in checks_for_project(db, config, scopes, benchmark, vectors, key).items():
                authorization[label] &= passed
        database = {
            "engine": "postgresql", "distance": "cosine",
            "server_version": db.scalar(text("SHOW server_version")),
            "pgvector": db.scalar(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")),
            "alembic_revision": db.scalar(text("SELECT version_num FROM alembic_version")),
        }
    if not all(authorization.values()):
        raise ValueError("Benchmark scope authorization failed.")
    return CandidateSnapshot(questions, authorization, database)
