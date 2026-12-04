# Runs the dashboard, for example on Google Cloud Run. The saved results come from deploy/export.py.
FROM python:3.12-slim
WORKDIR /app

RUN pip install --no-cache-dir uv==0.13.6
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache

COPY src ./src
COPY app ./app
COPY deploy/comparisons.parquet ./data/processed/
COPY deploy/final_model.joblib deploy/predictions_val.parquet deploy/predictions_test.parquet ./artifacts/
# The dashboard hides test results older than the model, so give every file the same date
RUN touch -d @0 artifacts/*

RUN useradd --create-home app
USER app
ENV PYTHONPATH=/app/src
CMD exec .venv/bin/streamlit run app/dashboard.py --server.address=0.0.0.0 --server.port=${PORT:-8080} \
    --server.headless=true --browser.gatherUsageStats=false
