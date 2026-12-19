"""Test-only helper: create synthetic monitoring events in the E2E DB.

Usage:
  PYTHONPATH=tests .venv/bin/python tests/e2e_create_monitoring_events.py <monitoring_session_id>

Prints JSON with created event ids. Uses only the isolated E2E database.
"""
import json
import sys
from pathlib import Path
import uuid

BACKEND_DIR = Path(__file__).resolve().parents[1]
TESTS_DIR = BACKEND_DIR / "tests"
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(TESTS_DIR))

from e2e_support import verify_e2e_database_identity, make_e2e_session_factory
from api.services.monitoring_event_service import MonitoringEventService

EVENTS = [
    {
        "event_type": "NO_FACE_DETECTED",
        "description": "E2E synthetic observation: no face detected",
        "confidence": 0.9,
        "face_count": 0,
    },
    {
        "event_type": "MULTIPLE_FACES",
        "description": "E2E synthetic observation: multiple faces",
        "confidence": 0.8,
        "face_count": 2,
    },
    {
        "event_type": "HEAD_ORIENTATION_CHANGE",
        "description": "E2E synthetic observation: head orientation change",
        "confidence": 0.7,
        "face_count": 1,
    },
]


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: e2e_create_monitoring_events.py <monitoring_session_id>", file=sys.stderr)
        return 2
    monitoring_session_id = sys.argv[1]
    url = verify_e2e_database_identity()
    session_factory, engine = make_e2e_session_factory(url)
    session = session_factory()
    try:
        service = MonitoringEventService()
        records = []
        for item in EVENTS:
            records.append(dict(item, id=str(uuid.uuid4())))
        created = service.create_events(session, monitoring_session_id, records)
        session.commit()
        event_ids = [str(event.id) for event in created]
        print(json.dumps({"monitoring_session_id": monitoring_session_id, "event_ids": event_ids}))
        return 0
    except Exception as exc:
        session.rollback()
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        session.close()
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
