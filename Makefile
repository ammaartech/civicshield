# Thin wrapper for macOS/Linux. All logic lives in tasks.py so Windows
# teammates get identical behaviour with `py tasks.py <task>` (no make needed).
PYTHON ?= python3
# Extra arguments for a task, e.g. make invoke ARGS="--scenario clear --repeat 5"
ARGS ?=
TASKS := help setup test lint fmt cost preflight bootstrap scan-secrets check-commit-msg \
         build-graph synth diff seed deploy-data \
         train evaluate train-sagemaker upload-model deploy-ml invoke \
         deploy-pipeline cycle demo-on demo-off simulate subscribe alert-sender sim-setup sim \
         api-key deploy-api web-build deploy-web web-dev vercel-config url deploy deploy-monitoring \
         destroy teardown-check diagram build-cells

.PHONY: $(TASKS)
.DEFAULT_GOAL := help

help:
	@$(PYTHON) tasks.py

$(filter-out help,$(TASKS)):
	@$(PYTHON) tasks.py $@ $(ARGS)
