# Corporate Credit RiskIQ - BP6 capital service (Basel IRB and stress scenarios)
# Build from the PROJECT ROOT (so src/, the service and the capital model are in the build context):
#   docker build -f services/bp6_capital/Dockerfile -t ccr-bp6-capital:1.0.0 .
#   docker run --rm -p 8006:8006 ccr-bp6-capital:1.0.0
#   with an API key (recommended outside a laptop):  docker run --rm -p 8006:8006 -e CCR_API_KEY=<secret> ccr-bp6-capital:1.0.0
#   then send the header  X-API-Key: <secret>  (GET /health stays open for health checks)
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CCR_ROOT=/app
WORKDIR /app

COPY services/bp6_capital/requirements-service.txt /app/requirements-service.txt
RUN pip install --no-cache-dir -r /app/requirements-service.txt

COPY src/ccr_model /app/src/ccr_model
COPY services/bp6_capital /app/services/bp6_capital
COPY BP6_Capital_Stress_Testing/models/capital_model.json /app/BP6_Capital_Stress_Testing/models/
COPY BP6_Capital_Stress_Testing/config/bp6_policy.json /app/BP6_Capital_Stress_Testing/config/
COPY BP2_Rating_Master_Scale_Calibration/artifacts/BP2_02_master_scale.csv /app/BP2_Rating_Master_Scale_Calibration/artifacts/

# one worker per container: scale out with replicas (Kubernetes HPA), so /metrics counts one process
# run as a non-root user
RUN useradd --create-home --uid 10001 capital && chown -R capital /app
USER capital

EXPOSE 8006
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8006/health', timeout=4)"
CMD ["uvicorn", "app:app", "--app-dir", "/app/services/bp6_capital", "--host", "0.0.0.0", "--port", "8006", "--workers", "1"]
