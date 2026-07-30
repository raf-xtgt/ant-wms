# Ant WMS - Backend Service

FastAPI server-side application for the Ant Warehouse Management System (WMS).

## Structure
- `app/`: Source code directory.
  - `config.py`: Application configuration powered by `pydantic-settings`.
  - `database.py`: SQLAlchemy database session setup (asynchronous).
  - `dependencies.py`: FastAPI route dependencies (auth, tenancy, db).
  - `models/`: SQLAlchemy ORM database models.
  - `schemas/`: Pydantic input/output schemas (v2).
  - `services/`: Business services layer.
  - `routers/`: API resource endpoints.
  - `scripts/`: One-off operational scripts (e.g. DataHub bootstrap).
- `migrations/`: Alembic database migration scripts.
- `tests/`: Integrated test suite.

## Setup Instructions

### 1. Create Virtual Environment and Install Dependencies
Ensure you have Python 3.11+ installed.
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure Environment Variables
Copy variables to `.env` or edit the existing one inside this folder. Key variables include:
- `DATABASE_URL`: Direct database connection string.
- `DATABASE_URL_POOLER`: Connection pooler string (e.g. pgBouncer).

### 3. Run Database Migrations
To upgrade the database to the latest schema:
```bash
alembic upgrade head
```

### 4. Run tests
To run the async pytest suite:
```bash
pytest tests/
```

### 5. Start Server
Run the FastAPI development server:
```bash
uvicorn app.main:app --reload --port 8000
```
Visit http://localhost:8000/docs to explore interactive Swagger documentation.

### 6. Bootstrap DataHub Metadata
Before any AI agent can run, DataHub needs the domains, glossary terms, dataset entities, tag
taxonomy, and ownership model the agents read from and write to. With `DATAHUB_GMS_URL` and
`DATAHUB_PAT` set in `.env` and a DataHub instance reachable at that URL:
```bash
python -m app.scripts.bootstrap_datahub
```
Safe to re-run anytime — every entity uses a deterministic URN, so re-running updates in place
instead of creating duplicates. See the module docstring in `app/scripts/bootstrap_datahub.py`
for the full phase list and a known environment constraint (agent registry registration is
skipped on DataHub server versions predating the `aiAgent` entity type).
