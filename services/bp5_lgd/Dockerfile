# Corporate Credit RiskIQ - BP5 LGD service (SBA 7(a) real-loan calibration)
# Build from the PROJECT ROOT (so src/, the service and the champion model are in the build context):
#   docker build -f services/bp5_lgd/Dockerfile -t ccr-bp5-lgd:1.0.0 .
#   docker run --rm -p 8005:8005 ccr-bp5-lgd:1.0.0
#   with an API key (recommended outside a laptop):  docker run --rm -p 8005:8005 -e CCR_API_KEY=<secret> ccr-bp5-lgd:1.0.0
#   then send the header  X-API-Key: <secret>  (GET /health stays open for health checks)
FROM python:3.15-slim

# libgomp1: OpenMP runtime needed by LightGBM / XGBoost on Linux
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CCR_ROOT=/app OMP_NUM_THREADS=2
WORKDIR /app

COPY services/bp5_lgd/requirements-service.txt /app/requirements-service.txt
RUN pip install --no-cache-dir -r /app/requirements-service.txt

COPY src/ccr_model /app/src/ccr_model
COPY services/bp5_lgd /app/services/bp5_lgd
COPY BP5_SBA_Loss_Calibration/models/lgd_model.json /app/BP5_SBA_Loss_Calibration/models/
COPY BP5_SBA_Loss_Calibration/config/bp5_policy.json /app/BP5_SBA_Loss_Calibration/config/

# one worker per container: scale out with replicas (Kubernetes HPA), so /metrics counts one process
# run as a non-root user
RUN useradd --create-home --uid 10001 lgd && chown -R lgd /app
USER lgd

EXPOSE 8005
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8005/health', timeout=4)"
CMD ["uvicorn", "app:app", "--app-dir", "/app/services/bp5_lgd", "--host", "0.0.0.0", "--port", "8005", "--workers", "1"]
