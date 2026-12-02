import asyncio
import json
import logging
from math import ceil
from time import monotonic
from typing import Annotated
from uuid import UUID, uuid4

from app.core.config import settings
from app.core.dependencies import DB, CurrentUser
from app.repositories import ai_usage, projects
from app.schemas.ai import (
    ErrorDetail,
    ErrorResponse,
    GenerateRequest,
    GenerateResponse,
    ModelMetadata,
)
from app.services.ai.errors import AIError, Fault
from app.services.ai.gateway import Gateway
from app.services.ai.usage import RequestUsage
from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect

logger = logging.getLogger("uvicorn.error.researchos.ai")


class AIRoute(APIRoute):
    def get_route_handler(self):
        dispatch = super().get_route_handler()

        async def handle(request: Request):
            request.state.ai_request_id = uuid4()
            request.state.ai_started = monotonic()
            try:
                config = settings()
                body = bytearray()
                async with asyncio.timeout(config.ai_total_timeout_seconds):
                    async for chunk in request.stream():
                        if len(body) + len(chunk) > config.ai_max_body_bytes:
                            raise AIError(Fault.BODY_TOO_LARGE)
                        body.extend(chunk)

                delivered = False

                async def receive():
                    nonlocal delivered
                    if delivered:
                        return await request.receive()
                    delivered = True
                    return {
                        "type": "http.request",
                        "body": bytes(body),
                        "more_body": False,
                    }

                return await dispatch(Request(request.scope, receive))
            except AIError as error:
                return error_response(request, error.fault, error.retry_after)
            except (RequestValidationError, ClientDisconnect):
                return error_response(request, Fault.INVALID)
            except HTTPException as error:
                fault = {401: Fault.SIGN_IN, 404: Fault.NOT_FOUND}.get(
                    error.status_code, Fault.UNAVAILABLE
                )
                return error_response(request, fault)
            except TimeoutError:
                return error_response(request, Fault.DEADLINE)
            except Exception:
                logger.error(
                    "ai_request_failed request_id=%s code=usage_unavailable",
                    request.state.ai_request_id,
                )
                return error_response(request, Fault.STORAGE)

        return handle


def error_response(
    request: Request, fault: Fault, retry_after: float | None = None
) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if fault is Fault.SIGN_IN else {}
    if retry_after is not None and fault is Fault.RATE_LIMIT:
        headers["Retry-After"] = str(ceil(retry_after))
    error = ErrorResponse(
        request_id=request.state.ai_request_id,
        error=ErrorDetail(code=fault.code, message=fault.message),
    )
    return JSONResponse(
        status_code=fault.status, content=error.model_dump(mode="json"), headers=headers
    )


def get_gateway(request: Request) -> Gateway:
    return request.app.state.ai_gateway


def project_metadata(
    db: Session, owner: UUID, data: GenerateRequest
) -> dict[str, str] | None:
    if data.project_id is None:
        return None
    try:
        project = projects.get_owned(db, owner, data.project_id)
        return (
            {"name": project.name, "description": project.description}
            if data.include_project_context
            else None
        )
    except HTTPException:
        raise AIError(Fault.NOT_FOUND) from None
    finally:
        db.rollback()


router = APIRouter(prefix="/ai", tags=["AI"], route_class=AIRoute)


@router.post(
    "/generate",
    response_model=GenerateResponse,
    responses={
        status: {"model": ErrorResponse} for status in {fault.status for fault in Fault}
    },
)
async def generate(
    data: GenerateRequest,
    request: Request,
    user: CurrentUser,
    db: DB,
    gateway: Annotated[Gateway, Depends(get_gateway)],
) -> GenerateResponse:
    config = gateway.settings
    tier, models = gateway.router.route(data.task)
    audit = RequestUsage(
        request.state.ai_request_id,
        user.id,
        data.task,
        tier,
        request.state.ai_started,
        primary_model=models[0].model_id if models else None,
    )
    admitted = await run_in_threadpool(
        ai_usage.reserve, db, audit, config.ai_daily_request_limit_per_user
    )
    fault = None
    try:
        if not admitted:
            raise AIError(Fault.QUOTA)
        if len(data.input) > config.ai_max_input_chars:
            raise AIError(Fault.INPUT_TOO_LARGE)
        context = await run_in_threadpool(project_metadata, db, audit.user_id, data)
        output = await gateway.generate(audit, data.input, context)
    except AIError as error:
        fault = error.fault
        raise
    except asyncio.CancelledError:
        fault = Fault.AMBIGUOUS if audit.attempts else Fault.DEADLINE
        raise
    except Exception:
        fault = Fault.STORAGE
        raise AIError(fault) from None
    finally:
        audit.complete(fault, config.ai_pricing_revision)
        latency = audit.latency_ms()
        await run_in_threadpool(ai_usage.finish, db, audit, latency)
        logger.info(
            "ai_request %s",
            json.dumps(
                {
                    "request_id": str(audit.request_id),
                    "user_id": str(audit.user_id),
                    "task": audit.task,
                    "model": tier,
                    "provider": "gemini" if audit.attempts else None,
                    "outcome": audit.outcome,
                    "error": fault.code if fault else None,
                    "attempts": audit.attempts,
                    "retries": audit.retries,
                    "fallback": audit.fallback_model is not None,
                    "latency_ms": latency,
                    "usage": audit.tokens.model_dump(),
                    "estimated_cost": audit.cost.model_dump(mode="json"),
                },
                separators=(",", ":"),
            ),
        )
    return GenerateResponse(
        request_id=audit.request_id,
        output=output,
        model=tier,
        model_metadata=ModelMetadata(fallback_used=audit.fallback_model is not None),
        latency_ms=latency,
        usage=audit.tokens,
        estimated_cost=audit.cost,
    )
