PY := .venv/bin/python
# This machine's shell exports a ROS PYTHONPATH that breaks pytest plugin loading, so tests clear it.
CLEAN_ENV := env -u PYTHONPATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1

.PHONY: install samples test demo dev check-model smoke ui dev-ui

install:
	python3 -m venv .venv && .venv/bin/pip install -r backend/requirements-dev.txt
	cd frontend && npm install

ui:                 ## build the React screens into backend/app/static (FastAPI then serves them)
	cd frontend && npm run build

dev-ui:             ## screens with hot reload at http://localhost:5173 (needs `make dev` running too)
	cd frontend && npm run dev

samples:            ## regenerate the sample invoice PDFs from the dataset
	cd backend && ../$(PY) -m app.seed.make_invoices

test:               ## rule unit tests, extraction tests, scenario matrix, API tests (no network)
	cd backend && $(CLEAN_ENV) ../$(PY) -m pytest

demo:               ## run all ten samples in order on a fresh database and print every stage
	cd backend && ../$(PY) -m app.cli demo

dev:                ## the app at http://localhost:8000 (run `make ui` once first; API docs at /docs)
	cd backend && DATA_DIR=../.data ADMIN_TOKEN=$${ADMIN_TOKEN:-demo} ../$(PY) -m uvicorn app.main:app --reload --port 8000

check-model:        ## one small call to the model in backend/.env: proves the key and the model name
	cd backend && ../$(PY) -m app.cli check

smoke:              ## S-01 and S-03 read by the real model, no fallback (uses two of the day's free requests)
	cd backend && ../$(PY) -m app.cli run S-01 S-03 --mode model
