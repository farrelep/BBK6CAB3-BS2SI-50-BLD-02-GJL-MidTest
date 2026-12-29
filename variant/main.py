"""
Variant (Group B) FastAPI server: Two-Tower simulation + Redis session + FAISS-CPU.

Prereq:
  python data_prep.py
  Redis running locally (or via docker compose)

Run locally:
  uvicorn main:app --host 0.0.0.0 --port 10002 --reload

Run with Docker (from this folder):
  docker compose up --build
"""

from __future__ import annotations

import json
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

import faiss
import numpy as np
import redis
from fastapi import FastAPI, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

_DEFAULT_ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
ARTIFACTS_DIR = Path(os.getenv("ARTIFACTS_DIR", str(_DEFAULT_ARTIFACTS)))

REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_DB = int(os.getenv("REDIS_DB", "0"))
CLICK_CAP = 5
CLICK_TTL_SEC = 3600
TOP_K = 10

_state: Dict[str, Any] = {
    "index": None,
    "item_map": {},
    "reverse_map": {},
    "embeddings": None,
    "top_popular": [],
    "redis": None,
}


class ClickEvent(BaseModel):
    user_session: str = Field(..., min_length=1)
    product_id: int


class RecommendResponse(BaseModel):
    group: str
    fallback: bool = False
    recommendations: List[int]
    latency_ms: float


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def connect_redis() -> Optional[redis.Redis]:
    try:
        client = redis.Redis(
            host=REDIS_HOST,
            port=REDIS_PORT,
            db=REDIS_DB,
            decode_responses=True,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
        )
        client.ping()
        return client
    except Exception as exc:  # noqa: BLE001 — graceful degrade
        print(f"[warn] Redis unavailable ({exc}); click tracking will no-op / cold-start.")
        return None


def session_key(session_id: str) -> str:
    return f"session:{session_id}:clicks"


def push_click(session_id: str, product_id: int) -> bool:
    client: Optional[redis.Redis] = _state["redis"]
    if client is None:
        return False
    try:
        key = session_key(session_id)
        pipe = client.pipeline()
        pipe.lpush(key, str(product_id))
        pipe.ltrim(key, 0, CLICK_CAP - 1)
        pipe.expire(key, CLICK_TTL_SEC)
        pipe.execute()
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"[warn] Redis push failed: {exc}")
        return False


def fetch_recent_clicks(session_id: str) -> List[int]:
    client: Optional[redis.Redis] = _state["redis"]
    if client is None:
        return []
    try:
        raw = client.lrange(session_key(session_id), 0, CLICK_CAP - 1)
        return [int(x) for x in raw]
    except Exception as exc:  # noqa: BLE001
        print(f"[warn] Redis fetch failed: {exc}")
        return []


def user_tower_embedding(clicked_pids: List[int]) -> Optional[np.ndarray]:
    """Simulated user tower: mean of known item embeddings, L2-normalized."""
    embeddings: np.ndarray = _state["embeddings"]
    reverse_map: Dict[str, int] = _state["reverse_map"]
    vectors: List[np.ndarray] = []
    for pid in clicked_pids:
        idx = reverse_map.get(str(int(pid)))
        if idx is None:
            continue
        vectors.append(embeddings[idx])
    if not vectors:
        return None
    user_vec = np.mean(np.stack(vectors, axis=0), axis=0).astype(np.float32).reshape(1, -1)
    faiss.normalize_L2(user_vec)
    return user_vec


def faiss_recommend(user_vec: np.ndarray, k: int = TOP_K) -> List[int]:
    index: faiss.Index = _state["index"]
    item_map: Dict[str, int] = _state["item_map"]
    _, indices = index.search(user_vec, k)
    recs: List[int] = []
    for faiss_id in indices[0]:
        if int(faiss_id) < 0:
            continue
        pid = item_map.get(str(int(faiss_id)))
        if pid is not None:
            recs.append(int(pid))
    return recs


@asynccontextmanager
async def lifespan(_: FastAPI):
    required = [
        ARTIFACTS_DIR / "faiss_index.bin",
        ARTIFACTS_DIR / "item_map.json",
        ARTIFACTS_DIR / "reverse_item_map.json",
        ARTIFACTS_DIR / "embeddings.npy",
        ARTIFACTS_DIR / "top_popular.json",
    ]
    missing = [str(p) for p in required if not p.exists()]
    if missing:
        raise FileNotFoundError(
            "Missing artifacts. Run `python data_prep.py` first.\n" + "\n".join(missing)
        )

    _state["index"] = faiss.read_index(str(ARTIFACTS_DIR / "faiss_index.bin"))
    _state["item_map"] = {str(k): int(v) for k, v in _load_json(ARTIFACTS_DIR / "item_map.json").items()}
    _state["reverse_map"] = {
        str(k): int(v) for k, v in _load_json(ARTIFACTS_DIR / "reverse_item_map.json").items()
    }
    _state["embeddings"] = np.load(ARTIFACTS_DIR / "embeddings.npy")
    _state["top_popular"] = [int(x) for x in _load_json(ARTIFACTS_DIR / "top_popular.json")]
    _state["redis"] = connect_redis()
    yield


app = FastAPI(title="Variant Two-Tower Recommendation", lifespan=lifespan)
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
    stored = push_click(event.user_session, event.product_id)
    return {
        "ok": True,
        "group": "variant_two_tower",
        "stored_in_redis": stored,
        "user_session": event.user_session,
        "product_id": event.product_id,
    }


@app.get("/recommend/v2-two-tower", response_model=RecommendResponse)
def recommend_two_tower(
    session_id: str = Query(..., min_length=1, description="user_session id"),
) -> RecommendResponse:
    start = time.perf_counter()
    clicks = fetch_recent_clicks(session_id)

    if not clicks:
        latency_ms = (time.perf_counter() - start) * 1000.0
        return RecommendResponse(
            group="variant_two_tower",
            fallback=True,
            recommendations=list(_state["top_popular"]),
            latency_ms=round(latency_ms, 3),
        )

    user_vec = user_tower_embedding(clicks)
    if user_vec is None:
        latency_ms = (time.perf_counter() - start) * 1000.0
        return RecommendResponse(
            group="variant_two_tower",
            fallback=True,
            recommendations=list(_state["top_popular"]),
            latency_ms=round(latency_ms, 3),
        )

    recs = faiss_recommend(user_vec, TOP_K)
    latency_ms = (time.perf_counter() - start) * 1000.0
    return RecommendResponse(
        group="variant_two_tower",
        fallback=False,
        recommendations=recs,
        latency_ms=round(latency_ms, 3),
    )


@app.get("/health")
def health() -> Dict[str, Any]:
    redis_ok = False
    client: Optional[redis.Redis] = _state["redis"]
    if client is not None:
        try:
            redis_ok = bool(client.ping())
        except Exception:  # noqa: BLE001
            redis_ok = False
    index = _state["index"]
    return {
        "status": "ok",
        "group": "variant_two_tower",
        "redis": redis_ok,
        "faiss_ntotal": int(index.ntotal) if index is not None else 0,
    }
