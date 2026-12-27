# make help - one-word commands for the whole platform (Linux, macOS, WSL; on Windows use the commands inside)
.PHONY: help install dev lint format test check up down k8s-validate register pipeline-plan agent site clean

help:            ## list the commands
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk 'BEGIN {FS=":.*## "}; {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'

install:         ## runtime and test dependencies
	pip install -r requirements.txt

dev:             ## developer tools, operations layer and git hooks
	pip install -r requirements-dev.txt -r requirements-ops.txt && pre-commit install

lint:            ## black, isort, flake8, mypy (as CI)
	black --check src tests scripts services agents mlops orchestration --exclude "src/runtime"
	isort --check-only src tests scripts services agents mlops orchestration --skip src/runtime
	flake8 src tests scripts services agents mlops orchestration
	mypy

format:          ## auto-format the code
	black src tests scripts services agents mlops orchestration --exclude "src/runtime"
	isort src tests scripts services agents mlops orchestration --skip src/runtime

test:            ## the full test suite
	pytest

check: lint test ## everything CI runs on Python code
	python scripts/check_notebook_syntax.py

up:              ## five scoring APIs + Prometheus (9090) + Grafana (3000)
	docker compose up -d --build

down:            ## stop the local stack
	docker compose down

k8s-validate:    ## render and validate the Kubernetes manifests
	kubectl kustomize deploy/k8s/overlays/production | kubeconform -strict -summary -kubernetes-version 1.31.0 -

register:        ## register the six models in MLflow (local SQLite registry)
	python mlops/register_models.py

pipeline-plan:   ## show the 34-notebook run order (Prefect flow)
	python orchestration/pipeline_flow.py --plan

agent:           ## start the MCP server for AI agents (stdio)
	python agents/mcp_server.py

site:            ## build the GitHub Pages site into _site/
	python scripts/build_site.py --out _site

clean:           ## remove local run outputs
	rm -rf _site orchestration/runs mlops/mlruns mlops/mlflow.db .pytest_cache .mypy_cache
