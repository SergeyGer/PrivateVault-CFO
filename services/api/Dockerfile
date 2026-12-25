# syntax=docker/dockerfile:1.7
# PrivateVault CFO local API + built React UI.
# Stage 1 builds apps/web with Node; stage 2 is a slim Python runtime with
# tesseract installed for the in-process masking/extraction fallback.

FROM node:22-alpine AS web-build
WORKDIR /build
COPY apps/web/package.json apps/web/package-lock.json* ./apps/web/
RUN cd apps/web && if [ -f package-lock.json ]; then npm ci --no-audit --no-fund; else npm install --no-audit --no-fund; fi
COPY apps/web ./apps/web
RUN cd apps/web && npm run build


FROM python:3.12-slim AS runtime

ARG APP_VERSION=1.0.0-rc.4
ARG APP_REVISION=unknown
LABEL org.opencontainers.image.title="PVC FO API" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${APP_REVISION}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PVC_FO_DATA_DIR=/app/data \
    PVC_FO_WEB_DIST_DIR=/app/apps/web/dist \
    PVC_FO_API_HOST=0.0.0.0 \
    PVC_FO_API_PORT=8000

# Tesseract (eng+deu) supports the documented OCR path; no Node runtime remains.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng tesseract-ocr-deu \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --gid 10001 pvcfo \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin pvcfo

WORKDIR /app

# Install the project editable so pvcfo.config.REPO_ROOT resolves to /app.
COPY pyproject.toml ./
COPY pvcfo ./pvcfo
RUN if [ ! -f README.md ]; then printf '# PrivateVault CFO\n' > README.md; fi \
    && pip install --no-cache-dir -e . \
    && chown -R pvcfo:pvcfo /app

COPY --chown=pvcfo:pvcfo services ./services
COPY --chown=pvcfo:pvcfo policies ./policies
COPY --chown=pvcfo:pvcfo schemas ./schemas
COPY --chown=pvcfo:pvcfo datasets ./datasets
COPY --chown=pvcfo:pvcfo benchmarks ./benchmarks
COPY --chown=pvcfo:pvcfo scripts ./scripts
COPY --chown=pvcfo:pvcfo infra ./infra
COPY --from=web-build --chown=pvcfo:pvcfo /build/apps/web/dist ./apps/web/dist

RUN chmod -R u+rwX,go+rX /app/services /app/policies /app/schemas /app/datasets /app/benchmarks /app/scripts /app/infra \
    && mkdir -p /app/data /app/evidence /app/benchmarks/results \
    && chown -R pvcfo:pvcfo /app/data /app/evidence /app/benchmarks

USER pvcfo

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=5 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=3).status == 200 else 1)"]

CMD ["python", "services/api/main.py"]
