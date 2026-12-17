# Exam Monitoring Platform

## Backend setup

Requirements:

- Python 3.12
- A virtual environment in `backend/.venv`

Create and activate the virtual environment, then install dependencies:

```bash
cd backend
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
```

Run backend tests:

```bash
cd backend
env -u DATABASE_URL .venv/bin/python -m unittest discover -s tests
```

Compile check:

```bash
cd backend
.venv/bin/python -m compileall api monitoring alembic tests
```

Start the backend API:

```bash
cd backend
.venv/bin/python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Health check:

```bash
curl http://127.0.0.1:8000/api/v1/health
```

## Frontend setup

Requirements:

- Node.js 22 or compatible
- npm 10 or compatible

Install dependencies and run checks:

```bash
cd frontend
npm install
npm run typecheck
npm run lint
npm run test
npm run build
```

Start the frontend development server:

```bash
cd frontend
npm run dev
```

The frontend uses `/api/v1` by default. Set `NEXT_PUBLIC_API_BASE_URL` to point to a different backend.

## PostgreSQL integration tests

PostgreSQL integration tests are optional and disabled by default.

Requirements:

- `POSTGRES_TEST_DATABASE_URL` must point to a disposable PostgreSQL database.
- The database name must contain `_test`.
- `ALLOW_DESTRUCTIVE_POSTGRES_TESTS` must be set to `true`.
- The test URL is validated before use. It never falls back to `DATABASE_URL`.
- No production-looking database URL is accepted.

Example shell setup:

```bash
cd backend
set -a
. ./.env
set +a
```

The `.env` file is not loaded automatically. Export test variables explicitly in the shell before running tests. Do not enable destructive PostgreSQL tests unless the target database is disposable.

Warning: destructive PostgreSQL tests modify the configured test database. Use only a database that can be safely reset.
```