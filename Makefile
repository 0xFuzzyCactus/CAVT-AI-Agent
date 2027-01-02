PYTHON ?= python3
UV := .tools/bin/uv
VENV_PY := .venv/bin/python
export UV_CACHE_DIR := $(CURDIR)/.tools/cache
export UV_PYTHON_INSTALL_DIR := $(CURDIR)/.tools/python
COMPOSE ?= docker compose

.PHONY: setup dev check hygiene test smoke lock up down

setup: $(UV)
	$(UV) sync --locked --group native --managed-python
	$(VENV_PY) scripts/setup_env.py
	@echo "Ready. Run make check and make dev."

$(UV):
	$(PYTHON) -m venv .tools
	.tools/bin/python -m pip install --disable-pip-version-check --only-binary=:all: uv==0.14.0

dev:
	$(VENV_PY) -m scripts.dev

hygiene:
	$(VENV_PY) scripts/check_repo_hygiene.py

check:
	$(UV) lock --check
	$(UV) export --locked --no-dev --no-hashes --no-header --no-annotate | diff -u requirements.txt -
	$(VENV_PY) scripts/check_repo_hygiene.py
	.venv/bin/ruff check src tests scripts
	.venv/bin/ruff format --check src tests scripts
	$(MAKE) test

test:
	$(VENV_PY) -m pytest -q

smoke:
	$(VENV_PY) -m scripts.dev --smoke

lock: $(UV)
	$(UV) lock
	$(UV) export --locked --no-dev --no-hashes --no-header --no-annotate --output-file requirements.txt > /dev/null

up:
	$(PYTHON) scripts/setup_env.py --env-only
	$(COMPOSE) up -d --build --wait --wait-timeout 120

down:
	$(COMPOSE) down
