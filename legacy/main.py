"""
Legacy (Control Group A) FastAPI recommendation server.

Prereq:
  python data_prep.py

Run locally:
  uvicorn main:app --host 0.0.0.0 --port 10001 --reload

Run with Docker (from this folder):
  docker compose up --build
"""

from __future__ import annotations

import json
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

_DEFAULT_ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
ARTIFACTS_DIR = Path(os.getenv("ARTIFACTS_DIR", str(_DEFAULT_ARTIFACTS)))
TOP_POPULAR_PATH = ARTIFACTS_DIR / "top_popular.json"

_state: Dict[str, Any] = {"top_popular": []}


class ClickEvent(BaseModel):
    user_session: str = Field(..., min_length=1)
    product_id: int


class RecommendResponse(BaseModel):
    group: str
    recommendations: List[int]
    latency_ms: float


def load_top_popular() -> List[int]:
    if not TOP_POPULAR_PATH.exists():
        raise FileNotFoundError(
            f"Missing {TOP_POPULAR_PATH}. Run `python data_prep.py` first."
        )
    data = json.loads(TOP_POPULAR_PATH.read_text(encoding="utf-8"))
    return [int(x) for x in data]


@asynccontextmanager
async def lifespan(_: FastAPI):
    _state["top_popular"] = load_top_popular()
    yield


app = FastAPI(title="Legacy Recommendation Baseline", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    start = time.perf_counter()
    response: Response = await call_next(request)
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    response.headers["X-Process-Time-MS"] = f"{elapsed_ms:.3f}"
    return response


@app.post("/events/click")
def record_click(event: ClickEvent) -> Dict[str, Any]:
    """Accepted for A/B traffic parity; legacy ranking ignores session clicks."""
    return {
        "ok": True,
        "group": "control_legacy",
        "ignored_by_ranker": True,
        "user_session": event.user_session,
        "product_id": event.product_id,
    }


@app.get("/recommend/legacy", response_model=RecommendResponse)
def recommend_legacy() -> RecommendResponse:
    start = time.perf_counter()
    recs = list(_state["top_popular"])
    latency_ms = (time.perf_counter() - start) * 1000.0
    return RecommendResponse(
        group="control_legacy",
        recommendations=recs,
        latency_ms=round(latency_ms, 3),
    )


@app.get("/health")
def health() -> Dict[str, Any]:
    return {"status": "ok", "group": "control_legacy", "n_popular": len(_state["top_popular"])}
