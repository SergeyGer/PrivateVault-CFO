SHELL := /bin/bash
.DEFAULT_GOAL := help

VENV ?= .venv
PY := $(VENV)/bin/python
PIP := $(VENV)/bin/pip
PYTEST := $(VENV)/bin/pytest
RUFF := $(VENV)/bin/ruff
UVICORN := $(VENV)/bin/uvicorn
NPM ?= npm
RELEASE ?= $(shell $(PY) -c "import pvcfo; print(pvcfo.__version__)" 2>/dev/null || echo dev)
SUITE ?= all

COMPOSE ?= docker compose
HYBRID_COMPOSE := $(COMPOSE) -f docker-compose.yml -f docker-compose.hybrid.yml
TEST_COMPOSE := $(COMPOSE) -f docker-compose.yml -f docker-compose.test.yml
# Demo stack: separate project, volumes, container prefix and localhost ports
# so it can run alongside the local stack. Ports are non-default on purpose.
DEMO_COMPOSE := $(COMPOSE) -p pvcfo-demo -f docker-compose.yml -f docker-compose.demo.yml
DEMO_ENV := PVC_FO_CONTAINER_PREFIX=pvcfo-demo \
	PVC_FO_API_PUBLISH_PORT=28000 \
	PVC_FO_MASKING_PUBLISH_PORT=28001 \
	PVC_FO_GATEWAY_PUBLISH_PORT=28002 \
	PVC_FO_N8N_PUBLISH_PORT=25678 \
	PVC_FO_QDRANT_PUBLISH_PORT=26333

.PHONY: help setup lint test-unit test-integration test-security test-e2e benchmark \
	benchmark-run verify-release evidence seed-demo demo-seed web-build \
	dev-api dev-gateway dev-masking n8n-bootstrap n8n-smoke market-refresh \
	security-controls verify-egress \
	up demo-up hybrid-up down demo-down test-up test-down

help:
	@echo "PrivateVault CFO developer targets:"
	@echo "  setup             create .venv, install Python+web deps, copy .env.example if needed"
	@echo "  lint              ruff check + Python bytecode compile"
	@echo "  test-unit         pytest tests/unit"
	@echo "  test-integration  pytest tests/integration"
	@echo "  test-security     pytest tests/security"
	@echo "  test-e2e          Playwright tests in tests/e2e (requires a running stack)"
	@echo "  benchmark         run scripts/run_benchmark.py (deterministic A-F report)"
	@echo "  benchmark-run     call POST /v1/benchmarks/run on the local API"
	@echo "  security-controls run scripts/run_security_controls.py (ST-01..ST-16)"
	@echo "  web-build         build apps/web into apps/web/dist"
	@echo "  dev-api / dev-gateway / dev-masking   run one FastAPI service on 127.0.0.1"
	@echo "  n8n-bootstrap     idempotent owner/API-key/workflow bootstrap for n8n"
	@echo "  n8n-smoke         call both webhooks end-to-end (API stack must be up)"
	@echo "  up / hybrid-up / demo-up / down        Compose stacks (volumes are preserved)"
	@echo "  seed-demo         seed the running compose stack, or the local .env database"
	@echo "  evidence          run verification suites and write evidence/<release>/<suite>/"
	@echo "  verify-release    strict release gate (skipped suites fail)"

setup: ## create the dev environment (idempotent)
	@test -d $(VENV) || python3 -m venv $(VENV)
	$(PIP) install --upgrade pip
	$(PIP) install -e ".[dev]"
	@if [ -f apps/web/package-lock.json ]; then $(NPM) --prefix apps/web ci; else $(NPM) --prefix apps/web install; fi
	@if [ -f tests/e2e/package.json ]; then \
		if [ -f tests/e2e/package-lock.json ]; then $(NPM) --prefix tests/e2e ci; else $(NPM) --prefix tests/e2e install; fi; \
	fi
	@if [ ! -f .env ]; then cp .env.example .env; echo "created .env from .env.example; edit secrets before running"; fi
	@echo "setup complete: activate with 'source $(VENV)/bin/activate'"

lint: ## static lint and syntax checks
	$(RUFF) check .
	$(PY) -m compileall -q pvcfo services scripts tests

test-unit:
	$(PYTEST) tests/unit

test-integration:
	$(PYTEST) tests/integration

check-public: ## check public links, private paths and Cyrillic in public docs
	$(PY) scripts/check_public_materials.py --root .

test-security:
	$(PYTEST) tests/security

