# Extra arguments for pytest, e.g. make test ARGS="-k regex"
ARGS ?=

.DEFAULT_GOAL := help
.PHONY: help install lint fix typecheck test coverage test-oldest docs docs-build check build clean

help: ## Show this list
	@echo "Usage: make <target>"
	@echo
	@awk -F ':.*## ' '/^[a-z-]+:.*## / {printf "  %-12s %s\n", $$1, $$2}' $(firstword $(MAKEFILE_LIST))

install: ## Create the virtual environment and install the dependencies
	uv sync

lint: ## Check the code with ruff
	uv run ruff check

fix: ## Fix what ruff can fix by itself
	uv run ruff check --fix

typecheck: ## Check the types with ty
	uv run ty check mongo_bakery

test: ## Run the tests, e.g. make test ARGS="-k regex"
	uv run pytest $(ARGS)

coverage: ## Run the tests and report the coverage, also in htmlcov/
	uv run coverage run -m pytest $(ARGS)
	uv run coverage report --show-missing
	uv run coverage html

test-oldest: ## Run the tests on the oldest versions supported of Python and pytest
	uv run --isolated --python 3.11 --with pytest==7.0.0 python -m pytest $(ARGS)

docs: ## Serve the documentation locally
	uv run --group docs mkdocs serve

docs-build: ## Build the documentation, failing on any warning
	uv run --group docs mkdocs build --strict

check: lint typecheck coverage test-oldest docs-build ## Run everything needed before a pull request (faster with -j)

build: ## Build the package in dist/
	uv build

clean: ## Remove caches, reports and builds
	rm -rf .pytest_cache .ruff_cache .mypy_cache htmlcov site dist .coverage
	find mongo_bakery tests -type d -name __pycache__ -prune -exec rm -rf {} +
