"""
Offline accuracy evaluation for the Legacy (Top-Popular) baseline.

Prereq:
  python data_prep.py

Run:
  python eval_offline.py

For each session (len >= 2):
  target  = last product_id
  predict = static top-popular list

Metrics: HR@10 and NDCG@10
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Iterable, List, Sequence

import pandas as pd

_DEFAULT_ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
ARTIFACTS_DIR = Path(os.getenv("ARTIFACTS_DIR", str(_DEFAULT_ARTIFACTS)))
TEST_PATH = ARTIFACTS_DIR / "test_set_20.csv"
TOP_POPULAR_PATH = ARTIFACTS_DIR / "top_popular.json"
K = 10


def hit_ratio_at_k(recs: Sequence[int], target: int, k: int = K) -> float:
    return 1.0 if target in list(recs)[:k] else 0.0


def ndcg_at_k(recs: Sequence[int], target: int, k: int = K) -> float:
    for rank, pid in enumerate(list(recs)[:k], start=1):
        if pid == target:
            return 1.0 / math.log2(rank + 1)
    return 0.0


def evaluate(sessions: Iterable[pd.DataFrame], popular: List[int]) -> None:
    hrs: List[float] = []
    ndcgs: List[float] = []

    for session_df in sessions:
        products = session_df["product_id"].astype(int).tolist()
        if len(products) < 2:
            continue
        target = products[-1]
        hrs.append(hit_ratio_at_k(popular, target, K))
        ndcgs.append(ndcg_at_k(popular, target, K))

    n = len(hrs)
    if n == 0:
        print("No eligible sessions (need length >= 2).")
        return

    print(f"Sessions evaluated: {n}")
    print(f"Legacy HR@{K}:    {sum(hrs) / n:.6f}")
    print(f"Legacy NDCG@{K}:  {sum(ndcgs) / n:.6f}")


def main() -> None:
    if not TEST_PATH.exists() or not TOP_POPULAR_PATH.exists():
        raise FileNotFoundError("Missing artifacts. Run `python data_prep.py` first.")

    popular = [int(x) for x in json.loads(TOP_POPULAR_PATH.read_text(encoding="utf-8"))]
    test_df = pd.read_csv(TEST_PATH)
    test_df["product_id"] = test_df["product_id"].astype(int)

    if "event_time" in test_df.columns:
        test_df["event_time"] = pd.to_datetime(test_df["event_time"], utc=True, errors="coerce")
        test_df = test_df.sort_values(["user_session", "event_time"])

    sessions = (g for _, g in test_df.groupby("user_session", sort=False))
    evaluate(sessions, popular)


if __name__ == "__main__":
    main()
