import asyncio
import hashlib
import logging
from urllib.parse import unquote
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.endpoints import ai
from app.core.config import settings
from app.core.dependencies import CurrentUser, DB
from app.models import Project, ResearchChunk, ResearchDocument
from app.repositories import projects, research
from app.schemas.ai import GenerateRequest
from app.schemas.research import Answer, DocumentRead, Question, Source
from app.services.ai.catalog import Task
from app.services.ai.errors import AIError, Fault
from app.services.ai.providers.gemini import GeminiProvider
from app.services.research_embeddings import Embedder, EmbeddingFailure, GeminiEmbedder, question_input, validate_vector
from app.services.research_grounding import InvalidGrounding, build_prompt, insufficient, validate_answer
from app.services.research_pdf import clean_label
from app.services.research_processing import process_document, retry_allowed
from app.services.research_storage import (
    document_path, remove_pdf, restore_staged_pdf, save_pdf, stage_removal,
)

router = APIRouter(prefix="/projects/{project_id}", tags=["Research"])
questions = APIRouter(route_class=ai.AIRoute)
logger = logging.getLogger("uvicorn.error.researchos.research")


def get_embedder(request: Request):
    provider = request.app.state.ai_gateway.provider
    if isinstance(provider, GeminiProvider):
        return GeminiEmbedder(provider.aio.models, settings())
    return None


def display(document):
    outdated = index_outdated(document)
    payload = {name: getattr(document, name) for name in DocumentRead.model_fields if name != "can_retry"}
    if outdated:
        payload["error_code"] = "index_outdated"
    return DocumentRead(**payload, can_retry=outdated or retry_allowed(document))


def index_outdated(document):
    config = settings()
    return document.status == "ready" and (
        document.embedding_model != config.research_embedding_model
        or document.embedding_dimensions != config.research_embedding_dimensions
    )


def schedule(tasks, request, db, project_id, document_id, embedder):
    tasks.add_task(
        process_document, db.get_bind(), project_id, document_id, settings(),
        embedder, request.app.state.research_slots,
    )


def persist_upload(db, owner, project_id, filename, content, config):
    projects.get_owned(db, owner, project_id, for_update=True)
    digest = hashlib.sha256(content).hexdigest()
    duplicate = db.scalar(research.documents(owner, project_id).where(ResearchDocument.sha256 == digest))
    if duplicate:
        return display(duplicate), False
    count = db.scalar(select(func.count()).select_from(ResearchDocument).where(ResearchDocument.project_id == project_id))
    if count >= 100:
        raise HTTPException(409, "This project has reached its 100-document limit.")
    document = ResearchDocument(
        id=uuid4(), project_id=project_id, filename=filename, title=filename,
        size_bytes=len(content), sha256=digest,
    )
    db.add(document)
    db.flush()
    path = document_path(config.research_storage_dir, project_id, document.id)
    try:
        save_pdf(path, content)
    except FileExistsError:
        db.rollback()
        raise HTTPException(503, "The document could not be stored.") from None
    except OSError:
        db.rollback()
        try:
            remove_pdf(path)
        except OSError:
            pass
        raise HTTPException(503, "The document could not be stored.") from None
    payload = display(document)
    db.commit()
    return payload, True


@router.get("/documents", response_model=list[DocumentRead])
def list_documents(project_id: UUID, user: CurrentUser, db: DB):
    projects.get_owned(db, user.id, project_id)
    return [
        display(row) for row in db.scalars(research.documents(user.id, project_id)
            .order_by(ResearchDocument.created_at.desc(), ResearchDocument.id))
    ]


@router.post("/documents", response_model=DocumentRead, status_code=201)
async def upload_document(
    project_id: UUID, user: CurrentUser, db: DB, request: Request, response: Response,
    tasks: BackgroundTasks, embedder: Embedder | None = Depends(get_embedder),
):
    owner = user.id
    config = settings()
    await run_in_threadpool(projects.get_owned, db, owner, project_id)
    await run_in_threadpool(db.rollback)
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "application/pdf":
        raise HTTPException(415, "Upload a PDF document.")
    length = request.headers.get("content-length", "")
    if length.isdecimal() and (len(length) > 10 or int(length) > config.research_max_upload_bytes):
        raise HTTPException(413, "This PDF exceeds the upload size limit.")
    filename = clean_label(unquote(request.headers.get("x-document-name", "Document.pdf"))
                           .replace("\\", "/").rsplit("/", 1)[-1]) or "Document.pdf"
    content = bytearray()
    try:
        async with asyncio.timeout(30):
            async for block in request.stream():
                if len(content) + len(block) > config.research_max_upload_bytes:
                    raise HTTPException(413, "This PDF exceeds the upload size limit.")
                content.extend(block)
    except TimeoutError:
        raise HTTPException(408, "The PDF upload timed out.") from None
    if not content.startswith(b"%PDF-") or b"%%EOF" not in content[-2048:]:
        raise HTTPException(422, "This file does not have a valid PDF structure.")
    payload, created = await run_in_threadpool(persist_upload, db, owner, project_id, filename, content, config)
    if created:
        schedule(tasks, request, db, project_id, payload.id, embedder)
    else:
        response.status_code = 200
    return payload


