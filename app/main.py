import asyncio
import json
import logging
import time
import traceback
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.config import Settings
from app.errors import AnalysisError
from app.schemas import AnalysisRequest, AnalysisResponse, ErrorResponse

logger = logging.getLogger("link_analysis")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    from app.services.analysis_service import AnalysisService

    settings = Settings()
    await asyncio.to_thread(Path("logs").mkdir, exist_ok=True)
    handler = RotatingFileHandler(
        "logs/app.log", maxBytes=2_000_000, backupCount=2, encoding="utf-8"
    )
    console = logging.StreamHandler()
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    logger.addHandler(console)
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(settings.fetch_timeout),
        trust_env=False,
        headers={"User-Agent": "Mozilla/5.0 (compatible; LinkAnalysis/1.0; website research)"},
    ) as client:
        app.state.service = AnalysisService(client, settings)
        yield
    logger.removeHandler(handler)
    logger.removeHandler(console)
    handler.close()


app = FastAPI(title="AI-Powered Website Link Analysis API", version="1.0.0", lifespan=lifespan)


def error_response(request: Request, code: str, message: str, status: int) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "success": False,
            "website": getattr(request.state, "website", None),
            "error": {"code": code, "message": message},
        },
    )


@app.middleware("http")
async def request_log(request: Request, call_next: Any) -> Any:
    request_id = str(uuid.uuid4())
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception as exc:
        response = await unexpected_error(request, exc)
    response.headers["X-Request-ID"] = request_id
    # Query strings and credentials are deliberately excluded from logs.
    logger.info(
        json.dumps(
            {
                "request_id": request_id,
                "path": request.url.path,
                "website_host": urlsplit(getattr(request.state, "website", "")).hostname,
                "status": response.status_code,
                "latency_ms": round((time.perf_counter() - start) * 1000),
                **getattr(request.state, "metrics", {}),
            }
        )
    )
    return response


@app.exception_handler(AnalysisError)
async def analysis_error(request: Request, exc: AnalysisError) -> JSONResponse:
    return error_response(request, exc.code, exc.message, exc.status)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    return error_response(
        request, "VALIDATION_ERROR", "Request body must contain a string URL.", 422
    )


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    return error_response(
        request,
        "HTTP_ERROR",
        "The requested resource or method is unavailable.",
        exc.status_code,
    )


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    # Do not log exception messages: third party errors can contain credentials.
    logger.error(
        json.dumps(
            {
                "event": "unexpected_error",
                "type": type(exc).__name__,
                "trace": [
                    {"file": frame.filename, "line": frame.lineno, "function": frame.name}
                    for frame in traceback.extract_tb(exc.__traceback__)
                ],
            }
        )
    )
    return error_response(request, "INTERNAL_ERROR", "An unexpected error occurred.", 500)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post(
    "/link-analysis",
    response_model=AnalysisResponse,
    responses={code: {"model": ErrorResponse} for code in (400, 413, 415, 422, 500, 502, 504)},
)
async def link_analysis(body: AnalysisRequest, request: Request) -> AnalysisResponse:
    from app.utils.validators import normalize_url

    request.state.website = normalize_url(body.url)
    result = await request.app.state.service.analyze(request.state.website)
    request.state.metrics = {
        "model": result.meta.model,
        "input_tokens": result.meta.input_tokens,
        "output_tokens": result.meta.output_tokens,
        "cached": result.meta.cached,
    }
    return result
