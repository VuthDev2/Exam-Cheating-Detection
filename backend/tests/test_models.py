"""Stage 8.3-E2: SQLAlchemy model structure tests.

These tests inspect metadata and create all tables on an
in-memory SQLite engine. UUID columns use Uuid(as_uuid=False)
so string ids work on SQLite and read back as strings. On
PostgreSQL the same type renders as native UUID, matching the
initial Alembic migration.
"""

import unittest
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import Uuid, create_engine, event as sa_event, inspect as sa_inspect, select
from sqlalchemy.orm import sessionmaker

import api.models as models
from api.models import (
    AuthSession,
    Base,
    Exam,
    ExamAnswer,
    ExamAttemptGrade,
    ExamGradeAuditLog,
    ExamQuestionGrade,
    ExamResult,
    ExamResultPublication,
    ExamAttempt,
    ExamQuestion,
    ExamQuestionCorrectAnswer,
    ExamQuestionOption,
    ExamSession,
    LoginAttempt,
    MonitoringEvent,
    MonitoringNoticeAcknowledgement,
    MonitoringDataAccessAudit,
    MonitoringSession,
    RetentionPolicy,
    Participant,
    SupervisorReview,
    User,
)

ALL_MODELS = [
        User, AuthSession, Exam, ExamAnswer,
    ExamAttempt,
    ExamAttemptGrade, ExamGradeAuditLog, ExamQuestion,
    ExamQuestionGrade, ExamResult, ExamResultPublication,
    ExamQuestionCorrectAnswer, ExamQuestionOption, ExamSession,
    Participant, MonitoringSession,
    MonitoringEvent, SupervisorReview, LoginAttempt,
    MonitoringNoticeAcknowledgement,
    MonitoringDataAccessAudit,
    RetentionPolicy,
]


def constraint_names(table, kind):
    return {
        c.name for c in table.constraints
        if isinstance(c, kind)
    }


class ModelImportTests(unittest.TestCase):

    def test_all_seven_models_import_and_register(self):
        self.assertEqual(len(ALL_MODELS), 22)
        for model in ALL_MODELS:
            self.assertIn(model.__tablename__, Base.metadata.tables)

    def test_expected_table_names(self):
        names = {m.__tablename__ for m in ALL_MODELS}
        self.assertEqual(names, {
            "users", "auth_sessions", "exams", "exam_answers",
            "exam_attempts", "exam_attempt_grades",
            "exam_grade_audit_logs", "exam_question_grades",
            "exam_result_publications", "exam_results",
            "exam_questions",
            "exam_question_correct_answers",
            "exam_question_options",
            "exam_sessions", "participants",
            "monitoring_sessions", "monitoring_events",
            "supervisor_reviews", "login_attempts",
            "monitoring_notice_acknowledgements",
            "monitoring_data_access_audits",
            "retention_policies",
        })