@router.get("/documents/{document_id}", response_model=DocumentRead)
def document_status(project_id: UUID, document_id: UUID, user: CurrentUser, db: DB):
    return display(research.owned_document(db, user.id, project_id, document_id))


@router.post("/documents/{document_id}/retry", response_model=DocumentRead, status_code=202)
def retry_document(
    project_id: UUID, document_id: UUID, user: CurrentUser, db: DB, request: Request,
    tasks: BackgroundTasks, embedder: Embedder | None = Depends(get_embedder),
):
    document = research.owned_document(db, user.id, project_id, document_id, lock=True)
    if not (retry_allowed(document) or index_outdated(document)):
        raise HTTPException(409, "This document is not eligible for processing again.")
    document.status = "queued"
    document.error_code = None
    document.processing_started_at = None
    document.processing_token = None
    db.flush()
    result = display(document)
    db.commit()
    schedule(tasks, request, db, project_id, document_id, embedder)
    return result


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(project_id: UUID, document_id: UUID, user: CurrentUser, db: DB):
    document = research.owned_document(db, user.id, project_id, document_id, lock=True)
    path = document_path(settings().research_storage_dir, project_id, document_id)
    try:
        stage_removal(path)
    except OSError:
        raise HTTPException(503, "The document could not be deleted. Try again.") from None
    try:
        db.delete(document)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        try:
            restore_staged_pdf(path)
        except OSError:
            logger.warning("research_pdf_restore_failed")
        raise HTTPException(503, "The document could not be deleted. Try again.") from None
    try:
        remove_pdf(path)
    except OSError:
        logger.warning("research_pdf_cleanup_failed")
    return Response(status_code=204)


@router.get("/documents/{document_id}/sources/{chunk_id}", response_model=Source)
def source(project_id: UUID, document_id: UUID, chunk_id: UUID, user: CurrentUser, db: DB):
    document = research.owned_document(db, user.id, project_id, document_id)
    chunk = db.scalar(select(ResearchChunk).where(
        ResearchChunk.project_id == project_id, ResearchChunk.document_id == document_id,
        ResearchChunk.id == chunk_id,
    ))
    if document.status != "ready" or not chunk:
        raise HTTPException(404, "Source passage not found.")
    return Source(document_id=document_id, title=document.title, chunk_id=chunk.id,
                  page=chunk.page, excerpt=chunk.content)


@questions.post("/research/ask", response_model=Answer)
async def ask(
    project_id: UUID, data: Question, user: CurrentUser, db: DB, request: Request,
    gateway=Depends(ai.get_gateway), embedder: Embedder | None = Depends(get_embedder),
):
    owner = user.id
    config = settings()
    await run_in_threadpool(projects.get_owned, db, owner, project_id)
    indexed = await run_in_threadpool(db.scalar, research.documents(owner, project_id)
                                     .where(research.current_index(config)).limit(1))
    await run_in_threadpool(db.rollback)
    if indexed is None:
        return insufficient("no_indexed_documents")
    if embedder is None:
        raise AIError(Fault.UNAVAILABLE)
    slots = request.app.state.research_query_slots
    if slots.locked():
        raise AIError(Fault.BUSY)
    try:
        async with slots:
            result = await embedder.embed_many([question_input(data.question)])
        if len(result) != 1:
            raise EmbeddingFailure("invalid_embedding")
        vector = validate_vector(result[0], config.research_embedding_dimensions)
    except EmbeddingFailure:
        raise AIError(Fault.UNAVAILABLE) from None
    passages = await run_in_threadpool(research.retrieve, db, owner, project_id, vector, config)
    await run_in_threadpool(db.rollback)
    if not passages:
        return insufficient("no_relevant_passages")
    _, models = gateway.router.route(Task.ANALYZE)
    if not models:
        raise AIError(Fault.UNAVAILABLE)
    prompt, evidence = build_prompt(data.question, passages, models[0].max_input_chars)
    if not evidence:
        raise AIError(Fault.INPUT_TOO_LARGE)
    await run_in_threadpool(db.refresh, user)
    generated = await ai.generate(
        GenerateRequest(task=Task.ANALYZE, input=prompt, project_id=project_id),
        request, user, db, gateway,
    )
    try:
        result = validate_answer(generated.output, evidence)
    except InvalidGrounding:
        raise AIError(Fault.UPSTREAM) from None
    if result.citations:
        current = await run_in_threadpool(db.scalars, select(ResearchChunk.id)
            .join(ResearchDocument, ResearchDocument.id == ResearchChunk.document_id)
            .join(Project, ResearchDocument.project_id == Project.id)
            .where(ResearchChunk.id.in_([item.chunk_id for item in result.citations]),
                   ResearchChunk.project_id == project_id, Project.owner_id == owner,
                   research.current_index(config)))
        if set(current) != {item.chunk_id for item in result.citations}:
            return insufficient("evidence_changed")
    return result


router.include_router(questions)
