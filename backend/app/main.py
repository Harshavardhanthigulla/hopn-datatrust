"""HOPn DataTrust API: uploads are read into memory, analysed and discarded.

Every endpoint except /health, sign-in and the two invite-link calls needs a signed-in user,
and each one checks the permission of that user's role on the server (see auth.py). Rule sets and the results
of checks (without the uploaded file) are stored in the database (see db.py, rule_api.py).
"""

import asyncio
import logging
import os
from threading import Lock
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from . import db
from .auth import Account, authenticate, current_account, end_sessions, ensure_admin, issue_token, require
from .domain_packs import PACK_IDS, load_packs, sample_path
from .quality import MAX_BYTES, QualityError, analyse
from .rule_api import router as rule_router
from .rules import RuleSet
from .users_api import router as users_router
from .views import filter_for_focus

SAMPLE_PATH = Path(__file__).with_name("sample.csv")
NO_STORE = {"Cache-Control": "no-store"}
TOO_LARGE = "The file is larger than 5 MB. Please upload a smaller file."
TOO_SLOW = "The upload took too long. Please check your connection and try again."
UPLOAD_TIMEOUT_SECONDS = 60
MAX_RULE_SETS = 5
MAX_JSON_BYTES = 64 * 1024  # login and other small JSON requests; uploads have their own 5 MB stream limit
MAX_RULE_SET_BODY_BYTES = 1024 * 1024  # rule set writes and imports (pretty-printed JSON); stored sets max 512 KB
STREAMED_PATHS = {"/api/check"}  # these enforce their own limit while reading
DATABASE_DOWN = "The database is not available right now. Please try again in a moment."

log = logging.getLogger("hopn")
analysis_lock = Lock()

