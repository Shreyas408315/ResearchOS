import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.router import router
from app.core.access_logging import GatewayAccessFilter
from app.core.config import settings
from app.core.dependencies import DB
from app.services.ai.gateway import Gateway
from app.services.ai.providers.gemini import GeminiProvider

logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(app: FastAPI):
    config = settings()
    provider = None
    if (
        config.ai_gateway_enabled
        and config.gemini_api_key
        and any(primary for primary, _ in config.gemini_models.values())
    ):
        try:
            provider = GeminiProvider(config.gemini_api_key.get_secret_value())
        except Exception:
            logger.error("ai_provider_init_failed code=provider_unavailable")
    app.state.ai_gateway = Gateway(config, provider)
    app.state.research_slots = asyncio.Semaphore(2)
    app.state.research_query_slots = asyncio.Semaphore(4)
    access = logging.getLogger("uvicorn.access")
    scrub_gateway_query = GatewayAccessFilter()
    access.addFilter(scrub_gateway_query)
    try:
        yield
    finally:
        access.removeFilter(scrub_gateway_query)
        if provider is not None:
            try:
                await provider.aclose()
            except Exception:
                logger.error("ai_provider_close_failed")


app = FastAPI(
    title="ResearchOS API",
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
    lifespan=lifespan,
)
app.include_router(router)


@app.middleware("http")
async def response_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(RequestValidationError)
async def invalid_input(_request: Request, exc: RequestValidationError):
    # FastAPI's default validation detail can echo user input, including passwords.
    return JSONResponse(
        status_code=422,
        content={
            "detail": [
                {"loc": list(error["loc"]), "msg": error["msg"], "type": error["type"]}
                for error in exc.errors()
            ]
        },
    )


class Health(BaseModel):
    status: str


@app.get("/health", response_model=Health, tags=["System"])
@app.get("/api/v1/health", response_model=Health, tags=["System"])
def health(db: DB):
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.warning("Database readiness check failed")
        raise HTTPException(503, "Database unavailable.") from None
    return Health(status="ok")
