.PHONY: install dev run app test lint seed postgres clean docs

install:            ## Install runtime dependencies
	pip install -r requirements.txt

dev:                ## Install runtime + dev tooling
	pip install -r requirements-dev.txt

app:                ## Launch the Streamlit UI on http://localhost:8501
	streamlit run app/streamlit_app.py

run:                ## Run the full pipeline and write CSV + PDF reports to ./reports
	python -m accelerator.cli run

test:               ## Unit + integration tests
	python -m pytest -q

lint:
	ruff check accelerator app tests scripts

seed:               ## Rebuild the reproducible sample estates
	python -m accelerator.cli seed

postgres:           ## Start PostgreSQL in Docker and load the CRM sample with native types
	docker compose up -d postgres && sleep 5 && python scripts/seed_postgres.py

docs:               ## Regenerate data-driven docs (compatibility matrix, sample report)
	python scripts/generate_docs.py

clean:
	rm -rf data reports .pytest_cache spark-warehouse metastore_db
