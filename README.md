# WebTwoTower

Proof of concept for a real-time, session-aware e-commerce recommendation service that runs on CPU only.

This repository accompanies the report **Rancangan Arsitektur Solusi AI untuk Sistem Rekomendasi Produk Real-Time Berbasis Microservices dan Vector Database pada E-Commerce** by Arieffarrel Edwin Pribadi (S2 Sistem Informasi, Universitas Telkom).

The PoC runs two independent FastAPI services:

- **Legacy** (`control_legacy`, port 10001) returns a static list of the 10 most popular products.
- **Variant** (`variant_two_tower`, port 10002) keeps the latest clicks in Redis and retrieves 10 products from a FAISS index.

> This is a serving prototype. Item embeddings are synthetic, and the user vector is the mean of the clicked item embeddings. Training a Two-Tower model and ONNX INT8 quantization are future work.

## Architecture

```mermaid
flowchart LR
    CSV[sample_ecommerce_500k.csv] --> PREP[data_prep.py]
    PREP --> ART[artifacts/]
    ART --> LEGACY[Legacy API :10001]
    ART --> VARIANT[Variant API :10002]
    CLIENT[Client] -->|POST /events/click| VARIANT
    VARIANT <--> REDIS[(Redis)]
    CLIENT -->|GET /recommend/v2-two-tower| VARIANT
    CLIENT -->|GET /recommend/legacy| LEGACY
```

| Layer | Component | Technology |
|---|---|---|
| 1. Offline preparation | `data_prep.py`, `eval_offline.py` | Python, pandas, NumPy |
| 2. In-memory session store | `webtwotower-variant-redis` | `redis:7-alpine` |
| 3. Core serving | `webtwotower-variant-api` | FastAPI, Uvicorn, NumPy |
| 4. Vector search | FAISS inside `webtwotower-variant-api` | `faiss-cpu` `IndexFlatIP` |
| 5. Control service | `webtwotower-legacy-api` | FastAPI, Uvicorn |

### How it works

1. `data_prep.py` validates `event_time`, `product_id`, and `user_session`, sorts events by time, and splits them 80:20.
2. The top 10 popular products are computed from the first 80%.
3. Variant generates a deterministic 64-dimensional `float32` embedding for each of the 46,897 products and indexes them with FAISS `IndexFlatIP`.
4. Each click is stored in the Redis list `session:{id}:clicks` with `LPUSH`, `LTRIM 0 4`, and `EXPIRE 3600`. The list keeps the latest 5 clicks and expires 1 hour after the last click.
5. Variant averages the embeddings of those clicks, applies L2 normalization, and returns the 10 nearest products by inner product.
6. If a session has no usable clicks, Variant returns the popular list with `"fallback": true`.

## Repository layout

```text
WebTwoTower/
├── legacy/        # Popularity baseline service
├── variant/       # Redis + FAISS service
├── scripts/       # Start, stop, smoke test, and offline evaluation
└── tests/         # Functional, latency, and resource checks
```

Each service folder contains `data_prep.py`, `main.py`, `eval_offline.py`, `requirements.txt`, a `Dockerfile`, and a `docker-compose.yml`.

Generated artifacts are written to each service's `artifacts/` folder:

| File | Contents |
|---|---|
| `test_set_20.csv` | The last 20% of events |
| `top_popular.json` | Top 10 popular product IDs |
| `faiss_index.bin` | FAISS index (Variant only) |
| `embeddings.npy` | Product embeddings (Variant only) |
| `item_map.json`, `reverse_item_map.json` | Mapping between FAISS rows and product IDs (Variant only) |

## Dataset

