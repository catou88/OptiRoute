# Runs the website, for example on Google Cloud Run. The saved results come from deploy/export.py.
FROM python:3.12-slim
WORKDIR /app

RUN pip install --no-cache-dir uv==0.13.6
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache

COPY src ./src
COPY app ./app
COPY deploy/comparisons.parquet ./data/processed/
COPY extensions/presentation_numbers.json extensions/fallback_numbers.json ./extensions/
COPY deploy/final_model.joblib deploy/predictions_val.parquet deploy/predictions_test.parquet ./artifacts/
# The website hides test results older than the model, so give every file the same date
RUN touch -d @0 artifacts/*

RUN useradd --create-home app
USER app
ENV PYTHONPATH=/app/src
CMD exec .venv/bin/uvicorn --app-dir app server:app --host 0.0.0.0 --port ${PORT:-8080}
