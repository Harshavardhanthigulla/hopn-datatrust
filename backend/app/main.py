"""Small stateless API: uploads are read into memory, analysed and discarded."""

import asyncio
import logging
import os
from threading import Lock
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse

from .quality import MAX_BYTES, QualityError, analyse

SAMPLE_PATH = Path(__file__).with_name("sample.csv")
NO_STORE = {"Cache-Control": "no-store"}
TOO_LARGE = "The file is larger than 5 MB. Please upload a smaller file."
TOO_SLOW = "The upload took too long. Please check your connection and try again."
UPLOAD_TIMEOUT_SECONDS = 60

log = logging.getLogger("hopn")
analysis_lock = Lock()

app = FastAPI(title="HOPn DataTrust API", version="0.3.0")
origins = [origin.strip().rstrip("/") for origin in os.getenv(
    "ALLOWED_ORIGINS", "http://localhost:3000"
).split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
# Results include every row and the cleaned file, so compress large responses.
app.add_middleware(GZipMiddleware, minimum_size=1000)


@app.exception_handler(QualityError)
async def quality_error(_: Request, exc: QualityError) -> JSONResponse:
    """Return the visitor-facing message as JSON so the page can show it as-is."""
    return JSONResponse({"detail": exc.message}, status_code=exc.status, headers=NO_STORE)


@app.api_route("/health", methods=["GET", "HEAD"])
def health(response: Response) -> dict[str, str]:
    """Avoid caching so callers check the running process, not an old response.

    HEAD is accepted because many uptime monitors use it by default.
    """
    response.headers["Cache-Control"] = "no-store"
    return {"status": "ok"}


@app.post("/api/check")
async def check(request: Request) -> JSONResponse:
    """Analyse a CSV sent as the raw request body.

    The body is read in chunks and rejected as soon as it passes 5 MB, so an oversized
    upload is never fully buffered. Reading has a time limit because it happens while
    holding the single analysis slot: a stalled upload must not block everyone else.
    Raw bytes (not multipart) avoid temporary files on disk, and nothing about the
    content is logged or cached.
    """
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > MAX_BYTES:
        raise QualityError(TOO_LARGE, 413)
    if not analysis_lock.acquire(blocking=False):
        return JSONResponse({"detail": "The checker is busy. Please retry in a few seconds."},
                            status_code=503, headers={**NO_STORE, "Retry-After": "3"})
    try:
        body = bytearray()
        try:
            async with asyncio.timeout(UPLOAD_TIMEOUT_SECONDS):
                async for chunk in request.stream():
                    if len(body) + len(chunk) > MAX_BYTES:
                        raise QualityError(TOO_LARGE, 413)
                    body.extend(chunk)
        except TimeoutError:
            raise QualityError(TOO_SLOW, 408)
        # Keep the slot occupied through processing and response serialization.
        result = await run_in_threadpool(analyse, bytes(body))
        return JSONResponse(result, headers=NO_STORE)
    except QualityError:
        raise
    except Exception as exc:
        # Log only the error type: exception messages can contain values from the file.
        log.error("Unexpected %s while analysing an upload", type(exc).__name__)
        raise QualityError("Something went wrong while analysing the file. Please check it is a valid CSV.", 500)
    finally:
        analysis_lock.release()


@app.get("/api/sample.csv")
def sample() -> FileResponse:
    """The synthetic sample file, so visitors can try the demo without their own data."""
    return FileResponse(SAMPLE_PATH, media_type="text/csv", filename="hopn-sample.csv")
