"""Stage 8.3-G: monitoring event persistence service tests.

Uses an isolated in-memory SQLite database, torn down per test.
SQLite has its foreign keys switched ON here with
PRAGMA foreign_keys=ON, so the database enforces them. These tests check service behavior only. They do
not prove PostgreSQL-specific behavior: real constraint
semantics rest on the existing PostgreSQL checks (Stage 8.3-E3)
and must be re-verified there if behavior ever depends on them.

Transaction ownership is checked directly: roll back after a
successful service call and prove the rows are gone. That can
only happen if the service did not commit. The same file proves
the service does not close the session by reusing it after
create_events().
"""

import unittest
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, event as sa_event, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

import api.models as models  # noqa: F401  (registers all tables)
from api.models import (
    Base,
    Exam,
    ExamSession,
    MonitoringEvent,
    MonitoringSession,
    Participant,
    User,
)
from api.services.monitoring_event_service import (
    MonitoringEventService,
    MonitoringSessionNotFoundError,
)
from api.models.supervisor_review import SupervisorReview

OCCURRED = datetime(2026, 12, 15, 10, 30, 0, tzinfo=timezone.utc)


def make_engine():
    engine = create_engine("sqlite://")

    @sa_event.listens_for(engine, "connect")
    def _enable_fk(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine


class ServiceTestCase(unittest.TestCase):

    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False)
        self.session = self.Session()
        self.service = MonitoringEventService()
        self.session_id = self._make_session_with_parents()
        self.session.commit()
        self.session_id = str(self.session_id)

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def _make_session_with_parents(self):
        user = User(
            id=str(uuid.uuid4()), email="student@example.com",
            full_name="Student", password_hash="hash",
            role="student")
        self.session.add(user)
        self.session.flush()
        exam = Exam(
            id=str(uuid.uuid4()), title="Exam", duration_minutes=60,
            created_by=user.id)
        self.session.add(exam)
        self.session.flush()
        scheduled_start = datetime(
            2026, 12, 15, 9, 0, tzinfo=timezone.utc)
        exam_session = ExamSession(
            id=str(uuid.uuid4()), exam_id=exam.id,
            scheduled_start=scheduled_start,
            scheduled_end=scheduled_start + timedelta(hours=2))
        self.session.add(exam_session)
        self.session.flush()
        participant = Participant(
            id=str(uuid.uuid4()), exam_session_id=exam_session.id,
            student_id=user.id)
        self.session.add(participant)
        self.session.flush()
        monitoring_session = MonitoringSession(
            id=str(uuid.uuid4()), participant_id=participant.id)
        self.session.add(monitoring_session)
        self.session.flush()
        return monitoring_session.id

    def record(self, **overrides):
        values = {
            "id": str(uuid.uuid4()),
            "event_type": "NO_FACE_DETECTED",
            "description": "No face detected in the camera frame.",
            "confidence": None,
            "face_count": 0,
            "occurred_at": OCCURRED,
        }
        values.update(overrides)
        return values

    def event_count(self):
        return len(list(self.session.scalars(
            select(MonitoringEvent))))


