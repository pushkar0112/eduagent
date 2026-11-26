# EduAgent - developer commands
# Requires: uv (https://docs.astral.sh/uv/) and Python 3.11

PY := .venv/bin/python
PIP := uv pip

.PHONY: help setup install run api test test-all lint format check-env clean docker-up docker-down

help:
	@echo "EduAgent targets:"
	@echo "  make setup      Create .venv with Python 3.11 and install dependencies"
	@echo "  make install    Re-sync dependencies from requirements-dev.txt"
	@echo "  make run        Run the FastAPI backend with autoreload"
	@echo "  make test       Run unit tests"
	@echo "  make test-all   Run the full test suite"
	@echo "  make lint       Run ruff checks"
	@echo "  make format     Run ruff formatter"
	@echo "  make check-env  Print non-secret configuration status"
	@echo "  make docker-up  Build and start the Docker stack"

setup:
	uv python install 3.11
	uv venv --python 3.11 .venv
	$(PIP) install -r requirements-dev.txt --python $(PY)

install:
	$(PIP) install -r requirements-dev.txt --python $(PY)

run:
	$(PY) -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

api: run

test:
	$(PY) -m pytest tests/unit -q

test-all:
	$(PY) -m pytest -q

lint:
	$(PY) -m ruff check app tests

format:
	$(PY) -m ruff format app tests

check-env:
	$(PY) scripts/check_env.py

docker-up:
	docker compose up --build

docker-down:
	docker compose down

clean:
	rm -rf .pytest_cache .ruff_cache htmlcov .coverage
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
