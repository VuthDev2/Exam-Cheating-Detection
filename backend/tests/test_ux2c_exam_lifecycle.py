"""UX-2C: exam publishing, archival, and draft student gates."""

import unittest
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from api.models.exam import Exam
from api.models.exam_session import ExamSession
from api.models.exam_session_supervisor import ExamSessionSupervisor
from api.models.monitoring_session import MonitoringSession
from api.models.participant import Participant
from api.services.exam_service import (
    ExamArchivedError,
    ExamNotPublishedError,
    ExamService,
)
from api.services.monitoring_session_service import MonitoringSessionService
from tests.api_integration_support import ApiIntegrationTestBase, seed_user


class ExamLifecycleRulesTests(ApiIntegrationTestBase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        session = self.session_factory()
        self.admin = seed_user(
            session,
            email="admin@example.com",
            password="password123",
            role="administrator",
        )
        self.supervisor = seed_user(
            session,
            email="supervisor@example.com",
            password="password123",
            role="supervisor",
        )
        self.student = seed_user(
            session,
            email="student@example.com",
            password="password123",
            role="student",
        )
        session.close()
        self.login("admin@example.com", "password123")

    # -- helpers ---------------------------------------------------------

    def create_exam(self, title="Exam", status="draft"):
        response = self.client.post(
            "/api/v1/exams",
            json={
                "title": title,
                "description": None,
                "scheduled_start": None,
                "scheduled_end": None,
                "duration_minutes": 60,
                "status": "draft",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        exam_id = response.json()["id"]
        if status != "draft":
            transition = self.client.patch(
                f"/api/v1/exams/{exam_id}",
                json={"status": status},
            )
            self.assertEqual(transition.status_code, 200, transition.text)
        return exam_id

    def create_session(self, exam_id, status="scheduled"):
        now = datetime.now(timezone.utc)
        response = self.client.post(
            "/api/v1/exam-sessions",
            json={
                "exam_id": exam_id,
                "scheduled_start": (now - timedelta(minutes=5)).isoformat(),
                "scheduled_end": (now + timedelta(hours=1)).isoformat(),
            },
        )
        return response

    def create_legacy_session(
        self, exam_id, *, status="running", join_status=None
    ):
        """Create a session/participant directly to model legacy data."""
        db = self.session_factory()
        try:
            now = datetime.now(timezone.utc)
            exam_session = ExamSession(
                id=str(uuid.uuid4()),
                exam_id=exam_id,
                scheduled_start=now - timedelta(minutes=5),
                scheduled_end=now + timedelta(hours=1),
                status=status,
            )
            db.add(exam_session)
            db.flush()
            participant_id = None
            if join_status is not None:
                participant = Participant(
                    id=str(uuid.uuid4()),
                    exam_session_id=exam_session.id,
                    student_id=self.student.id,
                    join_status=join_status,
                    joined_at=now if join_status == "joined" else None,
                )
                db.add(participant)
                db.flush()
                participant_id = participant.id
            db.commit()
            return exam_session.id, participant_id
        finally:
            db.close()

    def create_monitoring_row(self, participant_id):
        db = self.session_factory()
        try:
            monitoring_session, _ = MonitoringSessionService().get_or_create(
                db, participant_id=participant_id
            )
            db.commit()
            return monitoring_session.id
        finally:
            db.close()

    def count_rows(self, model, **filters):
        db = self.session_factory()
        try:
            statement = select(func.count()).select_from(model)
            for key, value in filters.items():
                statement = statement.where(getattr(model, key) == value)
            return int(db.scalar(statement) or 0)
        finally:
            db.close()

    # -- scheduling rules ------------------------------------------------

    def test_draft_exam_cannot_be_scheduled_and_legacy_session_cannot_start(
        self,
    ):
        exam_id = self.create_exam(status="draft")
        response = self.create_session(exam_id)
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(
            response.json()["error"]["code"], "exam_not_published"
        )

        legacy_session_id, _ = self.create_legacy_session(
            exam_id, status="scheduled"
        )
        start = self.client.post(
            f"/api/v1/exam-sessions/{legacy_session_id}/start"
        )
        self.assertEqual(start.status_code, 409, start.text)
        self.assertEqual(
            start.json()["error"]["code"], "exam_not_published"
        )
        cancel = self.client.post(
            f"/api/v1/exam-sessions/{legacy_session_id}/cancel"
        )
        self.assertEqual(cancel.status_code, 200, cancel.text)
        self.assertEqual(cancel.json()["status"], "cancelled")

    def test_published_exam_can_be_scheduled(self):
        exam_id = self.create_exam(status="published")
        response = self.create_session(exam_id)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["exam_id"], exam_id)

    def test_archived_exam_cannot_be_scheduled(self):
        exam_id = self.create_exam(status="published")
        archived = self.client.patch(
            f"/api/v1/exams/{exam_id}", json={"status": "archived"}
        )
        self.assertEqual(archived.status_code, 200, archived.text)
        response = self.create_session(exam_id)
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(response.json()["error"]["code"], "exam_archived")

    # -- publish / archive transitions ----------------------------------

    def test_draft_can_be_published_and_repeated_publish_is_idempotent(self):
        exam_id = self.create_exam(status="draft")
        first = self.client.patch(
            f"/api/v1/exams/{exam_id}", json={"status": "published"}
        )
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["status"], "published")
        second = self.client.patch(
            f"/api/v1/exams/{exam_id}", json={"status": "published"}
        )
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(second.json()["status"], "published")

        back = self.client.patch(
            f"/api/v1/exams/{exam_id}", json={"status": "draft"}
        )
        self.assertEqual(back.status_code, 409, back.text)
        self.assertEqual(
            back.json()["error"]["code"], "invalid_status_transition"
        )

    def test_published_can_be_archived_and_repeated_archive_is_idempotent(
        self,
    ):
        exam_id = self.create_exam(status="published")
        first = self.client.patch(
            f"/api/v1/exams/{exam_id}", json={"status": "archived"}
        )
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["status"], "archived")
        second = self.client.patch(
            f"/api/v1/exams/{exam_id}", json={"status": "archived"}
        )
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(second.json()["status"], "archived")
        for target in ("published", "draft"):
            response = self.client.patch(
                f"/api/v1/exams/{exam_id}", json={"status": target}
            )
            self.assertEqual(response.status_code, 409, response.text)
            self.assertEqual(
                response.json()["error"]["code"], "exam_archived"
            )

    def test_archived_exam_is_read_only(self):
        exam_id = self.create_exam(status="published")
        archived = self.client.patch(
            f"/api/v1/exams/{exam_id}", json={"status": "archived"}
        )
        self.assertEqual(archived.status_code, 200, archived.text)
        original = self.client.get(f"/api/v1/exams/{exam_id}").json()

        mutations = [
            {"title": "Changed"},
            {"description": "Changed"},
            {"duration_minutes": 90},
            {"scheduled_start": "2026-12-20T09:00:00Z"},
            {"title": "Changed", "status": "archived"},
            {"status": "published"},
        ]
        for body in mutations:
            response = self.client.patch(
                f"/api/v1/exams/{exam_id}", json=body
            )
            self.assertEqual(
                response.status_code, 409, (body, response.text)
            )
            self.assertEqual(
                response.json()["error"]["code"], "exam_archived"
            )

        noop = self.client.patch(
            f"/api/v1/exams/{exam_id}", json={"status": "archived"}
        )
        self.assertEqual(noop.status_code, 200, noop.text)
        followup = self.client.get(f"/api/v1/exams/{exam_id}").json()
        self.assertEqual(followup["title"], original["title"])
        self.assertEqual(
            followup["duration_minutes"], original["duration_minutes"]
        )
        self.assertEqual(followup["status"], "archived")

    def test_published_exam_metadata_is_read_only(self):
        exam_id = self.create_exam(status="published")
        original = self.client.get(f"/api/v1/exams/{exam_id}").json()

        for body in (
            {"title": "Changed"},
            {"description": "Changed"},
            {"duration_minutes": 90},
            {"scheduled_start": "2026-12-20T09:00:00Z"},
            {"title": "Changed", "status": "archived"},
        ):
            response = self.client.patch(
                f"/api/v1/exams/{exam_id}", json=body
            )
            self.assertEqual(
                response.status_code, 409, (body, response.text)
            )
            self.assertEqual(
                response.json()["error"]["code"], "exam_not_editable"
            )

        noop = self.client.patch(
            f"/api/v1/exams/{exam_id}", json={"status": "published"}
        )
        self.assertEqual(noop.status_code, 200, noop.text)
        followup = self.client.get(f"/api/v1/exams/{exam_id}").json()
        self.assertEqual(followup["title"], original["title"])
        self.assertEqual(
            followup["duration_minutes"], original["duration_minutes"]
        )
        archived = self.client.patch(
            f"/api/v1/exams/{exam_id}", json={"status": "archived"}
        )
        self.assertEqual(archived.status_code, 200, archived.text)

    def test_exam_creation_always_starts_as_draft_and_publish_validates(
        self,
    ):
        for forbidden in ("published", "archived"):
            response = self.client.post(
                "/api/v1/exams",
                json={
                    "title": "Direct",
                    "duration_minutes": 60,
                    "status": forbidden,
                },
            )
            self.assertEqual(response.status_code, 400, response.text)
            self.assertEqual(response.json()["error"]["code"], "bad_request")

        exam_id = self.create_exam(status="draft")
        invalid = self.client.patch(
            f"/api/v1/exams/{exam_id}",
            json={"title": "   ", "status": "published"},
        )
        self.assertEqual(invalid.status_code, 400, invalid.text)
        self.assertEqual(invalid.json()["error"]["code"], "bad_request")

    # -- delete rules ----------------------------------------------------

    def test_delete_rules(self):
        draft_id = self.create_exam(status="draft")
        deleted = self.client.delete(f"/api/v1/exams/{draft_id}")
        self.assertEqual(deleted.status_code, 204, deleted.text)

        legacy_draft_id = self.create_exam(status="draft")
        self.create_legacy_session(legacy_draft_id, status="scheduled")
        conflict = self.client.delete(f"/api/v1/exams/{legacy_draft_id}")
        self.assertEqual(conflict.status_code, 409, conflict.text)
        self.assertEqual(conflict.json()["error"]["code"], "conflict")

        for status in ("published", "archived"):
            exam_id = self.create_exam(status=status)
            response = self.client.delete(f"/api/v1/exams/{exam_id}")
            self.assertEqual(response.status_code, 409, response.text)
            self.assertEqual(
                response.json()["error"]["code"], "exam_not_deletable"
            )

    # -- authorization and staff reads -----------------------------------

    def test_only_administrators_can_publish_archive_and_schedule(self):
        exam_id = self.create_exam(status="draft")
        session_id = self.create_legacy_session(exam_id, status="scheduled")[
            0
        ]
        self.login("supervisor@example.com", "password123")
        self.assertEqual(
            self.client.patch(
                f"/api/v1/exams/{exam_id}", json={"status": "published"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/v1/exams/{exam_id}", json={"status": "archived"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/exams", json={"title": "Nope", "duration_minutes": 60}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/exam-sessions",
                json={
                    "exam_id": exam_id,
                    "scheduled_start": "2026-12-20T09:00:00Z",
                    "scheduled_end": "2026-12-20T10:00:00Z",
                },
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/exam-sessions/{session_id}/cancel"
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.delete(f"/api/v1/exams/{exam_id}").status_code, 403
        )

        self.login("student@example.com", "password123")
        self.assertEqual(self.client.get("/api/v1/exams").status_code, 403)
        self.assertEqual(
            self.client.patch(
                f"/api/v1/exams/{exam_id}", json={"status": "published"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/v1/exams/{exam_id}", json={"status": "archived"}
            ).status_code,
            403,
        )

    def test_staff_can_read_draft_and_archived_exam_records(self):
        draft_id = self.create_exam(title="Draft", status="draft")
        draft_session, _ = self.create_legacy_session(
            draft_id, status="scheduled"
        )
        assigned = self.client.post(
            f"/api/v1/exam-sessions/{draft_session}/supervisors",
            json={"supervisor_id": self.supervisor.id},
        )
        self.assertEqual(assigned.status_code, 201, assigned.text)

        self.login("supervisor@example.com", "password123")
        self.assertEqual(
            self.client.get(f"/api/v1/exams/{draft_id}").status_code, 200
        )
        self.assertEqual(
            self.client.get(
                f"/api/v1/exam-sessions/{draft_session}"
            ).status_code,
            200,
        )

        self.login("admin@example.com", "password123")
        archived_id = self.create_exam(title="Archived", status="published")
        archived_session_response = self.create_session(archived_id)
        self.assertEqual(
            archived_session_response.status_code,
            201,
            archived_session_response.text,
        )
        archived_session = archived_session_response.json()["id"]
        self.client.post(
            f"/api/v1/exam-sessions/{archived_session}/supervisors",
            json={"supervisor_id": self.supervisor.id},
        )
        self.client.patch(
            f"/api/v1/exams/{archived_id}", json={"status": "archived"}
        )
        self.login("supervisor@example.com", "password123")
        self.assertEqual(
            self.client.get(f"/api/v1/exams/{archived_id}").status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                f"/api/v1/exam-sessions/{archived_session}"
            ).status_code,
            200,
        )

    # -- history preservation and student gates -------------------------

    def test_archive_preserves_history_and_existing_sessions_remain_operable(
        self,
    ):
        exam_id = self.create_exam(status="published")
        session_response = self.create_session(exam_id)
        self.assertEqual(session_response.status_code, 201, session_response.text)
        session_id = session_response.json()["id"]
        participant = self.client.post(
            f"/api/v1/exam-sessions/{session_id}/participants",
            json={"student_id": self.student.id},
        )
        self.assertEqual(participant.status_code, 201, participant.text)
        participant_id = participant.json()["id"]

        archived = self.client.patch(
            f"/api/v1/exams/{exam_id}", json={"status": "archived"}
        )
        self.assertEqual(archived.status_code, 200, archived.text)

        # Admin keeps reading the exam, session, and participant history.
        self.assertEqual(
            self.client.get(f"/api/v1/exams/{exam_id}").status_code, 200
        )
        self.assertEqual(
            self.client.get(f"/api/v1/exam-sessions/{session_id}").status_code,
            200,
        )
        participants = self.client.get(
            f"/api/v1/exam-sessions/{session_id}/participants"
        )
        self.assertEqual(participants.status_code, 200)
        self.assertEqual(len(participants.json()), 1)
        self.assertEqual(participants.json()[0]["id"], participant_id)

        # Existing session operations remain available; no new session can be
        # created.
        self.assertEqual(self.create_session(exam_id).status_code, 409)
        started = self.client.post(
            f"/api/v1/exam-sessions/{session_id}/start"
        )
        self.assertEqual(started.status_code, 200, started.text)
        self.assertEqual(started.json()["status"], "running")

        # Monitoring records created for the existing session remain readable.
        db = self.session_factory()
        try:
            monitoring = MonitoringSession(
                id=str(uuid.uuid4()),
                participant_id=participant_id,
                status="ended",
                calibration_status="not_started",
            )
            db.add(monitoring)
            db.commit()
            monitoring_id = monitoring.id
        finally:
            db.close()
        self.assertEqual(
            self.client.get(
                f"/api/v1/monitoring-sessions/{monitoring_id}"
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                f"/api/v1/monitoring-sessions/{monitoring_id}/events"
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                f"/api/v1/monitoring-sessions/{monitoring_id}/reviews"
            ).status_code,
            200,
        )

        # Student still sees the existing archived-exam session and can read
        # it according to normal session rules.
        self.login("student@example.com", "password123")
        my_sessions = self.client.get("/api/v1/me/exam-sessions")
        self.assertEqual(my_sessions.status_code, 200)
        self.assertEqual(
            [item["id"] for item in my_sessions.json()], [session_id]
        )
        self.assertEqual(
            self.client.get(f"/api/v1/exam-sessions/{session_id}").status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                f"/api/v1/exam-sessions/{session_id}/participation"
            ).status_code,
            200,
        )

        # Records and the exam itself were not deleted.
        self.assertEqual(self.count_rows(Exam, id=exam_id), 1)
        self.assertEqual(
            self.count_rows(ExamSession, id=session_id), 1
        )
        self.assertEqual(
            self.count_rows(Participant, id=participant_id), 1
        )
        self.assertEqual(
            self.count_rows(MonitoringSession, id=monitoring_id), 1
        )

    def test_student_draft_access_lists_and_gates(self):
        exam_id = self.create_exam(status="draft")
        session_id, participant_id = self.create_legacy_session(
            exam_id, status="running", join_status="joined"
        )
        monitoring_id = self.create_monitoring_row(participant_id)

        self.login("student@example.com", "password123")
        listed = self.client.get("/api/v1/me/exam-sessions")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json(), [])
        monitoring_list = self.client.get("/api/v1/me/monitoring-sessions")
        self.assertEqual(monitoring_list.status_code, 200)
        self.assertEqual(monitoring_list.json()["total"], 0)

        gates = [
            ("GET", f"/api/v1/exam-sessions/{session_id}"),
            ("GET", f"/api/v1/exam-sessions/{session_id}/participation"),
            ("POST", f"/api/v1/exam-sessions/{session_id}/join"),
            ("POST", f"/api/v1/exam-sessions/{session_id}/submit"),
            (
                "GET",
                f"/api/v1/exam-sessions/{session_id}/"
                "monitoring-notice-acknowledgement",
            ),
            (
                "POST",
                f"/api/v1/exam-sessions/{session_id}/"
                "monitoring-notice-acknowledgement",
            ),
            ("POST", f"/api/v1/exam-sessions/{session_id}/monitoring-session"),
            ("GET", f"/api/v1/monitoring-sessions/{monitoring_id}"),
        ]
        for method, path in gates:
            kwargs = {}
            if "monitoring-notice-acknowledgement" in path:
                kwargs["json"] = {"notice_version": "1"}
            response = self.client.request(method, path, **kwargs)
            self.assertEqual(
                response.status_code, 409, (method, path, response.text)
            )
            self.assertEqual(
                response.json()["error"]["code"],
                "exam_not_published",
                (method, path, response.text),
            )
        frame = self.client.post(
            f"/api/v1/monitoring-sessions/{monitoring_id}/frame",
            files={"frame": ("frame.jpg", b"frame", "image/jpeg")},
        )
        self.assertEqual(frame.status_code, 409, frame.text)
        self.assertEqual(
            frame.json()["error"]["code"], "exam_not_published"
        )

    def test_student_published_and_archived_lists_and_notice_terminal(self):
        published_exam_id = self.create_exam(status="published")
        published_session_response = self.create_session(published_exam_id)
        self.assertEqual(
            published_session_response.status_code,
            201,
            published_session_response.text,
        )
        published_session = published_session_response.json()["id"]
        participant = self.client.post(
            f"/api/v1/exam-sessions/{published_session}/participants",
            json={"student_id": self.student.id},
        )
        self.assertEqual(participant.status_code, 201, participant.text)
        participant_id = participant.json()["id"]
        db = self.session_factory()
        try:
            row = db.get(Participant, participant_id)
            row.join_status = "joined"
            row.joined_at = datetime.now(timezone.utc)
            db.commit()
        finally:
            db.close()
        self.create_monitoring_row(participant_id)

        archived_exam_id = self.create_exam(status="published")
        archived_session_response = self.create_session(archived_exam_id)
        self.assertEqual(
            archived_session_response.status_code,
            201,
            archived_session_response.text,
        )
        archived_session = archived_session_response.json()["id"]
        self.assertEqual(
            self.client.post(
                f"/api/v1/exam-sessions/{archived_session}/participants",
                json={"student_id": self.student.id},
            ).status_code,
            201,
        )
        self.client.post(
            f"/api/v1/exam-sessions/{archived_session}/start"
        )
        self.client.patch(
            f"/api/v1/exams/{archived_exam_id}", json={"status": "archived"}
        )

        self.login("student@example.com", "password123")
        listed = self.client.get("/api/v1/me/exam-sessions")
        self.assertEqual(listed.status_code, 200)
        listed_ids = {item["id"] for item in listed.json()}
        self.assertIn(published_session, listed_ids)
        self.assertIn(archived_session, listed_ids)
        monitoring_list = self.client.get("/api/v1/me/monitoring-sessions")
        self.assertEqual(monitoring_list.status_code, 200)
        self.assertEqual(monitoring_list.json()["total"], 1)

        # Archived existing sessions still allow normal student access.
        self.assertEqual(
            self.client.get(
                f"/api/v1/exam-sessions/{archived_session}"
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/exam-sessions/{archived_session}/join"
            ).status_code,
            200,
        )

        # Terminal session notice acknowledgement is blocked.
        self.login("admin@example.com", "password123")
        finished = self.client.post(
            f"/api/v1/exam-sessions/{published_session}/start"
        )
        self.assertEqual(finished.status_code, 200, finished.text)
        finished = self.client.post(
            f"/api/v1/exam-sessions/{published_session}/finish"
        )
        self.assertEqual(finished.status_code, 200, finished.text)
        self.login("student@example.com", "password123")
        terminal_notice = self.client.post(
            f"/api/v1/exam-sessions/{published_session}/"
            "monitoring-notice-acknowledgement",
            json={"notice_version": "1"},
        )
        self.assertEqual(terminal_notice.status_code, 409, terminal_notice.text)
        self.assertEqual(
            terminal_notice.json()["error"]["code"], "session_terminal"
        )

    def test_service_paths_cannot_bypass_publishing_rules(self):
        service = ExamService()
        db = self.session_factory()
        try:
            with self.assertRaises(ValueError):
                service.create_exam(
                    db,
                    title="Direct",
                    description=None,
                    scheduled_start=None,
                    scheduled_end=None,
                    duration_minutes=30,
                    status="published",
                    created_by=self.admin.id,
                )
            draft = Exam(
                title="Draft",
                duration_minutes=30,
                status="draft",
                created_by=self.admin.id,
            )
            archived = Exam(
                title="Archived",
                duration_minutes=30,
                status="archived",
                created_by=self.admin.id,
            )
            db.add_all([draft, archived])
            db.flush()
            now = datetime.now(timezone.utc)
            with self.assertRaises(ExamNotPublishedError):
                service.create_exam_session(
                    db,
                    exam_id=draft.id,
                    scheduled_start=now,
                    scheduled_end=now + timedelta(hours=1),
                )
            with self.assertRaises(ExamArchivedError):
                service.create_exam_session(
                    db,
                    exam_id=archived.id,
                    scheduled_start=now,
                    scheduled_end=now + timedelta(hours=1),
                )
            with self.assertRaises(ExamArchivedError):
                service.update_exam(db, archived, title="Changed")
        finally:
            db.rollback()
            db.close()

    def test_stale_publish_cannot_overwrite_archived_exam(self):
        exam_id = self.create_exam(status="published")

        # Keep one session's exam object stale while another session archives.
        stale_db = self.session_factory()
        try:
            stale_exam = ExamService().get_exam(stale_db, exam_id)
            self.assertEqual(stale_exam.status, "published")

            archive_db = self.session_factory()
            try:
                fresh_exam = ExamService().get_exam(archive_db, exam_id)
                ExamService().update_exam(
                    archive_db, fresh_exam, status="archived"
                )
                archive_db.commit()
            finally:
                archive_db.close()

            with self.assertRaises(ExamArchivedError):
                ExamService().update_exam(
                    stale_db, stale_exam, status="published"
                )
        finally:
            stale_db.rollback()
            stale_db.close()


if __name__ == "__main__":
    unittest.main()