class ColumnTests(unittest.TestCase):

    def test_uuid_primary_keys_everywhere(self):
        for model in ALL_MODELS:
            pk = [c for c in model.__table__.columns if c.primary_key]
            self.assertEqual(len(pk), 1, model.__name__)
            self.assertEqual(pk[0].name, "id")

    def test_every_uuid_pk_and_fk_uses_uuid_as_uuid_false(self):
        checked = 0
        for model in ALL_MODELS:
            for col in model.__table__.columns:
                if col.primary_key or col.foreign_keys:
                    checked += 1
                    self.assertIsInstance(
                        col.type, Uuid,
                        f"{model.__tablename__}.{col.name}")
                    self.assertFalse(
                        col.type.as_uuid,
                        f"{model.__tablename__}.{col.name}")
        self.assertEqual(checked, 54)

    def test_fk_types_match_referenced_pk_types(self):
        for model in ALL_MODELS:
            for col in model.__table__.columns:
                for fk in col.foreign_keys:
                    self.assertEqual(
                        type(col.type), type(fk.column.type),
                        f"{model.__tablename__}.{col.name}")
                    self.assertEqual(
                        col.type.as_uuid, fk.column.type.as_uuid)

    def test_generated_default_ids_are_strings(self):
        for model in ALL_MODELS:
            pk = [c for c in model.__table__.columns
                  if c.primary_key][0]
            # SQLAlchemy passes the insert context to scalar
            # defaults; call through that documented shape.
            value = pk.default.arg(None)
            self.assertIsInstance(value, str, model.__name__)
            uuid.UUID(value)  # must parse as a UUID

    def test_user_columns(self):
        cols = User.__table__.columns
        for expected in ("email", "full_name", "password_hash",
                         "role", "status", "created_at", "updated_at"):
            self.assertIn(expected, cols)
        self.assertTrue(cols["email"].unique)
        self.assertFalse(cols["password_hash"].nullable)

    def test_timezone_aware_timestamps(self):
        for model in ALL_MODELS:
            for col in model.__table__.columns:
                if col.name.endswith("_at"):
                    self.assertTrue(
                        col.type.timezone,
                        f"{model.__tablename__}.{col.name}")

    def test_event_has_no_review_status_column(self):
        self.assertNotIn(
            "review_status", MonitoringEvent.__table__.columns)
        for expected in ("monitoring_session_id", "event_type",
                         "description", "confidence", "face_count",
                         "occurred_at", "created_at"):
            self.assertIn(expected, MonitoringEvent.__table__.columns)
        self.assertTrue(
            MonitoringEvent.__table__.columns["confidence"].nullable)
        self.assertTrue(
            MonitoringEvent.__table__.columns["face_count"].nullable)


class ConstraintTests(unittest.TestCase):

    def test_foreign_keys(self):
        def targets(table_name):
            table = Base.metadata.tables[table_name]
            return {
                fk.column.table.name
                for col in table.columns for fk in col.foreign_keys
            }

        self.assertEqual(targets("exams"), {"users"})
        self.assertEqual(targets("exam_sessions"), {"exams"})
        self.assertEqual(
            targets("participants"), {"exam_sessions", "users"})
        self.assertEqual(
            targets("monitoring_sessions"), {"participants"})
        self.assertEqual(
            targets("monitoring_events"), {"monitoring_sessions"})
        review_targets = targets("supervisor_reviews")
        self.assertIn("monitoring_sessions", review_targets)
        self.assertIn("users", review_targets)

    def test_unique_participation(self):
        uniques = [
            c for c in Participant.__table__.constraints
            if c.__class__.__name__ == "UniqueConstraint"
        ]
        self.assertTrue(any(
            {col.name for col in u.columns}
            == {"exam_session_id", "student_id"} for u in uniques))
        self.assertTrue(any(
            u.name == "uq_participants_session_student"
            for u in uniques))

    def test_one_monitoring_session_per_participant(self):
        col = MonitoringSession.__table__.columns["participant_id"]
        self.assertTrue(col.unique)

    def test_event_index_exists(self):
        indexes = {
            idx.name: [c.name for c in idx.columns]
            for idx in MonitoringEvent.__table__.indexes
        }
        self.assertIn(
            "ix_monitoring_events_session_occurred", indexes)
        self.assertEqual(
            indexes["ix_monitoring_events_session_occurred"],
            ["monitoring_session_id", "occurred_at"])

    def test_event_check_constraints(self):
        checks = {
            c.name: str(c.sqltext)
            for c in MonitoringEvent.__table__.constraints
            if c.__class__.__name__ == "CheckConstraint"
        }
        self.assertIn("ck_monitoring_events_confidence_range", checks)
        self.assertIn(
            "ck_monitoring_events_face_count_nonnegative", checks)

    def test_composite_review_event_fk_exists(self):
        fks = SupervisorReview.__table__.foreign_key_constraints
        composite = [
            fk for fk in fks
            if fk.name == "fk_supervisor_reviews_event_session"
        ]
        self.assertEqual(len(composite), 1)
        fk = composite[0]
        self.assertEqual(
            [c.name for c in fk.columns],
            ["monitoring_event_id", "monitoring_session_id"])
        self.assertEqual(
            {(c.column.table.name, c.column.name) for c in fk.elements},
            {("monitoring_events", "id"),
             ("monitoring_events", "monitoring_session_id")})

    def test_permanent_misconduct_label_not_locked_in(self):
        checks = " ".join(
            str(c.sqltext)
            for c in SupervisorReview.__table__.constraints
            if c.__class__.__name__ == "CheckConstraint")
        self.assertNotIn("confirmed_misconduct", checks)
        self.assertIn("needs_attention", checks)

    def test_multiple_reviews_structurally_allowed(self):
        # No unique constraint on (session) or (event) reviews:
        # append-only history must allow many rows.
        uniques = [
            c for c in SupervisorReview.__table__.constraints
            if c.__class__.__name__ == "UniqueConstraint"
        ]
        self.assertEqual(uniques, [])


