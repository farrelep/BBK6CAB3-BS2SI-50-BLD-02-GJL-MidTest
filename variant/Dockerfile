FROM python:3.11-slim

WORKDIR /app

# faiss-cpu wheels need a few system libs on slim images
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY data_prep.py main.py eval_offline.py ./

ENV CSV_PATH=/data/sample_ecommerce_500k.csv
ENV ARTIFACTS_DIR=/app/artifacts
ENV REDIS_HOST=redis
ENV REDIS_PORT=6379

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
