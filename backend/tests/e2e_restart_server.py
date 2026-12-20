"""Test-only backend server for the process-restart recovery test.

Uses only the dedicated E2E database. Binds to a caller-provided port so
the test does not collide with the Playwright web servers (8000/3000).
Optionally records every worker construction to a JSON-lines file so the
test can prove that no extra worker was created after restart.
"""

import argparse
import json
import os
import sys
import threading
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(TESTS_DIR))

from e2e_support import (  # noqa: E402
    load_e2e_database_url,
    verify_e2e_database_identity,
)

database_url = verify_e2e_database_identity(load_e2e_database_url())

os.environ["DATABASE_URL"] = database_url
os.environ.setdefault(
    "JWT_SECRET", "e2e-test-jwt-secret-at-least-32-characters-long"
)
os.environ.pop("POSTGRES_TEST_DATABASE_URL", None)

import uvicorn  # noqa: E402

from api.main import create_app  # noqa: E402
from e2e_support import make_e2e_settings  # noqa: E402
from tests.api_integration_support import FakeWorker  # noqa: E402


def _parse_args(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--worker-log", default=None)
    return parser.parse_args(argv)


def _worker_factory(worker_log):
    lock = threading.Lock()

    def factory(monitoring_session_id, **kwargs):
        if worker_log:
            record = {
                "event": "worker_constructed",
                "pid": os.getpid(),
                "monitoring_session_id": monitoring_session_id,
                "worker_instance_id": kwargs.get("worker_instance_id"),
            }
            with lock, open(worker_log, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(record) + "\n")
                handle.flush()
        worker = FakeWorker()
        worker.worker_instance_id = kwargs.get("worker_instance_id")
        worker.worker_generation = kwargs.get("worker_generation")
        return worker

    return factory


def main(argv=None):
    args = _parse_args(argv)
    settings = make_e2e_settings()
    app = create_app(settings)
    app.state.worker_factory = _worker_factory(args.worker_log)
    print(
        json.dumps(
            {
                "event": "restart_server_starting",
                "pid": os.getpid(),
                "port": args.port,
            }
        ),
        flush=True,
    )
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=args.port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
