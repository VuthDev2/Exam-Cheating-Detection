"""Stage 8.5-C3: worker identity and status synchronization tests."""

import threading
import time
import unittest
import uuid
from unittest.mock import patch

from sqlalchemy import create_engine, event as sa_event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.dependencies as dependencies
from api.models import Base, User
from api.models.monitoring_session import MonitoringSession
from api.models.participant import Participant
from api.models.exam_session import ExamSession
from api.models.exam import Exam
from api.security import hash_password
from api.services.monitoring_session_service import MonitoringSessionService
from api.services.monitoring_session_status_service import (
    StatusUpdateResult,
    update_monitoring_session_status,
)


def make_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @sa_event.listens_for(engine, "connect")
    def _fk(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine


class StatusSyncTests(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )
        self.service = MonitoringSessionService()

        # Create a minimal monitoring session row.
        session = self.Session()
        creator_id = str(uuid.uuid4())
        session.add(
            User(
                id=creator_id,
                email=f"{creator_id}@example.com",
                full_name="Creator",
                password_hash=hash_password("password123"),
                role="supervisor",
                status="active",
            )
        )
        session.flush()
        exam = Exam(
            title="Exam", duration_minutes=30, created_by=creator_id
        )
        session.add(exam)
        session.flush()
        exam_session = ExamSession(
            exam_id=exam.id,
            scheduled_start=__import__("datetime").datetime.now(
                __import__("datetime").timezone.utc
            ),
            scheduled_end=__import__("datetime").datetime.now(
                __import__("datetime").timezone.utc
            )
            + __import__("datetime").timedelta(hours=1),
            status="running",
        )
        session.add(exam_session)
        session.flush()
        participant = Participant(
            exam_session_id=exam_session.id,
            student_id=str(uuid.uuid4()),
            join_status="joined",
        )
        # student user
        student = User(
            id=participant.student_id,
            email=f"{participant.student_id}@example.com",
            full_name="Student",
            password_hash=hash_password("password123"),
            role="student",
            status="active",
        )
        session.add(student)
        session.add(participant)
        session.flush()
        monitoring_session = self.service.get_or_create(
            session, participant_id=participant.id
        )[0]
        session.commit()
        self.monitoring_session_id = monitoring_session.id
        session.close()

        self._orig_engine = dependencies._engine
        self._orig_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = self.Session

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.engine.dispose()

    def _session(self):
        return self.Session()

    def _bind(self):
        session = self._session()
        ms = session.get(MonitoringSession, self.monitoring_session_id)
        worker_id = str(uuid.uuid4())
        generation = self.service.bind_worker(
            session, ms, worker_instance_id=worker_id
        )
        session.commit()
        session.close()
        return worker_id, generation

    def test_successful_conditional_update(self):
        worker_id, generation = self._bind()
        result = update_monitoring_session_status(
            self.Session,
            monitoring_session_id=self.monitoring_session_id,
            worker_instance_id=worker_id,
            worker_generation=generation,
            expected_statuses=("connecting",),
            new_status="calibrating",
        )
        self.assertEqual(result, StatusUpdateResult.SUCCESS)

        session = self._session()
        ms = session.get(MonitoringSession, self.monitoring_session_id)
        self.assertEqual(ms.status, "calibrating")
        session.close()

    def test_stale_worker_rejected(self):
        worker_id, generation = self._bind()
        result = update_monitoring_session_status(
            self.Session,
            monitoring_session_id=self.monitoring_session_id,
            worker_instance_id=str(uuid.uuid4()),
            worker_generation=generation,
            expected_statuses=("connecting",),
            new_status="calibrating",
        )
        self.assertEqual(result, StatusUpdateResult.STALE)

    def test_invalid_transition_rejected(self):
        worker_id, generation = self._bind()
        result = update_monitoring_session_status(
            self.Session,
            monitoring_session_id=self.monitoring_session_id,
            worker_instance_id=worker_id,
            worker_generation=generation,
            expected_statuses=("monitoring",),
            new_status="failed",
        )
        self.assertEqual(result, StatusUpdateResult.INVALID_TRANSITION)

    def test_generation_mismatch_rejected(self):
        worker_id, generation = self._bind()
        result = update_monitoring_session_status(
            self.Session,
            monitoring_session_id=self.monitoring_session_id,
            worker_instance_id=worker_id,
            worker_generation=generation + 1,
            expected_statuses=("connecting",),
            new_status="calibrating",
        )
        self.assertEqual(result, StatusUpdateResult.STALE)

    def test_idempotent_success(self):
        worker_id, generation = self._bind()
        update_monitoring_session_status(
            self.Session,
            monitoring_session_id=self.monitoring_session_id,
            worker_instance_id=worker_id,
            worker_generation=generation,
            expected_statuses=("connecting",),
            new_status="calibrating",
        )
        result = update_monitoring_session_status(
            self.Session,
            monitoring_session_id=self.monitoring_session_id,
            worker_instance_id=worker_id,
            worker_generation=generation,
            expected_statuses=("connecting",),
            new_status="calibrating",
        )
        self.assertEqual(result, StatusUpdateResult.SUCCESS)

    def test_not_found(self):
        result = update_monitoring_session_status(
            self.Session,
            monitoring_session_id=str(uuid.uuid4()),
            worker_instance_id=str(uuid.uuid4()),
            worker_generation=1,
            expected_statuses=("connecting",),
            new_status="calibrating",
        )
        self.assertEqual(result, StatusUpdateResult.NOT_FOUND)

    def test_independent_session(self):
        worker_id, generation = self._bind()
        outer = self._session()
        result = update_monitoring_session_status(
            self.Session,
            monitoring_session_id=self.monitoring_session_id,
            worker_instance_id=worker_id,
            worker_generation=generation,
            expected_statuses=("connecting",),
            new_status="calibrating",
        )
        self.assertEqual(result, StatusUpdateResult.SUCCESS)
        # Outer session should not see uncommitted changes from helper.
        outer.expire_all()
        ms = outer.get(MonitoringSession, self.monitoring_session_id)
        self.assertEqual(ms.status, "calibrating")
        outer.close()

    def test_transient_retry(self):
        worker_id, generation = self._bind()
        calls = {"count": 0}
        original = self.Session

        class FlakyFactory:
            def __call__(self):
                calls["count"] += 1
                if calls["count"] == 1:
                    session = original()
                    original_commit = session.commit

                    def failing_commit():
                        raise OperationalError(
                            "stmt", {}, Exception("transient")
                        )

                    session.commit = failing_commit
                    return session
                return original()

        with patch(
            "api.services.monitoring_session_status_service.time.sleep",
            return_value=None,
        ):
            result = update_monitoring_session_status(
                FlakyFactory(),
                monitoring_session_id=self.monitoring_session_id,
                worker_instance_id=worker_id,
                worker_generation=generation,
                expected_statuses=("connecting",),
                new_status="calibrating",
                max_attempts=2,
                retry_delays=(0.0,),
            )
        self.assertEqual(result, StatusUpdateResult.SUCCESS)

    def test_permanent_failure_no_retry(self):
        worker_id, generation = self._bind()
        calls = {"count": 0}

        class AlwaysFailFactory:
            def __call__(self):
                calls["count"] += 1
                session = self.Session() if False else None
                return None

        # Simpler: pass factory that raises ValueError on call.
        def failing_factory():
            calls["count"] += 1
            raise ValueError("bad")

        result = update_monitoring_session_status(
            failing_factory,
            monitoring_session_id=self.monitoring_session_id,
            worker_instance_id=worker_id,
            worker_generation=generation,
            expected_statuses=("connecting",),
            new_status="calibrating",
            max_attempts=3,
            retry_delays=(0.0,),
        )
        self.assertEqual(result, StatusUpdateResult.FAILED)
        self.assertEqual(calls["count"], 1)


if __name__ == "__main__":
    unittest.main()
