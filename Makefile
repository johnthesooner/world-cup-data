# Standard targets — the same verbs in every repo.
PKG ?= worldcup

.PHONY: help setup install lint fmt typecheck test check run build report

help: ## List targets
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
	  | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-12s\033[0m %s\n",$$1,$$2}'

setup: ## Create .venv and install the project + dev tools
	python3 -m venv .venv && ./.venv/bin/pip install -U pip && ./.venv/bin/pip install -e ".[dev]"

install: ## Install the project + dev tools into the active environment
	pip install -e ".[dev]"

lint: ## Lint with ruff
	ruff check .

fmt: ## Auto-format and auto-fix
	ruff format . && ruff check --fix .

typecheck: ## Type-check with mypy
	mypy $(PKG)

test: ## Run the test suite
	pytest -q

check: lint typecheck test ## Run all quality gates (mirrors CI)

run: ## Build the SQLite DB and generate reports (full pipeline)
	$(PKG) build && $(PKG) report

build: ## Build the SQLite database from the pinned dataset
	$(PKG) build

report: ## Generate the Markdown/PDF/HTML reports
	$(PKG) report
