# syntax=docker/dockerfile:1.7
# PrivateVault CFO masking API: PDF/image extraction, OCR (tesseract) and
# deterministic PII masking with a local token vault.  Binds 8001.

FROM python:3.12-slim AS runtime

ARG APP_VERSION=1.0.0-rc.4
ARG APP_REVISION=unknown
LABEL org.opencontainers.image.title="PVC FO Masking API" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${APP_REVISION}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PVC_FO_DATA_DIR=/app/data \
    PVC_FO_MASKING_HOST=0.0.0.0 \
    PVC_FO_MASKING_PORT=8001

RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng tesseract-ocr-deu \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --gid 10001 pvcfo \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin pvcfo

WORKDIR /app

COPY pyproject.toml ./
COPY pvcfo ./pvcfo
RUN if [ ! -f README.md ]; then printf '# PrivateVault CFO\n' > README.md; fi \
    && pip install --no-cache-dir -e . \
    && chown -R pvcfo:pvcfo /app

COPY --chown=pvcfo:pvcfo services/masking-api ./services/masking-api
COPY --chown=pvcfo:pvcfo policies ./policies
COPY --chown=pvcfo:pvcfo schemas ./schemas

RUN chmod -R u+rwX,go+rX /app/services /app/policies /app/schemas \
    && mkdir -p /app/data \
    && chown -R pvcfo:pvcfo /app/data

USER pvcfo

EXPOSE 8001

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=5 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8001/health/live', timeout=3).status == 200 else 1)"]

CMD ["python", "services/masking-api/main.py"]
