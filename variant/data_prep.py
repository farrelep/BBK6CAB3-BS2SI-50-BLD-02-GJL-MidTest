"""
Variant (Two-Tower) data pipeline:
  chronological split, Top-Popular fallback list, synthetic 64-d embeddings, FAISS index.

Place the CSV at the project root:
  WebTwoTower/sample_ecommerce_500k.csv

Run (from this folder):
  python data_prep.py

Artifacts written to ./artifacts/:
  - test_set_20.csv        (chronological 20% holdout)
  - top_popular.json       (cold-start fallback)
  - faiss_index.bin        (IndexFlatIP over all product embeddings)
  - item_map.json          (FAISS row id -> product_id)
  - reverse_item_map.json  (product_id -> FAISS row id)
  - embeddings.npy         (lookup table used by the server)
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, List, Tuple

import faiss
import numpy as np
import pandas as pd

_DEFAULT_CSV = Path(__file__).resolve().parent.parent / "sample_ecommerce_500k.csv"
_DEFAULT_ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
ROOT_CSV = Path(os.getenv("CSV_PATH", str(_DEFAULT_CSV)))
ARTIFACTS_DIR = Path(os.getenv("ARTIFACTS_DIR", str(_DEFAULT_ARTIFACTS)))

TOP_K = 10
TRAIN_RATIO = 0.8
EMBED_DIM = 64
RANDOM_SEED = 42


def load_dataset(csv_path: Path) -> pd.DataFrame:
    if not csv_path.exists():
        raise FileNotFoundError(
            f"CSV not found at {csv_path}. "
            "Place sample_ecommerce_500k.csv in the project root folder."
        )
    df = pd.read_csv(csv_path)
    required = {"event_time", "product_id", "user_session"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"CSV missing required columns: {sorted(missing)}")
    df["event_time"] = pd.to_datetime(df["event_time"], utc=True, errors="coerce")
    df = df.dropna(subset=["event_time", "product_id", "user_session"])
    df["product_id"] = df["product_id"].astype(int)
    return df.sort_values("event_time").reset_index(drop=True)


def chronological_split(df: pd.DataFrame, train_ratio: float = TRAIN_RATIO):
    cut = int(len(df) * train_ratio)
    return df.iloc[:cut].copy(), df.iloc[cut:].copy()


def top_popular_products(train_df: pd.DataFrame, k: int = TOP_K) -> List[int]:
    ranked = train_df.copy()
    if "event_type" in ranked.columns:
        ranked["_weight"] = ranked["event_type"].map(
            {"purchase": 3, "cart": 2, "view": 1}
        ).fillna(1)
        counts = ranked.groupby("product_id")["_weight"].sum()
    else:
        counts = ranked.groupby("product_id").size()
    return [int(pid) for pid in counts.sort_values(ascending=False).head(k).index.tolist()]


def build_synthetic_embeddings(
    product_ids: List[int], dim: int = EMBED_DIM, seed: int = RANDOM_SEED
) -> Tuple[np.ndarray, Dict[str, int], Dict[str, int]]:
    """
    Deterministic mock item tower embeddings (L2-normalized) for FAISS-CPU.
    Returns matrix [N, dim], faiss_id->product_id map, product_id->faiss_id map.
    """
    rng = np.random.default_rng(seed)
    n = len(product_ids)
    # Seed each row from product_id for stability across reruns with same catalog
    vectors = np.zeros((n, dim), dtype=np.float32)
    for i, pid in enumerate(product_ids):
        local = np.random.default_rng(seed + int(pid))
        vectors[i] = local.normal(size=dim).astype(np.float32)
    # Light mix with global noise for variety
    vectors += 0.05 * rng.normal(size=vectors.shape).astype(np.float32)
    faiss.normalize_L2(vectors)

    item_map = {str(i): int(pid) for i, pid in enumerate(product_ids)}
    reverse_map = {str(int(pid)): i for i, pid in enumerate(product_ids)}
    return vectors, item_map, reverse_map


def build_faiss_index(vectors: np.ndarray) -> faiss.IndexFlatIP:
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)
    return index


def main() -> None:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Reading: {ROOT_CSV}")
    df = load_dataset(ROOT_CSV)
    train_df, test_df = chronological_split(df)

    test_path = ARTIFACTS_DIR / "test_set_20.csv"
    test_df.to_csv(test_path, index=False)

    popular = top_popular_products(train_df, TOP_K)
    (ARTIFACTS_DIR / "top_popular.json").write_text(
        json.dumps(popular, indent=2), encoding="utf-8"
    )

    # Embeddings for ALL unique products in the full dataset (serve-time lookup)
    all_pids = sorted(df["product_id"].astype(int).unique().tolist())
    vectors, item_map, reverse_map = build_synthetic_embeddings(all_pids)
    index = build_faiss_index(vectors)

    faiss.write_index(index, str(ARTIFACTS_DIR / "faiss_index.bin"))
    (ARTIFACTS_DIR / "item_map.json").write_text(
        json.dumps(item_map, indent=2), encoding="utf-8"
    )
    (ARTIFACTS_DIR / "reverse_item_map.json").write_text(
        json.dumps(reverse_map, indent=2), encoding="utf-8"
    )
    np.save(ARTIFACTS_DIR / "embeddings.npy", vectors)

    print(f"Rows total={len(df)} train={len(train_df)} test={len(test_df)}")
    print(f"Unique products indexed: {len(all_pids)} dim={EMBED_DIM}")
    print(f"Wrote artifacts under {ARTIFACTS_DIR}")


if __name__ == "__main__":
    main()