class SqliteMetadataTests(unittest.TestCase):

    def test_create_all_on_sqlite(self):
        engine = create_engine("sqlite://")
        try:
            Base.metadata.create_all(engine)
            inspector = sa_inspect(engine)
            tables = set(inspector.get_table_names())
            self.assertEqual(tables, {
                "users", "auth_sessions", "exams", "exam_answers",
                "exam_attempts", "exam_attempt_grades",
                "exam_grade_audit_logs", "exam_question_grades",
                "exam_result_publications", "exam_results",
                "exam_questions",
                "exam_question_correct_answers",
                "exam_question_options",
                "exam_sessions", "participants",
                "monitoring_sessions", "monitoring_events",
                "supervisor_reviews", "login_attempts",
                "monitoring_notice_acknowledgements",
                "monitoring_data_access_audits",
                "retention_policies",
                "exam_session_supervisors",
                "question_bank_items",
            })
        finally:
            engine.dispose()


class UuidRoundTripTests(unittest.TestCase):
    """Stage 8.3-G2: string ids persist, read back, and join."""

    def setUp(self):
        self.engine = create_engine("sqlite://")

        @sa_event.listens_for(self.engine, "connect")
        def _fk_on(dbapi_connection, _record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        Base.metadata.create_all(self.engine)
        self.session = sessionmaker(
            bind=self.engine, expire_on_commit=False)()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_explicit_string_ids_round_trip_and_fk_joins_work(self):
        student_id = str(uuid.uuid4())
        student = User(
            id=student_id, email="s@example.com", full_name="S",
            password_hash="h", role="student")
        supervisor = User(
            email="sup@example.com", full_name="Sup",
            password_hash="h", role="supervisor")
        self.session.add_all([student, supervisor])
        self.session.flush()
        self.assertIsInstance(supervisor.id, str)

        exam = Exam(title="E", duration_minutes=30,
                    created_by=student_id)
        self.session.add(exam)
        self.session.flush()
        start = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)
        exam_session = ExamSession(
            exam_id=exam.id, scheduled_start=start,
            scheduled_end=start + timedelta(hours=1))
        self.session.add(exam_session)
        self.session.flush()
        participant = Participant(
            exam_session_id=exam_session.id, student_id=student_id)
        self.session.add(participant)
        self.session.flush()
        monitoring_session = MonitoringSession(
            participant_id=participant.id)
        self.session.add(monitoring_session)
        self.session.flush()
        occurred = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)
        monitoring_event = MonitoringEvent(
            monitoring_session_id=monitoring_session.id,
            event_type="NO_FACE_DETECTED",
            description="No face.", occurred_at=occurred)
        self.session.add(monitoring_event)
        self.session.flush()
        self.assertIsInstance(monitoring_event.id, str)
        review = SupervisorReview(
            monitoring_session_id=monitoring_session.id,
            monitoring_event_id=monitoring_event.id,
            reviewer_id=supervisor.id, decision="no_issue")
        self.session.add(review)
        self.session.commit()

        self.session.expunge_all()
        got_event = self.session.get(MonitoringEvent, monitoring_event.id)
        self.assertIsInstance(got_event.id, str)
        self.assertEqual(got_event.id, monitoring_event.id)
        self.assertIsInstance(got_event.monitoring_session_id, str)
        self.assertEqual(got_event.session.id, monitoring_session.id)
        got_review = self.session.scalars(
            select(SupervisorReview)).first()
        self.assertIsInstance(got_review.monitoring_event_id, str)
        self.assertEqual(got_review.event.id, monitoring_event.id)
        self.assertEqual(got_review.reviewer.id, supervisor.id)


if __name__ == "__main__":
    unittest.main()
