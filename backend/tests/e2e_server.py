"""Run the FastAPI backend for isolated end-to-end testing."""

import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(TESTS_DIR))

# Validate and load the dedicated E2E database before importing app code.
from e2e_support import load_e2e_database_url, validate_e2e_database_url

database_url = validate_e2e_database_url(load_e2e_database_url())

os.environ["DATABASE_URL"] = database_url
os.environ.setdefault(
    "JWT_SECRET", "e2e-test-jwt-secret-at-least-32-characters-long"
)
os.environ.pop("POSTGRES_TEST_DATABASE_URL", None)

import uvicorn

from api.main import create_app
from e2e_support import make_e2e_settings, e2e_fake_worker_factory


def main():
    settings = make_e2e_settings()
    app = create_app(settings)
    app.state.worker_factory = e2e_fake_worker_factory()
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=8000,
        log_level="info",
    )


if __name__ == "__main__":
    main()