class PersistTests(ServiceTestCase):

    def test_persist_one_valid_event(self):
        events = self.service.create_events(
            self.session, self.session_id, self.record())
        self.assertEqual(len(events), 1)
        self.assertIsNotNone(events[0].id)
        self.assertEqual(str(events[0].id), events[0].id)
        self.assertEqual(
            events[0].monitoring_session_id, self.session_id)
        self.session.commit()
        self.assertEqual(self.event_count(), 1)

    def test_persist_multiple_events(self):
        records = [
            self.record(),
            self.record(event_type="MULTIPLE_FACES", face_count=2),
            self.record(event_type="HEAD_ORIENTATION_CHANGE",
                        face_count=1),
        ]
        events = self.service.create_events(
            self.session, self.session_id, records)
        self.assertEqual(len(events), 3)
        self.assertEqual(
            [e.event_type for e in events],
            ["NO_FACE_DETECTED", "MULTIPLE_FACES",
             "HEAD_ORIENTATION_CHANGE"])
        self.session.commit()
        self.assertEqual(self.event_count(), 3)

    def test_preserve_event_type_and_description(self):
        events = self.service.create_events(
            self.session, self.session_id,
            self.record(
                event_type="CUSTOM_EVENT",
                description="Custom description here."))
        self.assertEqual(events[0].event_type, "CUSTOM_EVENT")
        self.assertEqual(
            events[0].description, "Custom description here.")
        self.session.commit()
        stored = self.session.scalars(
            select(MonitoringEvent)).first()
        self.assertEqual(stored.event_type, "CUSTOM_EVENT")
        self.assertEqual(
            stored.description, "Custom description here.")

    def test_preserve_confidence_and_face_count(self):
        events = self.service.create_events(
            self.session, self.session_id,
            self.record(confidence=0.75, face_count=3))
        self.assertEqual(events[0].confidence, 0.75)
        self.assertEqual(events[0].face_count, 3)
        self.assertIsInstance(events[0].face_count, int)
        self.session.commit()
        stored = self.session.scalars(
            select(MonitoringEvent)).first()
        self.assertEqual(stored.confidence, 0.75)
        self.assertEqual(stored.face_count, 3)

    def test_none_confidence_and_face_count_stay_none(self):
        events = self.service.create_events(
            self.session, self.session_id,
            self.record(confidence=None, face_count=None))
        self.assertIsNone(events[0].confidence)
        self.assertIsNone(events[0].face_count)
        self.session.commit()
        stored = self.session.scalars(
            select(MonitoringEvent)).first()
        self.assertIsNone(stored.confidence)
        self.assertIsNone(stored.face_count)

    def test_preserve_explicit_occurred_at(self):
        events = self.service.create_events(
            self.session, self.session_id,
            self.record(occurred_at=OCCURRED))
        self.assertEqual(events[0].occurred_at, OCCURRED)
        self.session.commit()
        stored = self.session.scalars(
            select(MonitoringEvent)).first()
        self.assertEqual(
            stored.occurred_at.replace(tzinfo=timezone.utc), OCCURRED)

    def test_occurred_at_supplied_when_omitted(self):
        record = self.record()
        record.pop("occurred_at")
        before = datetime.now(timezone.utc)
        events = self.service.create_events(
            self.session, self.session_id, record)
        after = datetime.now(timezone.utc)
        self.assertIsNotNone(events[0].occurred_at)
        occurred = events[0].occurred_at
        if occurred.tzinfo is None:
            occurred = occurred.replace(tzinfo=timezone.utc)
        self.assertGreaterEqual(occurred, before)
        self.assertLessEqual(occurred, after)

    def test_accepts_uuid_object_session_id(self):
        events = self.service.create_events(
            self.session, uuid.UUID(self.session_id), self.record())
        self.assertEqual(
            events[0].monitoring_session_id, self.session_id)

    def test_supplied_canonical_id_is_preserved(self):
        supplied = str(uuid.uuid4())
        events = self.service.create_events(
            self.session, self.session_id, self.record(id=supplied))
        self.assertEqual(events[0].id, supplied)
        self.session.commit()
        self.session.expunge_all()
        stored = self.session.scalars(
            select(MonitoringEvent)).first()
        self.assertEqual(stored.id, supplied)
        self.assertIsInstance(stored.id, str)

    def test_uuid_object_id_is_accepted(self):
        supplied = uuid.uuid4()
        events = self.service.create_events(
            self.session, self.session_id,
            self.record(id=supplied))
        self.assertEqual(events[0].id, str(supplied))

    def test_event_id_alias_is_accepted(self):
        supplied = str(uuid.uuid4())
        record = self.record()
        record.pop("id")
        record["event_id"] = supplied
        events = self.service.create_events(
            self.session, self.session_id, record)
        self.assertEqual(events[0].id, supplied)

    def test_matching_id_and_alias_are_accepted(self):
        supplied = str(uuid.uuid4())
        events = self.service.create_events(
            self.session, self.session_id,
            self.record(id=supplied, event_id=supplied))
        self.assertEqual(events[0].id, supplied)

    def test_missing_id_still_generates_a_fresh_id(self):
        record = self.record()
        record.pop("id")
        events = self.service.create_events(
            self.session, self.session_id, record)
        self.assertIsInstance(events[0].id, str)
        uuid.UUID(events[0].id)  # must parse as a UUID

    def test_two_different_ids_create_two_distinct_events(self):
        first = str(uuid.uuid4())
        second = str(uuid.uuid4())
        events = self.service.create_events(
            self.session, self.session_id,
            [self.record(id=first), self.record(id=second)])
        self.assertEqual([e.id for e in events], [first, second])
        self.session.commit()
        self.assertEqual(self.event_count(), 2)

    def test_repeated_id_cannot_create_a_second_row(self):
        supplied = str(uuid.uuid4())
        first = self.service.create_events(
            self.session, self.session_id,
            self.record(id=supplied,
                        description="First write."))
        self.session.commit()
        second = self.service.create_events(
            self.session, self.session_id,
            self.record(id=supplied,
                        description="Changed text."))
        self.assertEqual(len(second), 1)
        self.assertEqual(second[0].id, supplied)
        # The first write wins. The stored row does not change.
        self.assertEqual(second[0].description, "First write.")
        self.session.commit()
        self.assertEqual(self.event_count(), 1)
        self.session.expunge_all()
        stored = self.session.scalars(
            select(MonitoringEvent)).first()
        self.assertEqual(stored.description, "First write.")

    def test_same_id_twice_in_one_batch_writes_one_row(self):
        supplied = str(uuid.uuid4())
        events = self.service.create_events(
            self.session, self.session_id,
            [self.record(id=supplied), self.record(id=supplied)])
        self.assertEqual(len(events), 2)
        self.assertIs(events[0], events[1])
        self.session.commit()
        self.assertEqual(self.event_count(), 1)


