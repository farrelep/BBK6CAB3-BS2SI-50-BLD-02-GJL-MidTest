"""
Offline accuracy evaluation for the Variant Two-Tower system.

Prereq:
  python data_prep.py

Run:
  python eval_offline.py

For each session (len >= 2):
  context = first N-1 product_ids
  target  = last product_id
  predict via mean embedding of context -> FAISS top-10

Metrics: HR@10 and NDCG@10
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Dict, List, Sequence

import faiss
import numpy as np
import pandas as pd

_DEFAULT_ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
ARTIFACTS_DIR = Path(os.getenv("ARTIFACTS_DIR", str(_DEFAULT_ARTIFACTS)))
TEST_PATH = ARTIFACTS_DIR / "test_set_20.csv"
K = 10


def hit_ratio_at_k(recs: Sequence[int], target: int, k: int = K) -> float:
    return 1.0 if target in list(recs)[:k] else 0.0


def ndcg_at_k(recs: Sequence[int], target: int, k: int = K) -> float:
    for rank, pid in enumerate(list(recs)[:k], start=1):
        if pid == target:
            return 1.0 / math.log2(rank + 1)
    return 0.0


def recommend_from_context(
    context: List[int],
    embeddings: np.ndarray,
    reverse_map: Dict[str, int],
    item_map: Dict[str, int],
    index: faiss.Index,
    fallback: List[int],
    k: int = K,
) -> List[int]:
    vectors: List[np.ndarray] = []
    for pid in context:
        idx = reverse_map.get(str(int(pid)))
        if idx is not None:
            vectors.append(embeddings[idx])
    if not vectors:
        return list(fallback)[:k]

    user_vec = np.mean(np.stack(vectors, axis=0), axis=0).astype(np.float32).reshape(1, -1)
    faiss.normalize_L2(user_vec)
    _, indices = index.search(user_vec, k)
    recs: List[int] = []
    for faiss_id in indices[0]:
        if int(faiss_id) < 0:
            continue
        pid = item_map.get(str(int(faiss_id)))
        if pid is not None:
            recs.append(int(pid))
    return recs


def main() -> None:
    required = [
        TEST_PATH,
        ARTIFACTS_DIR / "faiss_index.bin",
        ARTIFACTS_DIR / "item_map.json",
        ARTIFACTS_DIR / "reverse_item_map.json",
        ARTIFACTS_DIR / "embeddings.npy",
        ARTIFACTS_DIR / "top_popular.json",
    ]
    missing = [str(p) for p in required if not p.exists()]
    if missing:
        raise FileNotFoundError("Missing artifacts. Run `python data_prep.py` first.\n" + "\n".join(missing))

    def load_json(name: str):
        return json.loads((ARTIFACTS_DIR / name).read_text(encoding="utf-8"))

    item_map = {str(k): int(v) for k, v in load_json("item_map.json").items()}
    reverse_map = {str(k): int(v) for k, v in load_json("reverse_item_map.json").items()}
    fallback = [int(x) for x in load_json("top_popular.json")]
    embeddings = np.load(ARTIFACTS_DIR / "embeddings.npy")
    index = faiss.read_index(str(ARTIFACTS_DIR / "faiss_index.bin"))

    test_df = pd.read_csv(TEST_PATH)
    test_df["product_id"] = test_df["product_id"].astype(int)
    if "event_time" in test_df.columns:
        test_df["event_time"] = pd.to_datetime(test_df["event_time"], utc=True, errors="coerce")
        test_df = test_df.sort_values(["user_session", "event_time"])

    hrs: List[float] = []
    ndcgs: List[float] = []

    for _, session_df in test_df.groupby("user_session", sort=False):
        products = session_df["product_id"].tolist()
        if len(products) < 2:
            continue
        context, target = products[:-1], products[-1]
        recs = recommend_from_context(
            context, embeddings, reverse_map, item_map, index, fallback, K
        )
        hrs.append(hit_ratio_at_k(recs, target, K))
        ndcgs.append(ndcg_at_k(recs, target, K))

    n = len(hrs)
    if n == 0:
        print("No eligible sessions (need length >= 2).")
        return

    print(f"Sessions evaluated: {n}")
    print(f"Variant Two-Tower HR@{K}:    {sum(hrs) / n:.6f}")
    print(f"Variant Two-Tower NDCG@{K}:  {sum(ndcgs) / n:.6f}")


if __name__ == "__main__":
    main()
