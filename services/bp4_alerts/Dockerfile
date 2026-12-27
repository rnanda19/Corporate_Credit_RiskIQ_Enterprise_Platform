# Corporate Credit RiskIQ - BP4 early-warning alert service (BP4 EWS model)
# Build from the PROJECT ROOT (so src/, the service and the champion model are in the build context):
#   docker build -f services/bp4_alerts/Dockerfile -t ccr-bp4-alerts:1.0.0 .
#   docker run --rm -p 8004:8004 ccr-bp4-alerts:1.0.0
#   with an API key (recommended outside a laptop):  docker run --rm -p 8004:8004 -e CCR_API_KEY=<secret> ccr-bp4-alerts:1.0.0
#   then send the header  X-API-Key: <secret>  (GET /health stays open for health checks)
FROM python:3.15-slim

# libgomp1: OpenMP runtime needed by LightGBM / XGBoost on Linux
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CCR_ROOT=/app OMP_NUM_THREADS=2
WORKDIR /app

COPY services/bp4_alerts/requirements-service.txt /app/requirements-service.txt
RUN pip install --no-cache-dir -r /app/requirements-service.txt

COPY src/ccr_model /app/src/ccr_model
COPY services/bp4_alerts /app/services/bp4_alerts
COPY BP4_Corporate_Early_Warning_System/models/ews_model.json /app/BP4_Corporate_Early_Warning_System/models/
COPY BP4_Corporate_Early_Warning_System/config/bp4_policy.json /app/BP4_Corporate_Early_Warning_System/config/

# one worker per container: scale out with replicas (Kubernetes HPA), so /metrics counts one process
# run as a non-root user
RUN useradd --create-home --uid 10001 alerts && chown -R alerts /app
USER alerts

EXPOSE 8004
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8004/health', timeout=4)"
CMD ["uvicorn", "app:app", "--app-dir", "/app/services/bp4_alerts", "--host", "0.0.0.0", "--port", "8004", "--workers", "1"]
