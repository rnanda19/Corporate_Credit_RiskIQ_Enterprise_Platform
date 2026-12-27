# Corporate Credit RiskIQ - BP2 rating service (BP1 PD + BP2 master scale)
# Build from the PROJECT ROOT (so src/, the service and the champion model are in the build context):
#   docker build -f services/bp2_rating/Dockerfile -t ccr-bp2-rating:1.0.0 .
#   docker run --rm -p 8001:8001 ccr-bp2-rating:1.0.0
#   with an API key (recommended outside a laptop):  docker run --rm -p 8001:8001 -e CCR_API_KEY=<secret> ccr-bp2-rating:1.0.0
#   then send the header  X-API-Key: <secret>  (GET /health stays open for health checks)
FROM python:3.15-slim

# libgomp1: OpenMP runtime needed by LightGBM / XGBoost on Linux
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CCR_ROOT=/app OMP_NUM_THREADS=2
WORKDIR /app

COPY services/bp2_rating/requirements-service.txt /app/requirements-service.txt
RUN pip install --no-cache-dir -r /app/requirements-service.txt

COPY src/ccr_model /app/src/ccr_model
COPY services/bp2_rating /app/services/bp2_rating
COPY BP1_Corporate_PD_Scoring/models/champion.json BP1_Corporate_PD_Scoring/models/final_*.joblib /app/BP1_Corporate_PD_Scoring/models/
COPY BP2_Rating_Master_Scale_Calibration/models/master_scale.json /app/BP2_Rating_Master_Scale_Calibration/models/

# one worker per container: scale out with replicas (Kubernetes HPA), so /metrics counts one process
# run as a non-root user
RUN useradd --create-home --uid 10001 rater && chown -R rater /app
USER rater

EXPOSE 8001
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=4)"
CMD ["uvicorn", "app:app", "--app-dir", "/app/services/bp2_rating", "--host", "0.0.0.0", "--port", "8001", "--workers", "1"]
