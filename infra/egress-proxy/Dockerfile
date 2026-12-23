# syntax=docker/dockerfile:1.7
# Allowlist-only egress proxy (stdlib Python, no third-party packages).
FROM python:3.12-alpine

RUN adduser -D -u 10001 proxy
WORKDIR /app
COPY infra/egress-proxy/proxy.py /app/proxy.py
RUN chmod 0644 /app/proxy.py
USER proxy

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PVC_FO_EGRESS_BIND=0.0.0.0 \
    PVC_FO_EGRESS_PORT=3128 \
    PVC_FO_EGRESS_ALLOWLIST=api.deepseek.com,openrouter.ai \
    PVC_FO_EGRESS_ALLOWLIST_EXTRA=www.ecb.europa.eu

EXPOSE 3128

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=5 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:3128/healthz"]

CMD ["python", "/app/proxy.py"]
