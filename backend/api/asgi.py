"""ASGI entry point for a hosted deployment.

    uvicorn api.asgi:app --host 0.0.0.0 --port $PORT

Everything is read from the environment so the same image works locally and on
a host: INPUT_DIR, OUTPUT_DIR, DB_PATH and ALLOWED_ORIGINS.
"""

import os
from pathlib import Path

from .server import create_app


def _origins():
    raw = (os.environ.get("ALLOWED_ORIGINS") or "").strip()
    if not raw:
        return None  # fall back to the local review-page origins
    if raw == "*":
        return ["*"]
    return [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]


app = create_app(
    Path(os.environ.get("OUTPUT_DIR", "output")),
    Path(os.environ.get("INPUT_DIR", "data")),
    Path(os.environ.get("DB_PATH", "var/review.db")),
    allow_origins=_origins(),
)
