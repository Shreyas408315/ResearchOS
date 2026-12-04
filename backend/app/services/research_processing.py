import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import ResearchChunk, ResearchDocument
from app.services.research_embeddings import Embedder, EmbeddingFailure, passage_input, validate_vector
from app.services.research_pdf import PdfFailure, chunk_pages, read_pdf
from app.services.research_storage import document_path, staged_path

PROCESSING_SECONDS = 180


def retry_allowed(document: ResearchDocument) -> bool:
    if document.status == "failed":
        return True
    timestamp = document.processing_started_at if document.status == "processing" else document.updated_at
    if document.status not in ("queued", "processing") or not timestamp:
        return False
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=UTC)
    seconds = PROCESSING_SECONDS + 30 if document.status == "processing" else 30
    return datetime.now(UTC) - timestamp > timedelta(seconds=seconds)


def claim(bind, document_id: UUID, project_id: UUID):
    with Session(bind) as db:
        document = db.scalar(select(ResearchDocument).where(
            ResearchDocument.id == document_id, ResearchDocument.project_id == project_id,
        ).with_for_update())
        if document is None or not (document.status == "queued" or retry_allowed(document)):
            return None
        token = uuid4()
        filename = document.filename
        document.processing_token = token
        document.processing_started_at = datetime.now(UTC)
        document.status = "processing"
        document.error_code = None
        db.commit()
        return token, filename


def finish(bind, document_id, project_id, token, config, extracted=None, chunks=(), error=None):
    with Session(bind) as db:
        document = db.scalar(select(ResearchDocument).where(
            ResearchDocument.id == document_id, ResearchDocument.project_id == project_id,
            ResearchDocument.processing_token == token,
        ).with_for_update())
        if document is None:
            return
        document.processing_started_at = None
        document.processing_token = None
        if error:
            document.status = "failed"
            document.error_code = error
        else:
            db.execute(delete(ResearchChunk).where(
                ResearchChunk.project_id == project_id, ResearchChunk.document_id == document_id,
            ))
            db.add_all([
                ResearchChunk(project_id=project_id, document_id=document_id,
                              position=index, page=page, content=content, embedding=vector)
                for index, (page, content, vector) in enumerate(chunks)
            ])
            document.title = extracted["title"] or document.filename
            document.author = extracted["author"] or None
            document.page_count = len(extracted["pages"])
            document.chunk_count = len(chunks)
            document.embedding_model = config.research_embedding_model
            document.embedding_dimensions = config.research_embedding_dimensions
            document.status = "ready"
        db.commit()


async def process_document(bind, project_id: UUID, document_id: UUID, config: Settings,
                           embedder: Embedder | None, slots: asyncio.Semaphore):
    async with slots:
        claimed = await run_in_threadpool(claim, bind, document_id, project_id)
        if not claimed:
            return
        token, filename = claimed
        try:
            async with asyncio.timeout(PROCESSING_SECONDS):
                path = document_path(config.research_storage_dir, project_id, document_id)
                extracted = await run_in_threadpool(
                    read_pdf, path if path.is_file() else staged_path(path),
                )
                chunks = chunk_pages(extracted["pages"], config.research_chunk_chars, config.research_chunk_overlap)
                if len(chunks) > 160:
                    raise PdfFailure("chunk_limit")
                if embedder is None:
                    raise EmbeddingFailure("embedding_unavailable")
                indexed = []
                title = extracted["title"] or filename
                for start in range(0, len(chunks), 8):
                    batch = chunks[start:start + 8]
                    vectors = await embedder.embed_many([
                        passage_input(title, content) for _, content in batch
                    ])
                    if len(vectors) != len(batch):
                        raise EmbeddingFailure("invalid_embedding")
                    for (page, content), vector in zip(batch, vectors, strict=True):
                        indexed.append((page, content, validate_vector(vector, config.research_embedding_dimensions)))
                await run_in_threadpool(finish, bind, document_id, project_id, token, config, extracted, indexed)
                return
        except (PdfFailure, EmbeddingFailure) as exc:
            error = str(exc)
        except TimeoutError:
            error = "processing_timeout"
        except Exception:
            error = "processing_failed"
        try:
            await run_in_threadpool(finish, bind, document_id, project_id, token, config, error=error)
        except Exception:
            # A database outage leaves the claim eligible for retry after the lease.
            return
