"""Small stateless API; data-quality endpoints will follow in the next step."""

import os

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="HOPn DataTrust API", version="0.1.0")
origins = [origin.strip().rstrip("/") for origin in os.getenv(
    "ALLOWED_ORIGINS", "http://localhost:3000"
).split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.get("/health")
def health(response: Response) -> dict[str, str]:
    """Avoid caching so callers check the running process, not an old response."""
    response.headers["Cache-Control"] = "no-store"
    return {"status": "ok"}
