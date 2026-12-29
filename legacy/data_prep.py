"""
Legacy data pipeline: chronological split + Top-Popular baseline artifacts.

Place the CSV at the project root:
  WebTwoTower/sample_ecommerce_500k.csv

Run (from this folder):
  python data_prep.py

Artifacts written to ./artifacts/:
  - test_set_20.csv
  - top_popular.json
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import List

import pandas as pd

_DEFAULT_CSV = Path(__file__).resolve().parent.parent / "sample_ecommerce_500k.csv"
_DEFAULT_ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
ROOT_CSV = Path(os.getenv("CSV_PATH", str(_DEFAULT_CSV)))
ARTIFACTS_DIR = Path(os.getenv("ARTIFACTS_DIR", str(_DEFAULT_ARTIFACTS)))
TOP_K = 10
TRAIN_RATIO = 0.8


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
    """Rank by interaction count; prefer purchase events when present."""
    ranked = train_df.copy()
    if "event_type" in ranked.columns:
        ranked["_weight"] = ranked["event_type"].map(
            {"purchase": 3, "cart": 2, "view": 1}
        ).fillna(1)
        counts = ranked.groupby("product_id")["_weight"].sum()
    else:
        counts = ranked.groupby("product_id").size()
    return [int(pid) for pid in counts.sort_values(ascending=False).head(k).index.tolist()]


def main() -> None:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Reading: {ROOT_CSV}")
    df = load_dataset(ROOT_CSV)
    train_df, test_df = chronological_split(df)

    test_path = ARTIFACTS_DIR / "test_set_20.csv"
    test_df.to_csv(test_path, index=False)

    popular = top_popular_products(train_df, TOP_K)
    popular_path = ARTIFACTS_DIR / "top_popular.json"
    popular_path.write_text(json.dumps(popular, indent=2), encoding="utf-8")

    print(f"Rows total={len(df)} train={len(train_df)} test={len(test_df)}")
    print(f"Wrote {test_path}")
    print(f"Wrote {popular_path}: {popular}")


if __name__ == "__main__":
    main()