class ValidationTests(ServiceTestCase):

    def test_reject_invalid_confidence(self):
        for bad in (1.5, -0.1, True, "high"):
            with self.subTest(confidence=bad):
                with self.assertRaises(ValueError):
                    self.service.create_events(
                        self.session, self.session_id,
                        self.record(confidence=bad))
        self.assertEqual(self.event_count(), 0)

    def test_reject_negative_face_count(self):
        for bad in (-1, 1.5, True, "two"):
            with self.subTest(face_count=bad):
                with self.assertRaises(ValueError):
                    self.service.create_events(
                        self.session, self.session_id,
                        self.record(face_count=bad))
        self.assertEqual(self.event_count(), 0)

    def test_reject_missing_required_fields(self):
        for field in ("event_type", "description"):
            record = self.record()
            record.pop(field)
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    self.service.create_events(
                        self.session, self.session_id, record)
        with self.assertRaises(ValueError):
            self.service.create_events(
                self.session, self.session_id,
                self.record(event_type="   "))
        with self.assertRaises(ValueError):
            self.service.create_events(
                self.session, self.session_id,
                self.record(description=""))
        self.assertEqual(self.event_count(), 0)

    def test_reject_invalid_monitoring_session_references(self):
        missing = str(uuid.uuid4())
        with self.assertRaises(MonitoringSessionNotFoundError):
            self.service.create_events(
                self.session, missing, self.record())
        with self.assertRaises(ValueError):
            self.service.create_events(
                self.session, "not-a-uuid", self.record())
        with self.assertRaises(ValueError):
            self.service.create_events(
                self.session, None, self.record())
        self.assertEqual(self.event_count(), 0)

    def test_reject_naive_and_non_utc_occurred_at(self):
        naive = datetime(2026, 12, 15, 10, 30, 0)
        with self.assertRaises(ValueError):
            self.service.create_events(
                self.session, self.session_id,
                self.record(occurred_at=naive))
        plus_two = datetime(
            2026, 12, 15, 12, 30, 0,
            tzinfo=timezone(timedelta(hours=2)))
        with self.assertRaises(ValueError):
            self.service.create_events(
                self.session, self.session_id,
                self.record(occurred_at=plus_two))
        self.assertEqual(self.event_count(), 0)

    def test_reject_empty_record_list(self):
        with self.assertRaises(ValueError):
            self.service.create_events(
                self.session, self.session_id, [])
        self.assertEqual(self.event_count(), 0)

    def test_batch_validates_all_before_writing(self):
        records = [
            self.record(),
            self.record(confidence=2.0),
        ]
        with self.assertRaises(ValueError):
            self.service.create_events(
                self.session, self.session_id, records)
        self.assertEqual(self.event_count(), 0)

    def test_reject_non_canonical_or_invalid_event_id(self):
        good = str(uuid.uuid4())
        bad_values = [
            "not-a-uuid",
            good.upper(),
            good.replace("-", ""),
            "{" + good + "}",
            " " + good,
            "",
            123,
            None,
        ]
        for bad in bad_values:
            with self.subTest(event_id=bad):
                with self.assertRaises(ValueError):
                    self.service.create_events(
                        self.session, self.session_id,
                        self.record(id=bad))
        self.assertEqual(self.event_count(), 0)

    def test_reject_conflicting_id_and_event_id(self):
        with self.assertRaises(ValueError):
            self.service.create_events(
                self.session, self.session_id,
                self.record(id=str(uuid.uuid4()),
                            event_id=str(uuid.uuid4())))
        self.assertEqual(self.event_count(), 0)

    def test_id_for_a_different_session_is_rejected(self):
        supplied = str(uuid.uuid4())
        self.service.create_events(
            self.session, self.session_id, self.record(id=supplied))
        self.session.commit()
        # Build a second monitoring session for a second student.
        other_user = User(
            id=str(uuid.uuid4()), email="other@example.com",
            full_name="Other", password_hash="hash", role="student")
        self.session.add(other_user)
        self.session.flush()
        participant = self.session.scalars(
            select(Participant)).first()
        other_participant = Participant(
            id=str(uuid.uuid4()),
            exam_session_id=participant.exam_session_id,
            student_id=other_user.id)
        self.session.add(other_participant)
        self.session.flush()
        other_session = MonitoringSession(
            id=str(uuid.uuid4()),
            participant_id=other_participant.id)
        self.session.add(other_session)
        self.session.commit()
        with self.assertRaises(ValueError):
            self.service.create_events(
                self.session, other_session.id,
                self.record(id=supplied))
        self.assertEqual(self.event_count(), 1)

    def test_unrelated_database_failure_still_propagates(self):
        # Force a database-level insert failure that has nothing
        # to do with the primary key. The service must not turn
        # this into a success or invent a row.
        self.session.execute(text(
            "CREATE TRIGGER boom_insert "
            "BEFORE INSERT ON monitoring_events "
            "WHEN NEW.event_type = 'BOOM' "
            "BEGIN SELECT RAISE(ABORT, 'forced failure'); END"
        ))
        self.session.commit()
        with self.assertRaises(SQLAlchemyError):
            self.service.create_events(
                self.session, self.session_id,
                self.record(event_type="BOOM"))
        self.session.rollback()
        self.assertEqual(self.event_count(), 0)


