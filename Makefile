# CivicShield — all AWS commands use the civicshield profile in ap-south-1.
export AWS_PROFILE := civicshield
export AWS_REGION := ap-south-1
export AWS_PAGER :=
export PATH := $(HOME)/.local/bin:$(HOME)/.local/node/bin:$(PATH)

# Absolute tool paths (macOS make 3.81 ignores the exported PATH for direct execs)
BIN := $(HOME)/.local/bin
UV := $(BIN)/uv
AWS := $(BIN)/aws
CDK := $(BIN)/cdk
VENV := .venv
PY := $(VENV)/bin/python
ACCOUNT = $$($(AWS) sts get-caller-identity --query Account --output text)

.PHONY: help setup test cost preflight bootstrap

help:
	@echo "make setup      - create .venv (Python 3.12 via uv) and install dev deps"
	@echo "make preflight  - Phase 0 read-only account checks"
	@echo "make cost       - month-to-date cost report (credits excluded)"
	@echo "make bootstrap  - cdk bootstrap ap-south-1 (one-time)"
	@echo "Later phases add: deploy-data, train-local, train, deploy, sim, cycle, demo-on, demo-off, destroy"

setup:
	$(UV) venv --python 3.12 $(VENV)
	$(UV) pip install --python $(PY) -r requirements-dev.txt

test:
	$(PY) -m pytest -q

cost:
	$(PY) scripts/cost_report.py

preflight:
	$(AWS) sts get-caller-identity
	$(AWS) configure get region
	$(AWS) budgets describe-budgets --account-id $(ACCOUNT) \
	  --query 'Budgets[].[BudgetName,BudgetLimit.Amount]' --output text
	$(AWS) cloudformation describe-stacks --stack-name CDKToolkit --query 'Stacks[0].StackStatus' --output text

bootstrap:
	$(CDK) bootstrap aws://$(ACCOUNT)/ap-south-1 \
	  --tags project=civicshield --tags env=demo --tags owner=faisal
