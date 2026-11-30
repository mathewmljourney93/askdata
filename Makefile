PY ?= python
MODEL ?= qwen2.5-coder:7b
BACKEND ?= ollama
export PYTHONPATH := src:.

.PHONY: install test eval eval-dry eval-bird up down serve bench-size

install:
	$(PY) -m pip install -e ".[dev]"

test:
	$(PY) -m pytest -q

# Real eval: OLLAMA_URL=http://localhost:11434 MODEL=qwen2.5-coder:7b make eval
eval:
	$(PY) -m evals.run --model $(MODEL) --backend $(BACKEND) --mode oneshot
	$(PY) -m evals.run --model $(MODEL) --backend $(BACKEND) --mode agent

eval-dry:
	$(PY) -m evals.run --model stub-flaky --mode oneshot
	$(PY) -m evals.run --model stub-flaky --mode agent

serve:
	$(PY) -m uvicorn askdata.api:app_factory --factory --reload

up:
	docker compose up --build

down:
	docker compose down

bench-size:
	$(PY) evals/fetch_benchmark.py bird --check
	$(PY) evals/fetch_benchmark.py spider --check

# BIRD mini-dev: BIRD_DIR=path/to/MINIDEV MODEL=qwen2.5-coder:7b make eval-bird  (resumable)
eval-bird:
	$(PY) -m evals.bird --bird-dir $(BIRD_DIR) --model $(MODEL) --backend $(BACKEND) --mode oneshot --resume
	$(PY) -m evals.bird --bird-dir $(BIRD_DIR) --model $(MODEL) --backend $(BACKEND) --mode agent --resume
