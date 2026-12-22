# syntax=docker/dockerfile:1.7
# Localhost port relay: publishes selected UI/API ports on 127.0.0.1 while the
# backend services stay on the internal pvcfo-net. stdlib only.
FROM python:3.12-alpine

RUN adduser -D -u 10001 relay
WORKDIR /app
COPY infra/port-relay/relay.py /app/relay.py
RUN chmod 0644 /app/relay.py
USER relay

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PVC_FO_PORT_RELAY_BIND=0.0.0.0 \
    PVC_FO_PORT_RELAY_STATUS_PORT=9900 \
    PVC_FO_PORT_RELAY_MAP=8000=api:8000,8001=masking-api:8001,8002=privacy-gateway:8002,5678=n8n:5678,6333=qdrant:6333,8080=capture-sink:8080

EXPOSE 8000 8001 8002 5678 6333 8080 9900

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=5 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:9900/healthz"]

CMD ["python", "/app/relay.py"]
