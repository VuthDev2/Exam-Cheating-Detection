"""Stage 8.4-J: monitoring session service tests."""

import threading
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, event as sa_event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.models import Base, User
from api.models.exam import Exam
from api.models.exam_session import ExamSession
from api.models.participant import Participant
from api.security import hash_password
from api.services.monitoring_session_service import (
    IneligibleParticipantError,
    MonitoringSessionService,
)
from api.services.participant_service import ParticipantService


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


class MonitoringSessionServiceTests(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )
        self.session = self.Session()

        self.admin_id = str(uuid.uuid4())
        self.supervisor_id = str(uuid.uuid4())
        self.student_id = str(uuid.uuid4())
        self.inactive_student_id = str(uuid.uuid4())
        self.session.add_all(
            [
                User(
                    id=self.admin_id,
                    email="admin@example.com",
                    full_name="Admin",
                    password_hash=hash_password("password123"),
                    role="administrator",
                    status="active",
                ),
                User(
                    id=self.supervisor_id,
                    email="supervisor@example.com",
                    full_name="Supervisor",
                    password_hash=hash_password("password123"),
                    role="supervisor",
                    status="active",
                ),
                User(
                    id=self.student_id,
                    email="student@example.com",
                    full_name="Student",
                    password_hash=hash_password("password123"),
                    role="student",
                    status="active",
                ),
                User(
                    id=self.inactive_student_id,
                    email="inactive@example.com",
                    full_name="Inactive",
                    password_hash=hash_password("password123"),
                    role="student",
                    status="disabled",
                ),
            ]
        )
        self.session.commit()

        exam = Exam(
            title="Exam",
            duration_minutes=60,
            created_by=self.supervisor_id,
        )
        self.session.add(exam)
        self.session.commit()

        now = datetime.now(timezone.utc)
        exam_session = ExamSession(
            exam_id=exam.id,
            scheduled_start=now - timedelta(minutes=5),
            scheduled_end=now + timedelta(hours=1),
            status="running",
        )
        self.session.add(exam_session)
        self.session.commit()

        self.exam_session_id = exam_session.id

        participant = Participant(
            exam_session_id=exam_session.id,
            student_id=self.student_id,
            join_status="joined",
            joined_at=now,
        )
        self.session.add(participant)
        self.session.commit()
        self.participant_id = participant.id

        self.service = MonitoringSessionService()
        self.session.close()

    def tearDown(self):
        self.engine.dispose()

    def _session(self):
        return self.Session()

    def test_create_eligible(self):
        session = self._session()
        ms = self.service.create(
            session, participant_id=self.participant_id
        )
        session.commit()
        self.assertIsNotNone(ms.id)
        self.assertEqual(ms.status, "pending")
        self.assertEqual(ms.calibration_status, "not_started")
        session.close()

    def test_get_or_create_repeated(self):
        session = self._session()
        first, created1 = self.service.get_or_create(
            session, participant_id=self.participant_id
        )
        session.commit()
        second, created2 = self.service.get_or_create(
            session, participant_id=self.participant_id
        )
        session.commit()
        self.assertTrue(created1)
        self.assertFalse(created2)
        self.assertEqual(first.id, second.id)
        session.close()

    def test_unique_participant_constraint(self):
        session = self._session()
        self.service.create(session, participant_id=self.participant_id)
        session.commit()
        with self.assertRaises(Exception):
            self.service.create(session, participant_id=self.participant_id)
            session.flush()
        session.rollback()
        session.close()

    def test_concurrent_creation(self):
        results = []
        db_lock = threading.Lock()

        def worker():
            s = self.Session()
            try:
                with db_lock:
                    ms, created = self.service.get_or_create(
                        s, participant_id=self.participant_id
                    )
                    s.commit()
                results.append((ms.id, created))
            except Exception as error:
                s.rollback()
                results.append(error)
            finally:
                s.close()

        threads = [threading.Thread(target=worker) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        ids = [r[0] for r in results if isinstance(r, tuple)]
        self.assertEqual(len(ids), 5)
        self.assertEqual(len(set(ids)), 1)

    def test_unassigned_participant(self):
        session = self._session()
        with self.assertRaises(IneligibleParticipantError):
            self.service.create(session, participant_id=str(uuid.uuid4()))
        session.close()

    def test_inactive_student(self):
        session = self._session()
        # create participant for inactive student
        participant = Participant(
            exam_session_id=self.exam_session_id,
            student_id=self.inactive_student_id,
            join_status="joined",
            joined_at=datetime.now(timezone.utc),
        )
        session.add(participant)
        session.commit()
        with self.assertRaises(IneligibleParticipantError):
            self.service.create(session, participant_id=participant.id)
        session.close()

    def test_unjoined_participant(self):
        session = self._session()
        participant = session.get(Participant, self.participant_id)
        participant.join_status = "invited"
        session.commit()
        with self.assertRaises(IneligibleParticipantError):
            self.service.create(session, participant_id=participant.id)
        session.close()

    def test_submitted_participant(self):
        session = self._session()
        participant = session.get(Participant, self.participant_id)
        participant.join_status = "submitted"
        participant.submitted_at = datetime.now(timezone.utc)
        session.commit()
        with self.assertRaises(IneligibleParticipantError):
            self.service.create(session, participant_id=participant.id)
        session.close()

    def test_absent_participant(self):
        session = self._session()
        participant = session.get(Participant, self.participant_id)
        participant.join_status = "absent"
        session.commit()
        with self.assertRaises(IneligibleParticipantError):
            self.service.create(session, participant_id=participant.id)
        session.close()

    def test_cancelled_exam_session(self):
        session = self._session()
        exam_session = session.get(ExamSession, self.exam_session_id)
        exam_session.status = "cancelled"
        session.commit()
        with self.assertRaises(IneligibleParticipantError):
            self.service.create(session, participant_id=self.participant_id)
        session.close()

    def test_finished_exam_session(self):
        session = self._session()
        exam_session = session.get(ExamSession, self.exam_session_id)
        exam_session.status = "finished"
        session.commit()
        with self.assertRaises(IneligibleParticipantError):
            self.service.create(session, participant_id=self.participant_id)
        session.close()

    def test_valid_status_transition(self):
        session = self._session()
        ms = self.service.create(session, participant_id=self.participant_id)
        session.commit()
        updated = self.service.update_status(
            session, ms, status="connecting"
        )
        session.commit()
        self.assertEqual(updated.status, "connecting")
        session.close()

    def test_invalid_status_transition(self):
        from api.services.exam_service import InvalidStatusTransitionError

        session = self._session()
        ms = self.service.create(session, participant_id=self.participant_id)
        session.commit()
        with self.assertRaises(InvalidStatusTransitionError):
            self.service.update_status(session, ms, status="monitoring")
        session.rollback()
        session.close()

    def test_list_for_exam_session(self):
        session = self._session()
        ms = self.service.create(session, participant_id=self.participant_id)
        session.commit()
        items = self.service.list_for_exam_session(
            session, self.exam_session_id
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].id, ms.id)
        session.close()

    def test_caller_owned_transaction(self):
        session = self._session()
        ms = self.service.create(session, participant_id=self.participant_id)
        session.commit()
        other = self._session()
        found = other.get(type(ms), ms.id)
        self.assertIsNotNone(found)
        other.close()
        session.close()

    def test_rollback_behavior(self):
        session = self._session()
        ms = self.service.create(session, participant_id=self.participant_id)
        session.flush()
        user = session.get(User, self.student_id)
        user.full_name = "Rolled Back Name"
        session.rollback()
        self.assertFalse(session.in_transaction())
        session.close()

    def test_history_preservation(self):
        session = self._session()
        ms = self.service.create(session, participant_id=self.participant_id)
        session.commit()
        ms_id = ms.id
        # Repeated get-or-create returns same row.
        same, created = self.service.get_or_create(
            session, participant_id=self.participant_id
        )
        session.commit()
        self.assertFalse(created)
        self.assertEqual(same.id, ms_id)
        session.close()



    def test_unrelated_change_survives_conflict(self):
        session = self._session()
        ms = self.service.create(session, participant_id=self.participant_id)
        session.flush()

        user = session.get(User, self.student_id)
        user.full_name = "Pending Unrelated Change"

        with self.assertRaises(Exception):
            self.service.create(session, participant_id=self.participant_id)

        # The unrelated change is still committable.
        session.commit()
        other = self._session()
        reloaded = other.get(User, self.student_id)
        self.assertEqual(reloaded.full_name, "Pending Unrelated Change")
        other.close()
        session.close()

    def test_get_or_create_preserves_unrelated_change(self):
        session = self._session()
        first, _ = self.service.get_or_create(
            session, participant_id=self.participant_id
        )
        session.flush()

        user = session.get(User, self.student_id)
        user.full_name = "Preserved By GetOrCreate"

        same, created = self.service.get_or_create(
            session, participant_id=self.participant_id
        )
        self.assertFalse(created)
        self.assertEqual(same.id, first.id)

        session.commit()
        other = self._session()
        reloaded = other.get(User, self.student_id)
        self.assertEqual(reloaded.full_name, "Preserved By GetOrCreate")
        other.close()
        session.close()

    def test_create_conflict_preserves_outer_transaction(self):
        session = self._session()
        self.service.create(session, participant_id=self.participant_id)
        session.flush()

        user = session.get(User, self.student_id)
        user.full_name = "Outer Transaction Value"

        with self.assertRaises(Exception):
            self.service.create(session, participant_id=self.participant_id)

        # Session remains usable.
        check = session.get(User, self.student_id)
        self.assertIsNotNone(check)
        session.rollback()
        session.close()

    def test_session_usable_after_savepoint_rollback(self):
        session = self._session()
        self.service.create(session, participant_id=self.participant_id)
        session.flush()

        try:
            self.service.create(session, participant_id=self.participant_id)
        except Exception:
            pass

        # A new unrelated change can still be made and committed.
        user = session.get(User, self.student_id)
        user.full_name = "After Savepoint Rollback"
        session.commit()

        other = self._session()
        reloaded = other.get(User, self.student_id)
        self.assertEqual(reloaded.full_name, "After Savepoint Rollback")
        other.close()
        session.close()

    def test_caller_can_roll_back_entire_outer_transaction(self):
        session = self._session()
        self.service.create(session, participant_id=self.participant_id)
        session.flush()

        user = session.get(User, self.student_id)
        user.full_name = "Will Be Rolled Back"

        try:
            self.service.create(session, participant_id=self.participant_id)
        except Exception:
            pass

        session.rollback()
        other = self._session()
        reloaded = other.get(User, self.student_id)
        self.assertNotEqual(reloaded.full_name, "Will Be Rolled Back")
        other.close()
        session.close()

if __name__ == "__main__":
    unittest.main()
