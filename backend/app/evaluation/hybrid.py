import re
from dataclasses import dataclass, replace
from enum import StrEnum
from time import perf_counter
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings


class LexicalMode(StrEnum):
    ENGLISH_WEBSEARCH = "english-websearch"
    ENGLISH_TERMS = "english-terms"
    SIMPLE_TERMS = "simple-terms"


LEXICAL_CONFIG = {
    LexicalMode.ENGLISH_WEBSEARCH: ("english_terms", "pg_catalog.english"),
    LexicalMode.ENGLISH_TERMS: ("english_terms", "pg_catalog.english"),
    LexicalMode.SIMPLE_TERMS: ("simple_terms", "pg_catalog.simple"),
}
EXPLICIT_WEBSEARCH = re.compile(r'"|(?:^|\s)-\S|\bOR\b')


@dataclass(frozen=True)
class Candidate:
    id: UUID
    document_id: UUID
    page: int
    distance: float | None = None
    lexical_score: float | None = None


@dataclass(frozen=True)
class RankedCandidate:
    passage: Candidate
    vector_rank: int | None = None
    lexical_rank: int | None = None
    rrf_score: float | None = None


def build_lexical_index(db: Session) -> dict:
    if db.get_bind().dialect.name != "postgresql":
        raise ValueError("Lexical search requires an isolated PostgreSQL benchmark schema.")
    schema = db.scalar(text("SELECT current_schema()"))
    if not isinstance(schema, str) or not re.fullmatch(r"retrieval_eval_[0-9a-f]{32}", schema):
        raise ValueError("Refusing to create the lexical index outside an isolated benchmark schema.")
    start = perf_counter()
    db.execute(text("""
        CREATE TABLE eval_lexical (
            chunk_id uuid PRIMARY KEY REFERENCES research_chunks(id),
            english_terms tsvector NOT NULL,
            simple_terms tsvector NOT NULL
        )
    """))
    db.execute(text("""
        INSERT INTO eval_lexical (chunk_id, english_terms, simple_terms)
        SELECT c.id, to_tsvector('pg_catalog.english', d.title || ' ' || c.content),
               to_tsvector('pg_catalog.simple', d.title || ' ' || c.content)
        FROM research_chunks c
        JOIN research_documents d ON d.id = c.document_id AND d.project_id = c.project_id
    """))
    db.execute(text("CREATE INDEX eval_lexical_english_gin ON eval_lexical USING gin (english_terms)"))
    db.execute(text("CREATE INDEX eval_lexical_simple_gin ON eval_lexical USING gin (simple_terms)"))
    db.execute(text("ANALYZE eval_lexical"))
    build_ms = (perf_counter() - start) * 1000
    rows, heap, index = db.execute(text("""
        SELECT count(*), pg_relation_size('eval_lexical'), pg_indexes_size('eval_lexical') FROM eval_lexical
    """)).one()
    return {"rows": rows, "heap_bytes": heap, "index_bytes": index, "build_ms": build_ms}


def lexical_search(
    db: Session, config: Settings, owner: UUID, project: UUID, query: str, *,
    mode: LexicalMode, limit: int,
) -> list[Candidate]:
    column, language = LEXICAL_CONFIG[mode]
    # PostgreSQL builds the query lexemes. Natural questions can match any term.
    # Explicit phrases and operators preserve the native web-search grammar.
    parsed = "websearch_to_tsquery(CAST(:language AS regconfig), :query)"
    if mode != LexicalMode.ENGLISH_WEBSEARCH and not EXPLICIT_WEBSEARCH.search(query):
        parsed = ("CAST(replace(CAST(plainto_tsquery(CAST(:language AS regconfig), :query) AS text), "
                  "' & ', ' | ') AS tsquery)")
    rows = db.execute(text(f"""
        WITH search AS (SELECT {parsed} AS terms)
        SELECT c.id, c.document_id, c.page, ts_rank_cd(x.{column}, search.terms) AS score
        FROM eval_lexical x
        JOIN research_chunks c ON c.id = x.chunk_id
        JOIN research_documents d ON d.id = c.document_id AND d.project_id = c.project_id
        JOIN projects p ON p.id = d.project_id
        CROSS JOIN search
        WHERE p.id = :project AND p.owner_id = :owner
          AND d.status = 'ready' AND d.embedding_model = :model AND d.embedding_dimensions = :dimensions
          AND numnode(search.terms) > 0 AND x.{column} @@ search.terms
        ORDER BY score DESC, c.id
        LIMIT :limit
    """), {
        "language": language, "query": query, "project": project, "owner": owner, "limit": limit,
        "model": config.research_embedding_model, "dimensions": config.research_embedding_dimensions,
    })
    return [Candidate(row.id, row.document_id, row.page, lexical_score=float(row.score)) for row in rows]


def first_ranks(items: list[Candidate]) -> dict[UUID, tuple[int, Candidate]]:
    ranks: dict[UUID, tuple[int, Candidate]] = {}
    for rank, item in enumerate(items, start=1):
        ranks.setdefault(item.id, (rank, item))
    return ranks


def reciprocal_rank_fusion(
    vector: list[Candidate], lexical: list[Candidate], *, constant: int, limit: int,
) -> tuple[RankedCandidate, ...]:
    if constant < 1 or limit < 1:
        raise ValueError("RRF constant and result limit must be positive.")
    vector_ranks, lexical_ranks = first_ranks(vector), first_ranks(lexical)
    fused = []
    for key in vector_ranks.keys() | lexical_ranks.keys():
        vector_rank, semantic = vector_ranks.get(key, (None, None))
        lexical_rank, terms = lexical_ranks.get(key, (None, None))
        if semantic and terms:
            if (semantic.document_id, semantic.page) != (terms.document_id, terms.page):
                raise ValueError("A passage has inconsistent source provenance.")
            passage = replace(semantic, lexical_score=terms.lexical_score)
        else:
            passage = semantic or terms
        score = sum(1 / (constant + rank) for rank in (vector_rank, lexical_rank) if rank is not None)
        fused.append(RankedCandidate(passage, vector_rank, lexical_rank, score))
    return tuple(sorted(fused, key=lambda item: (-item.rrf_score, item.passage.id))[:limit])
