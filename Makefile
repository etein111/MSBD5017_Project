PY ?= .venv/bin/python
WINDOWS_PY ?= python

.PHONY: help venv test schemas lint clean \
        verify-demo eval-example i1-demo vectors contracts-test contracts-build

help:
	@echo "make venv            - create .venv and install deps (dev extra)"
	@echo "make test            - run the full Python test suite"
	@echo "make schemas         - export JSON Schemas to schemas/json/ (for vLLM guided_json)"
	@echo "make lint            - ruff check"
	@echo ""
	@echo "Track A (I1):"
	@echo "make i1-demo         - synthetic A/B/C run through the orchestrator + verify (runs/i1-demo)"
	@echo ""
	@echo "Track C (verification):"
	@echo "make vectors         - regenerate the signal_id conformance vectors (Python + Solidity)"
	@echo "make verify-demo     - synthetic end-to-end verify + C7 reproduction (writes runs/demo)"
	@echo "make eval-example    - render the example E1/E2/E3 table (synthetic records)"
	@echo "make contracts-test  - forge test (requires Foundry + forge-std)"
	@echo "  On Windows override PY: make test PY=python"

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

# --------------------------------------------------------------------- Track A

i1-demo:
	$(PY) scripts/pipeline/i1_demo.py --out runs/i1-demo

# --------------------------------------------------------------------- Track C

vectors:
	$(PY) scripts/tooling/gen_signal_id_vectors.py

verify-demo:
	$(PY) -m verifier.cli demo --out runs/demo

eval-example:
	$(PY) scripts/tooling/make_example_records.py
	$(PY) -m eval.replay --runs eval/results/example/runs \
		--out eval/results/example --synthetic

contracts-build:
	cd contracts && forge build

contracts-test:
	cd contracts && forge test -vv
