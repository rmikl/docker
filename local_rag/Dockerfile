# local-rag
#
# Homelab knowledge store (RAG): pgvector-backed retrieval + stage/approve
# ingestion pipeline, exposed as an MCP server (streamable HTTP, /mcp).
# Runs in-cluster (see argo-local apps/infra/rag) and is wired into mcpproxy
# as the `local-rag` server behind the `rag` profile. Built by the [Infra]
# Docker pipeline (pipelines/build.yaml) and pushed to Docker Hub as
# rmikl/local_rag. Embeddings: bge-m3 via OpenRouter (key from env/secret).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY server.py .

RUN useradd -r -u 10001 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8080

CMD ["python", "server.py"]
