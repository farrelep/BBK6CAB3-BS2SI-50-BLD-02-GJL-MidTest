FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY data_prep.py main.py eval_offline.py ./

# CSV is mounted from the project root at /data/sample_ecommerce_500k.csv
ENV CSV_PATH=/data/sample_ecommerce_500k.csv
ENV ARTIFACTS_DIR=/app/artifacts

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