class TransactionOwnershipTests(ServiceTestCase):

    def test_service_does_not_commit(self):
        events = self.service.create_events(
            self.session, self.session_id, self.record())
        self.assertEqual(len(events), 1)
        # Caller rollback must undo the service work. That is
        # only possible when the service did not commit.
        self.session.rollback()
        self.assertEqual(self.event_count(), 0)
        # A second session sees nothing either.
        other = self.Session()
        try:
            self.assertEqual(
                len(list(other.scalars(select(MonitoringEvent)))), 0)
        finally:
            other.close()

    def test_service_does_not_close_session(self):
        self.service.create_events(
            self.session, self.session_id, self.record())
        self.session.commit()
        # The same session must still work for a second call.
        events = self.service.create_events(
            self.session, self.session_id, self.record())
        self.assertEqual(len(events), 1)
        self.session.commit()
        self.assertEqual(self.event_count(), 2)

    def test_caller_rollback_after_failure(self):
        events = self.service.create_events(
            self.session, self.session_id, self.record())
        # Force a flush failure the caller must recover from:
        # a second row with the same primary key.
        duplicate = MonitoringEvent(
            id=events[0].id,
            monitoring_session_id=self.session_id,
            event_type="MULTIPLE_FACES",
            description="Duplicate id row.",
            confidence=None,
            face_count=2,
            occurred_at=OCCURRED,
        )
        self.session.add(duplicate)
        with self.assertRaises(Exception):
            self.session.flush()
        # Caller owns recovery: rollback, then the session is
        # usable again and no partial work remains committed.
        self.session.rollback()
        self.assertEqual(self.event_count(), 0)
        recovered = self.service.create_events(
            self.session, self.session_id, self.record())
        self.assertEqual(len(recovered), 1)
        self.session.commit()
        self.assertEqual(self.event_count(), 1)