The dataset is not included in this repository. Download [eCommerce behavior data from multi category store](https://www.kaggle.com/datasets/mkechinov/ecommerce-behavior-data-from-multi-category-store) from Kaggle and save the first 500,000 rows of the October 2019 file as `sample_ecommerce_500k.csv` in the project root:

```bash
head -n 500001 2019-Oct.csv > sample_ecommerce_500k.csv
```

| Property | Value |
|---|---|
| Rows | 500,000 |
| Time range | 2019-10-01 00:00:00 to 10:22:43 UTC |
| Unique products | 46,897 |
| Unique users | 89,124 |
| Unique sessions | 117,455 |
| Events | view 96.37%, purchase 1.95%, cart 1.68% |
| Missing values | `category_code` 31.69%, `brand` 14.36% |

Required columns are `event_time`, `product_id`, and `user_session`. `event_type` is optional and weights the popularity ranking (`purchase` 3, `cart` 2, `view` 1). The remaining columns are not used.

## Quick start

Requirements: Docker with the Compose plugin, Bash, and `curl`. On Windows, use Git Bash.

```bash
bash scripts/run_all.sh      # Build, prepare artifacts, and start both services
bash scripts/smoke_test.sh   # Check that both services respond
bash scripts/stop_all.sh     # Stop both services
```

Use `bash scripts/run_legacy.sh` or `bash scripts/run_variant.sh` to start only one service. Each start rebuilds that service's artifacts.

## API

### Legacy — `http://localhost:10001`

| Method | Path | Description |
|---|---|---|
| `GET` | `/recommend/legacy` | Top 10 popular products |
| `POST` | `/events/click` | Accepts a click and ignores it for ranking |
| `GET` | `/health` | Service status |

### Variant — `http://localhost:10002`

| Method | Path | Description |
|---|---|---|
| `POST` | `/events/click` | Store a click for a session |
| `GET` | `/recommend/v2-two-tower?session_id=...` | Recommendations for a session |
| `GET` | `/health` | Redis status and FAISS index size |

```bash
curl -X POST http://localhost:10002/events/click \
  -H "Content-Type: application/json" \
  -d '{"user_session":"demo","product_id":1004856}'

curl "http://localhost:10002/recommend/v2-two-tower?session_id=demo"
```

```json
{
  "group": "variant_two_tower",
  "fallback": false,
  "recommendations": [1004767, 1004856, 1005115, 26400981, 35600123, 7100603, 17302315, 17302934, 26000025, 16100816],
  "latency_ms": 1.357
}
```

Interactive docs are available at `/docs` on each service.

## Evaluation

| Scenario in the report | Command |
|---|---|
| 1. End-to-end functional test | `bash tests/functional_test.sh` |
| 2. Single-request latency | `bash tests/latency_test.sh` |
| 3. Container resource usage | `bash tests/capture_docker_stats.sh` |
| 4. Offline evaluation | `bash scripts/eval_offline.sh` |

Test output is saved in `tests/results/`.

- The functional test sends 6 clicks, checks that Redis keeps the latest 5, and verifies warm, cold-start, and dual-service responses.
- The latency test takes 10 samples per scenario by default. Change this with `SAMPLES=50 bash tests/latency_test.sh`.
- Offline evaluation uses test sessions with at least two events and predicts the last event from the earlier ones. It reports HR@10 and NDCG@10.

### Reported results

Measured on a CPU-only Debian 12 VPS with 4 vCPU and 16 GB RAM.

| Scenario | Server-side latency | Target |
|---|---|---|
| Legacy | ≈ 0.008 ms average | < 50 ms |
| Variant cold start | ≈ 0.416 ms average | < 50 ms |
| Variant warm | ≈ 1.2 ms steady state | < 50 ms |

| Container | RAM (MiB) | CPU (%) |
|---|---|---|
| `webtwotower-variant-redis` | 12.21 | 0.43 |
| `webtwotower-variant-api` | 107.3 | 0.10 |
| `webtwotower-legacy-api` | 40.89 | 0.10 |
| **Total** | **≈ 160.4** | |

## Configuration

| Variable | Used by | Default |
|---|---|---|
| `CSV_PATH` | `data_prep.py` | `sample_ecommerce_500k.csv` in the project root |
| `ARTIFACTS_DIR` | Both services | `<service>/artifacts` |
| `REDIS_HOST`, `REDIS_PORT`, `REDIS_DB` | Variant | `localhost`, `6379`, `0` |
| `LEGACY_URL`, `VARIANT_URL` | Smoke and test scripts | Local service URLs |

Docker Compose sets `CSV_PATH`, `ARTIFACTS_DIR`, and the Redis address inside the containers. Redis is reachable only on the internal Docker network.

## Limitations

- Embeddings are randomly generated per product, so the offline scores validate the pipeline rather than recommendation quality.
- The FAISS index covers products from the full dataset, including products that appear only in the test split.
- Offline evaluation uses the whole session context, while the API uses only the last 5 clicks.
- Repeated clicks are not deduplicated, and mean pooling ignores click order.
- The sample covers about 10 hours of a single day.
- Latency was measured with single requests. Concurrent load and business metrics were not tested.
- The APIs have no authentication or TLS and are intended for local experiments.

## Next steps

- Train a Two-Tower model and serve it with ONNX INT8.
- Deduplicate consecutive clicks and warm up the service at startup.
- Add an API gateway for A/B traffic splitting.
- Run load tests and evaluate an approximate FAISS index for larger catalogs.
