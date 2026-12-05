"""Private Cloud Run entry point for ECHO's synthetic Replay benchmark."""

import os

from fastapi import FastAPI

from .models import ReplayMetrics
from .replay import run_replay

if os.environ.get("ECHO_CLOUD_REPLAY") != "synthetic-only":
    raise RuntimeError("Explicit synthetic-only configuration is required")

app = FastAPI(title="ECHO Synthetic Replay", docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/", response_model=ReplayMetrics)
def replay() -> ReplayMetrics:
    return run_replay()