class ReviewOrderingTests(ServiceTestCase):
    def _add_events(self):
        base = OCCURRED
        records = [
            self.record(
                id=str(uuid.uuid4()),
                description="first",
                occurred_at=base,
            ),
            self.record(
                id=str(uuid.uuid4()),
                description="second",
                occurred_at=base + timedelta(seconds=1),
            ),
            self.record(
                id=str(uuid.uuid4()),
                description="third",
                occurred_at=base + timedelta(seconds=2),
            ),
        ]
        events = self.service.create_events(
            self.session, self.session_id, records
        )
        reviewer = self.session.scalar(select(User).limit(1))
        self.session.add(
            SupervisorReview(
                id=str(uuid.uuid4()),
                monitoring_session_id=self.session_id,
                monitoring_event_id=events[0].id,
                reviewer_id=reviewer.id,
                decision="no_issue",
                notes=None,
            )
        )
        self.session.commit()
        return events

    def _ids(self, items):
        return [item.id for item in items]

    def test_default_order_and_total_are_unchanged(self):
        events = self._add_events()
        items, total = self.service.list_events(
            self.session, self.session_id
        )
        self.assertEqual(total, 3)
        self.assertEqual(
            self._ids(items), [event.id for event in events]
        )

    def test_prioritize_unreviewed_moves_reviewed_events_last(self):
        events = self._add_events()
        items, total = self.service.list_events(
            self.session,
            self.session_id,
            prioritize_unreviewed=True,
        )
        self.assertEqual(total, 3)
        self.assertEqual(
            self._ids(items),
            [events[1].id, events[2].id, events[0].id],
        )

    def test_unreviewed_filter_excludes_reviewed_events(self):
        events = self._add_events()
        items, total = self.service.list_events(
            self.session,
            self.session_id,
            review_status="unreviewed",
            prioritize_unreviewed=True,
        )
        self.assertEqual(total, 2)
        self.assertEqual(
            self._ids(items), [events[1].id, events[2].id]
        )

    def test_reviewed_filter_returns_only_reviewed_events(self):
        events = self._add_events()
        items, total = self.service.list_events(
            self.session,
            self.session_id,
            review_status="reviewed",
        )
        self.assertEqual(total, 1)
        self.assertEqual(self._ids(items), [events[0].id])

    def test_invalid_review_status_is_rejected(self):
        with self.assertRaises(ValueError):
            self.service.list_events(
                self.session,
                self.session_id,
                review_status="invalid",
            )


if __name__ == "__main__":
    unittest.main()
