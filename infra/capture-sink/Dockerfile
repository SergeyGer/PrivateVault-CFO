# syntax=docker/dockerfile:1.7
# Test-profile capture sink (stdlib only, internal network).
FROM python:3.12-alpine

RUN adduser -D -u 10001 sink
WORKDIR /app
COPY infra/capture-sink/sink.py /app/sink.py
RUN chmod 0644 /app/sink.py
RUN mkdir -p /data/captures && chown -R sink:sink /data
USER sink

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PVC_FO_CAPTURE_SINK_BIND=0.0.0.0 \
    PVC_FO_CAPTURE_SINK_PORT=8080 \
    PVC_FO_CAPTURE_SINK_DIR=/data/captures

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=5 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/healthz"]

CMD ["python", "/app/sink.py"]