test-e2e:
	@if [ ! -d tests/e2e/node_modules ]; then \
		if [ -f tests/e2e/package-lock.json ]; then $(NPM) --prefix tests/e2e ci; else $(NPM) --prefix tests/e2e install; fi; \
	fi
	E2E_BASE_URL=$${E2E_BASE_URL:-http://127.0.0.1:8000} $(NPM) --prefix tests/e2e test

benchmark: ## run the deterministic A-F benchmark + forecast/retrieval report
	$(PY) scripts/run_benchmark.py

benchmark-run: ## trigger the frozen benchmark through a running local API
	@set -a; [ -f .env ] && . ./.env; set +a; \
	API_URL="$${PVC_FO_API_URL:-http://127.0.0.1:8000}"; \
	curl -fsS -X POST "$$API_URL/v1/benchmarks/run" \
		-H "Authorization: Bearer $${PVC_FO_API_TOKEN:?PVC_FO_API_TOKEN is not set in .env}" \
		-H 'Content-Type: application/json' -d '{"quick":true}' | $(PY) -m json.tool

verify-release: ## strict release gate; writes evidence/<release>/<suite>/
	$(PY) scripts/verify_release.py --release "$(RELEASE)" --suite all --strict

evidence: ## run suites and write evidence (missing suites are reported as SKIPPED)
	$(PY) scripts/verify_release.py --release "$(RELEASE)" --suite "$(SUITE)"

seed-demo: ## seed synthetic demo data (compose stack if running, else local .env DB)
	@if [ -n "$$(docker ps -q -f name=^/pvcfo-demo-api$$)" ]; then \
		echo "seeding demo compose stack (project pvcfo-demo)"; \
		$(DEMO_ENV) $(DEMO_COMPOSE) exec -T api python -m pvcfo.demo.seed; \
	elif [ -n "$$(docker ps -q -f name=^/pvcfo-api$$)" ]; then \
		echo "seeding local compose stack"; \
		$(COMPOSE) exec -T api python -m pvcfo.demo.seed; \
	else \
		echo "seeding local .env database"; \
		$(PY) scripts/seed_demo.py; \
	fi

demo-seed: ## seed the demo compose stack explicitly (alias of the compose branch)
	$(DEMO_ENV) $(DEMO_COMPOSE) exec -T api python -m pvcfo.demo.seed

web-build:
	$(NPM) --prefix apps/web run build

dev-api:
	$(UVICORN) pvcfo.api.app:create_app --factory --host 127.0.0.1 --port 8000

dev-gateway:
	$(UVICORN) pvcfo.gateway.app:app --host 127.0.0.1 --port 8002

dev-masking:
	$(UVICORN) pvcfo.masking.api:app --host 127.0.0.1 --port 8001

n8n-bootstrap:
	$(PY) scripts/bootstrap_n8n.py

n8n-smoke:
	$(PY) scripts/n8n_smoke.py

up: ## local profile: build and start the whole stack
	$(COMPOSE) up -d --build

hybrid-up: ## hybrid profile: egress proxy + explicit live-cloud opt-in
	$(HYBRID_COMPOSE) up -d --build

demo-up: ## isolated demo profile (project pvcfo-demo, ports 28000-28002)
	$(DEMO_ENV) $(DEMO_COMPOSE) up -d --build postgres qdrant api masking-api privacy-gateway port-relay
	@echo "demo API: http://127.0.0.1:28000  (project=pvcfo-demo, prefix=pvcfo-demo)"
	@echo "seed it with: make seed-demo"

test-up: ## test profile: mock provider + capture sink + egress proxy (project pvcfo-test)
	PVC_FO_CONTAINER_PREFIX=pvcfo-test \
	PVC_FO_API_PUBLISH_PORT=29000 PVC_FO_MASKING_PUBLISH_PORT=29001 \
	PVC_FO_GATEWAY_PUBLISH_PORT=29002 PVC_FO_N8N_PUBLISH_PORT=25679 \
	PVC_FO_QDRANT_PUBLISH_PORT=26334 PVC_FO_CAPTURE_SINK_PUBLISH_PORT=18080 \
	$(COMPOSE) -p pvcfo-test -f docker-compose.yml -f docker-compose.test.yml up -d --build

down: ## stop the local/default project (named volumes are preserved; never uses -v)
	$(COMPOSE) down --remove-orphans

demo-down: ## stop the isolated demo project (volumes preserved)
	$(DEMO_ENV) $(DEMO_COMPOSE) down --remove-orphans

test-down: ## stop the test project (volumes preserved)
	$(COMPOSE) -p pvcfo-test -f docker-compose.yml -f docker-compose.test.yml down --remove-orphans

market-refresh: ## refresh public market fixture via the CLI (uses .env DB)
	$(PY) services/market-data/main.py refresh --provider fixture

security-controls: ## run the in-process negative security controls (ST-01..ST-16)
	$(PY) scripts/run_security_controls.py

verify-egress: ## verify the running egress matrix (topology + proxy allow/deny)
	$(PY) infra/scripts/verify_egress_matrix.py
