.PHONY: help sync test lint format

help:
	@echo "make sync     — install/update dependencies"
	@echo "make test     — run pytest"
	@echo "make lint     — run ruff linter and format checker"
	@echo "make format   — auto-format with ruff (run before pushing)"

sync:
	uv sync

test:
	uv run pytest tests/

lint:
	uv run ruff check src/ tests/
	uv run ruff format --check src/ tests/

format:
	uv run ruff format src/ tests/
