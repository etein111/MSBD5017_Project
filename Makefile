PY ?= .venv/bin/python

.PHONY: help venv test schemas lint clean

help:
	@echo "make venv     - create .venv and install deps (dev extra)"
	@echo "make test     - run the full test suite"
	@echo "make schemas  - export JSON Schemas to schemas/json/ (for vLLM guided_json)"
	@echo "make lint     - ruff check"

venv:
	python3 -m venv .venv
	.venv/bin/pip -q install --upgrade pip
	.venv/bin/pip -q install -e ".[dev]"

test:
	$(PY) -m pytest

schemas:
	$(PY) -m schemas.export
	$(PY) -c "from pathlib import Path; from agent.planner import export; export(Path('schemas/json'))"

lint:
	.venv/bin/ruff check .

clean:
	rm -rf .pytest_cache schemas/json
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
