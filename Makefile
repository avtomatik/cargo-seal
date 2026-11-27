.PHONY: install test lint db fixtures validate ingest serve report scheduler showcase
install:
	uv sync --extra dev
test:
	uv run --extra dev pytest
lint:
	uv run --extra dev ruff check .
db:
	uv run cargo-seal db upgrade
fixtures:
	uv run cargo-seal fixtures
validate:
	uv run cargo-seal validate fixtures/forms/*.xlsx
ingest: db
	uv run cargo-seal ingest fixtures/forms/*.xlsx
serve: db
	uv run cargo-seal serve
report: db
	uv run cargo-seal report
scheduler: db
	uv run cargo-seal scheduler
showcase:
	./ops/scripts/showcase.sh
