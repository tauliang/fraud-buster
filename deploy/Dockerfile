FROM python:3.12.14-slim-bookworm@sha256:392307d22300de8b5986851a12d9176dfc0fc073e65bf6523ebd7dcbeb23564e
ENV UV_COMPILE_BYTECODE=1 DO_NOT_TRACK=1 DBT_SEND_ANONYMOUS_USAGE_STATS=false PATH=/app/.venv/bin:$PATH
WORKDIR /app
RUN pip install --no-cache-dir uv==0.12.22
COPY pyproject.toml uv.lock LICENSE ./
RUN uv sync --locked --no-dev --no-install-project
COPY requirements/models.lock ./requirements/models.lock
COPY src ./src
COPY config ./config
COPY docs/evidence/hhs-source-manifest.json ./config/demo/hhs-sources.json
COPY models ./models
COPY migrations ./migrations
COPY dbt_project.yml ./
RUN uv sync --locked --no-dev && useradd --uid 10001 --create-home fraud_buster
COPY deploy/entrypoint.py /app/entrypoint.py
COPY deploy/local-entrypoint.py /app/local-entrypoint.py
USER 10001:10001
ENTRYPOINT ["python", "/app/entrypoint.py"]
CMD ["uvicorn", "fraud_buster.operations.startup:application", "--factory", "--host", "0.0.0.0", "--port", "8000"]