class BodyLimit:
    """Refuse oversized request bodies before an endpoint reads them into memory.

    JSON endpoints (like /api/login) parse the whole body first, so without this a 100 MB
    request would be buffered before validation. The Content-Length header is checked first;
    bodies sent without one (chunked) are counted as they arrive.
    """

    def __init__(self, app, limit: int = MAX_JSON_BYTES, exempt: set[str] = STREAMED_PATHS,
                 larger: dict[str, int] | None = None):
        self.app, self.limit, self.exempt = app, limit, exempt
        self.larger = {"/api/rule-sets": MAX_RULE_SET_BODY_BYTES} if larger is None else larger

    def limit_for(self, path: str) -> int:
        """Rule sets can hold long lists of allowed values, so their writes get a larger (still bounded) limit."""
        return next((size for prefix, size in self.larger.items() if path.startswith(prefix)), self.limit)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] in self.exempt:
            return await self.app(scope, receive, send)
        limit = self.limit_for(scope["path"])
        length = dict(scope["headers"]).get(b"content-length", b"")
        if length.isdigit() and int(length) > limit:
            return await self.refuse(send)
        received, too_large, refused = 0, False, False

        async def counted_receive():
            # Past the limit, stop handing over the body: the endpoint sees a disconnect.
            nonlocal received, too_large
            if too_large:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    too_large = True
                    return {"type": "http.disconnect"}
            return message

        async def guarded_send(message):
            # FastAPI turns the cut-off body into its own 400; answer with the real reason instead.
            nonlocal refused
            if not too_large:
                return await send(message)
            if message["type"] == "http.response.start" and not refused:
                refused = True
                await self.refuse(send)

        try:
            await self.app(scope, counted_receive, guarded_send)
        except Exception:
            if not too_large:
                raise
        if too_large and not refused:
            await self.refuse(send)

    @staticmethod
    async def refuse(send):
        body = b'{"detail":"The request is too large."}'
        await send({"type": "http.response.start", "status": 413, "headers": [
            (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
            (b"cache-control", b"no-store")]})
        await send({"type": "http.response.body", "body": body})


app = FastAPI(title="HOPn DataTrust API", version="0.7.0")
# Innermost, so CORS headers are still added to a 413 and the browser can show the message.
app.add_middleware(BodyLimit)
origins = [origin.strip().rstrip("/") for origin in os.getenv(
    "ALLOWED_ORIGINS", "http://localhost:3000"
).split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)
# Results include every row and the cleaned file, so compress large responses.
app.add_middleware(GZipMiddleware, minimum_size=1000)

load_packs()  # validate the built-in packs at startup, so a broken pack stops the deploy, not a check
db.init()     # create tables, seed roles, packs and the Organisation set, drop runs older than 7 days
ensure_admin()  # the ADMIN_EMAIL account; on Render the API refuses to start without it
app.include_router(rule_router)
app.include_router(users_router)


@app.exception_handler(QualityError)
async def quality_error(_: Request, exc: QualityError) -> JSONResponse:
    """Return the visitor-facing message as JSON so the page can show it as-is."""
    return JSONResponse({"detail": exc.message}, status_code=exc.status, headers=NO_STORE)


@app.exception_handler(db.StoreError)
async def store_error(_: Request, exc: db.StoreError) -> JSONResponse:
    return JSONResponse({"detail": exc.message}, status_code=exc.status, headers=NO_STORE)


@app.exception_handler(SQLAlchemyError)
async def database_error(_: Request, exc: SQLAlchemyError) -> JSONResponse:
    """Never pass the driver's message on: it can contain the database host or query values."""
    log.error("Database error: %s", type(exc).__name__)
    if isinstance(exc, IntegrityError):  # two writes raced for the same id
        return JSONResponse({"detail": "That id is already in use."}, status_code=409, headers=NO_STORE)
    return JSONResponse({"detail": DATABASE_DOWN}, status_code=503, headers={**NO_STORE, "Retry-After": "5"})


@app.get("/health")
@app.head("/health", include_in_schema=False)  # same handler; listed once in the API docs
async def health(response: Response) -> dict[str, str]:
    """Avoid caching so callers check the running process, not an old response.

    HEAD is accepted because many uptime monitors use it by default. No sign-in needed.
    It is async on purpose: it runs on the event loop, so it still answers when every
    worker thread is busy (for example waiting logins), and monitors do not see a false outage.
    """
    response.headers["Cache-Control"] = "no-store"
    return {"status": "ok"}


class Login(BaseModel):
    email: str = Field(min_length=1, max_length=db.EMAIL_LENGTH)
    password: str = Field(min_length=1, max_length=256)  # bounded so a huge body cannot slow hashing


@app.post("/api/login")
def login(credentials: Login, response: Response) -> dict:
    """Exchange an email and password for a signed token (sync: hashing runs in a worker thread)."""
    account = authenticate(credentials.email, credentials.password)
    token, expires_in = issue_token(account)
    response.headers["Cache-Control"] = "no-store"  # tokens must never be cached (RFC 6749)
    return {"access_token": token, "token_type": "bearer", "expires_in": expires_in, "user": account.public()}


@app.get("/api/me")
def me(response: Response, account: Account = Depends(current_account)) -> dict:
    """Who is signed in, with their role, focus and permissions (the interface uses this to show options)."""
    response.headers["Cache-Control"] = "no-store"
    return account.public()


@app.post("/api/logout", status_code=204)
def logout(account: Account = Depends(current_account)) -> Response:
    """End every session of the signed-in user, so a copied token stops working too."""
    end_sessions(account.id)
    return Response(status_code=204, headers=NO_STORE)


def selected_rule_sets(rule_sets: str) -> list[RuleSet]:
    """Turn ?rule_sets=supplier,organisation into stored rule sets, refusing unknown, inactive or too many."""
    ids = list(dict.fromkeys(i.strip() for i in rule_sets.split(",") if i.strip()))
    if len(ids) > MAX_RULE_SETS:
        raise QualityError(f"Choose at most {MAX_RULE_SETS} rule sets.")
    if not ids:
        return []
    stored = {rs.id: rs for rs in db.list_rule_sets()}
    unknown = [i for i in ids if i not in stored]
    if unknown:
        raise QualityError(f"Unknown rule set: {', '.join(unknown)}. Available: {', '.join(stored)}.")
    inactive = [stored[i].name for i in ids if not stored[i].active]
    if inactive:
        raise QualityError(f"Not active: {', '.join(inactive)}. An Admin can activate it, or choose another rule set.")
    return [stored[i] for i in ids]


def record_run(result: dict, account: Account) -> dict:
    """Save the run for the organisation's history; a database problem never costs the visitor their result."""
    try:
        return {"saved": True, **db.save_run(result, account.email)}
    except SQLAlchemyError as exc:
        log.error("Could not save a run: %s", type(exc).__name__)
        return {"saved": False, "message": "This result could not be saved to the history; it is shown only now."}


@app.post("/api/check")
async def check(
    request: Request,
    account: Annotated[Account, Depends(require("run_checks"))],
    rule_sets: Annotated[str, Query(max_length=200, description="Comma-separated rule set ids, e.g. supplier")] = "",
) -> JSONResponse:
    """Analyse a CSV sent as the raw request body, with Base rules plus the chosen rule sets.

    Sign-in, permission and rule set choice are checked before the single analysis slot is
    taken, so an unauthorised or invalid request never blocks a real one. The body is read
    in chunks and rejected as soon as it passes 5 MB, and reading has a time limit, because
    it happens while holding the slot. Raw bytes (not multipart) avoid temporary files on
    disk, and nothing about the content is logged or cached. The result is limited to the
    caller's focus (General findings are always shown). The run is saved for 7 days without
    the cleaned file, so Viewers can open it from the history.
    """
    chosen = await run_in_threadpool(selected_rule_sets, rule_sets)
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
        result = await run_in_threadpool(analyse, bytes(body), chosen)
        run = await run_in_threadpool(record_run, result, account)
        return JSONResponse({**filter_for_focus(result, account.focus), "run": run}, headers=NO_STORE)
    except QualityError:
        raise
    except Exception as exc:
        # Log only the error type: exception messages can contain values from the file.
        log.error("Unexpected %s while analysing an upload", type(exc).__name__)
        raise QualityError("Something went wrong while analysing the file. Please check it is a valid CSV.", 500)
    finally:
        analysis_lock.release()


@app.get("/api/sample.csv")
def sample(_: Account = Depends(current_account)) -> FileResponse:
    """The Phase 1 synthetic sample (Base rules), so visitors can try the demo without their own data."""
    return FileResponse(SAMPLE_PATH, media_type="text/csv", filename="hopn-sample.csv")


@app.get("/api/samples/{pack_id}.csv")
def pack_sample(pack_id: str, _: Account = Depends(current_account)) -> FileResponse:
    """The synthetic sample for a domain pack, with problems planted for that pack's rules."""
    if pack_id not in PACK_IDS:
        raise HTTPException(404, f"No sample for '{pack_id}'. Available: {', '.join(PACK_IDS)}.")
    return FileResponse(sample_path(pack_id), media_type="text/csv", filename=f"hopn-{pack_id}-sample.csv")
