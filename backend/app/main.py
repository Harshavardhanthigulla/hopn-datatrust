"""Small stateless API: uploads are read into memory, analysed and discarded."""

import logging
import os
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

log = logging.getLogger("hopn")

app = FastAPI(title="HOPn DataTrust API", version="0.2.0")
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


@app.get("/health")
def health(response: Response) -> dict[str, str]:
    """Avoid caching so callers check the running process, not an old response."""
    response.headers["Cache-Control"] = "no-store"
    return {"status": "ok"}


@app.post("/api/check")
async def check(request: Request) -> JSONResponse:
    """Analyse a CSV sent as the raw request body.

    The body is read in chunks and rejected as soon as it passes 5 MB, so an oversized
    upload is never fully buffered. Raw bytes (not multipart) avoid temporary files on
    disk, and nothing about the content is logged or cached.
    """
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > MAX_BYTES:
        raise QualityError(TOO_LARGE, 413)
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_BYTES:
            raise QualityError(TOO_LARGE, 413)
    try:
        result = await run_in_threadpool(analyse, bytes(body))
    except QualityError:
        raise
    except Exception as exc:
        # Log only the error type: exception messages can contain values from the file.
        log.error("Unexpected %s while analysing an upload", type(exc).__name__)
        raise QualityError("Something went wrong while analysing the file. Please check it is a valid CSV.", 500)
    return JSONResponse(result, headers=NO_STORE)


@app.get("/api/sample.csv")
def sample() -> FileResponse:
    """The synthetic sample file, so visitors can try the demo without their own data."""
    return FileResponse(SAMPLE_PATH, media_type="text/csv", filename="hopn-sample.csv")
