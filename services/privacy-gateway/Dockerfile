# syntax=docker/dockerfile:1.7
# Isolated Financial Privacy Gateway.  Minimal image: no tesseract, no web
# build, no ledger/upload tooling.  Only the dependencies needed to validate
# policy/DTO requests and (optionally) call the allowlisted provider.
# Binds 8002.

FROM python:3.12-slim AS runtime

ARG APP_VERSION=1.0.0-rc.4
ARG APP_REVISION=unknown
LABEL org.opencontainers.image.title="PVC FO Privacy Gateway" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${APP_REVISION}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PVC_FO_DATA_DIR=/app/data \
    PVC_FO_CAPTURE_DIR=/app/data/captures \
    PVC_FO_GATEWAY_HOST=0.0.0.0 \
    PVC_FO_GATEWAY_PORT=8002

RUN groupadd --gid 10001 pvcfo \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin pvcfo

WORKDIR /app

COPY pyproject.toml ./
COPY pvcfo ./pvcfo
# The gateway intentionally installs a subset of the project dependencies
# (no OCR/PDF/vector libraries): it is a small, isolated trust boundary.
RUN if [ ! -f README.md ]; then printf '# PrivateVault CFO\n' > README.md; fi \
    && pip install --no-cache-dir --no-deps -e . \
    && pip install --no-cache-dir \
        "fastapi>=0.115" \
        "uvicorn[standard]>=0.30" \
        "pydantic>=2.7" \
        "pydantic-settings>=2.3" \
        "sqlalchemy>=2.0" \
        "psycopg[binary]>=3.2" \
        "httpx>=0.27" \
        "PyYAML>=6.0" \
        "jsonschema>=4.22" \
        "cryptography>=43.0" \
    && chown -R pvcfo:pvcfo /app

COPY --chown=pvcfo:pvcfo services/privacy-gateway ./services/privacy-gateway
COPY --chown=pvcfo:pvcfo policies ./policies
COPY --chown=pvcfo:pvcfo schemas ./schemas

RUN chmod -R u+rwX,go+rX /app/services /app/policies /app/schemas \
    && mkdir -p /app/data/captures \
    && chown -R pvcfo:pvcfo /app/data

USER pvcfo

EXPOSE 8002

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=5 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8002/health/live', timeout=3).status == 200 else 1)"]

CMD ["python", "services/privacy-gateway/main.py"]
