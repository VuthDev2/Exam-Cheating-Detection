"""UX-2B supervisor assignment, authorization, and lifecycle tests."""

import importlib.util
import os
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, event as sa_event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.models.base import Base
from api.models.exam import Exam
from api.models.exam_session import ExamSession
from api.models.exam_session_supervisor import ExamSessionSupervisor
from api.models.monitoring_data_access_audit import (
    MonitoringDataAccessAudit,
)
from api.models.monitoring_session import MonitoringSession
from api.models.participant import Participant
from api.models.user import User
from api.security import hash_password
from tests.api_integration_support import (
    ApiIntegrationTestBase,
    seed_supervisor_assignment,
    seed_user,
)


def _make_fk_engine():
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


def _load_migration_module():
    backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(
        backend_dir,
        "alembic",
        "versions",
        "d4e5f6a7b8c9_exam_session_supervisors.py",
    )
    spec = importlib.util.spec_from_file_location(
        "ux2b_supervisor_migration", path
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SupervisorAssignmentApiTests(
    ApiIntegrationTestBase, unittest.TestCase
):
    def setUp(self):
        super().setUp()
        session = self.session_factory()
        self.admin = seed_user(
            session, email="admin@example.com", password="password123",
            role="administrator",
        )
        self.supervisor = seed_user(
            session, email="supervisor@example.com", password="password123",
            role="supervisor",
        )
        self.supervisor2 = seed_user(
            session, email="supervisor2@example.com", password="password123",
            role="supervisor",
        )
        self.disabled_supervisor = seed_user(
            session, email="disabled@example.com", password="password123",
            role="supervisor", status="disabled",
        )
        self.student = seed_user(
            session, email="student@example.com", password="password123",
            role="student",
        )
        session.close()

        self.login("admin@example.com", "password123")
        self.exam_id, self.session_id = self._create_exam_and_session()
        self.other_session_id = self._create_session(self.exam_id)

    def _create_exam_and_session(self):
        response = self.client.post(
            "/api/v1/exams",
            json={
                "title": "Assignment Exam",
                "duration_minutes": 60,
                "status": "draft",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        exam_id = response.json()["id"]
        publish = self.client.patch(
            f"/api/v1/exams/{exam_id}",
            json={"status": "published"},
        )
        self.assertEqual(publish.status_code, 200, publish.text)
        return exam_id, self._create_session(exam_id)

    def _create_session(self, exam_id, status="scheduled"):
        now = datetime.now(timezone.utc)
        response = self.client.post(
            "/api/v1/exam-sessions",
            json={
                "exam_id": exam_id,
                "scheduled_start": (now - timedelta(minutes=5)).isoformat(),
                "scheduled_end": (now + timedelta(hours=1)).isoformat(),
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        session_id = response.json()["id"]
        if status == "running":
            self.client.post(
                f"/api/v1/exam-sessions/{session_id}/start"
            )
        elif status == "cancelled":
            self.client.post(
                f"/api/v1/exam-sessions/{session_id}/cancel"
            )
        elif status == "finished":
            self.client.post(
                f"/api/v1/exam-sessions/{session_id}/start"
            )
            self.client.post(
                f"/api/v1/exam-sessions/{session_id}/finish"
            )
        return session_id

    def _assign(self, session_id, supervisor_id):
        return self.client.post(
            f"/api/v1/exam-sessions/{session_id}/supervisors",
            json={"supervisor_id": supervisor_id},
        )

    def _audit_rows(self, action=None):
        db = self.session_factory()
        try:
            statement = select(MonitoringDataAccessAudit)
            if action is not None:
                statement = statement.where(
                    MonitoringDataAccessAudit.action == action
                )
            return list(db.scalars(statement).all())
        finally:
            db.close()

    def test_assign_list_unassign_history_and_audit(self):
        response = self._assign(self.session_id, self.supervisor.id)
        self.assertEqual(response.status_code, 201, response.text)
        data = response.json()
        self.assertEqual(data["supervisor_id"], self.supervisor.id)
        self.assertEqual(data["supervisor_email"], "supervisor@example.com")
        self.assertEqual(data["supervisor_status"], "active")
        self.assertEqual(data["assigned_by"], self.admin.id)
        self.assertIsNotNone(data["assigned_at"])
        self.assertIsNone(data["unassigned_at"])

        duplicate = self._assign(self.session_id, self.supervisor.id)
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(
            duplicate.json()["error"]["code"], "supervisor_already_assigned"
        )

        # Multiple supervisors are allowed.
        second = self._assign(self.session_id, self.supervisor2.id)
        self.assertEqual(second.status_code, 201)

        active = self.client.get(
            f"/api/v1/exam-sessions/{self.session_id}/supervisors"
        )
        self.assertEqual(active.status_code, 200)
        self.assertEqual(len(active.json()["items"]), 2)

        # Other session has no supervisors.
        other = self.client.get(
            f"/api/v1/exam-sessions/{self.other_session_id}/supervisors"
        )
        self.assertEqual(other.status_code, 200)
        self.assertEqual(other.json()["items"], [])

        unassign = self.client.delete(
            f"/api/v1/exam-sessions/{self.session_id}/supervisors/"
            f"{self.supervisor.id}"
        )
        self.assertEqual(unassign.status_code, 204)
        unassign_audits = len(
            self._audit_rows("supervisor_assignment.unassign")
        )
        repeat = self.client.delete(
            f"/api/v1/exam-sessions/{self.session_id}/supervisors/"
            f"{self.supervisor.id}"
        )
        self.assertEqual(repeat.status_code, 204)
        self.assertEqual(
            len(self._audit_rows("supervisor_assignment.unassign")),
            unassign_audits,
        )

        active_after = self.client.get(
            f"/api/v1/exam-sessions/{self.session_id}/supervisors"
        )
        self.assertEqual(len(active_after.json()["items"]), 1)
        history = self.client.get(
            f"/api/v1/exam-sessions/{self.session_id}/supervisors"
            "?include_inactive=true"
        )
        items = history.json()["items"]
        self.assertEqual(len(items), 2)
        closed = [
            item for item in items
            if item["supervisor_id"] == self.supervisor.id
        ]
        self.assertEqual(len(closed), 1)
        inactive = closed[0]
        self.assertEqual(inactive["unassigned_by"], self.admin.id)

        assign_audits = self._audit_rows("supervisor_assignment.assign")
        self.assertTrue(
            any(row.outcome == "success" for row in assign_audits)
        )
        self.assertTrue(
            any(
                row.outcome == "denied"
                and row.reason == "supervisor_already_assigned"
                for row in assign_audits
            )
        )

    def test_assign_validation_errors(self):
        missing_session = self._assign(str(uuid.uuid4()), self.supervisor.id)
        self.assertEqual(missing_session.status_code, 404)
        missing_user = self._assign(self.session_id, str(uuid.uuid4()))
        self.assertEqual(missing_user.status_code, 404)
        student_target = self._assign(self.session_id, self.student.id)
        self.assertEqual(student_target.status_code, 400)
        self.assertEqual(
            student_target.json()["error"]["code"], "invalid_supervisor"
        )
        disabled_target = self._assign(
            self.session_id, self.disabled_supervisor.id
        )
        self.assertEqual(disabled_target.status_code, 400)
        self.assertEqual(
            disabled_target.json()["error"]["code"], "invalid_supervisor"
        )
        malformed = self.client.post(
            f"/api/v1/exam-sessions/{self.session_id}/supervisors",
            json={"supervisor_id": self.supervisor.id, "extra": "no"},
        )
        self.assertEqual(malformed.status_code, 422)
        missing_unassign = self.client.delete(
            f"/api/v1/exam-sessions/{uuid.uuid4()}/supervisors/"
            f"{self.supervisor.id}"
        )
        self.assertEqual(missing_unassign.status_code, 404)

    def test_assignment_is_admin_only_and_denials_are_audited(self):
        self.login("supervisor@example.com", "password123")
        response = self._assign(self.session_id, self.supervisor2.id)
        self.assertEqual(response.status_code, 403)
        listing = self.client.get(
            f"/api/v1/exam-sessions/{self.session_id}/supervisors"
        )
        self.assertEqual(listing.status_code, 403)
        unassign = self.client.delete(
            f"/api/v1/exam-sessions/{self.session_id}/supervisors/"
            f"{self.supervisor2.id}"
        )
        self.assertEqual(unassign.status_code, 403)

        assign_denials = [
            row for row in self._audit_rows("supervisor_assignment.assign")
            if row.outcome == "denied" and row.reason == "forbidden"
        ]
        self.assertTrue(assign_denials)
        unassign_denials = [
            row for row in self._audit_rows("supervisor_assignment.unassign")
            if row.outcome == "denied" and row.reason == "forbidden"
        ]
        self.assertTrue(unassign_denials)

    def test_unassign_one_of_two_keeps_other_access(self):
        self._assign(self.session_id, self.supervisor.id)
        self._assign(self.session_id, self.supervisor2.id)
        self.login("admin@example.com", "password123")
        self.client.delete(
            f"/api/v1/exam-sessions/{self.session_id}/supervisors/"
            f"{self.supervisor.id}"
        )
        self.login("supervisor@example.com", "password123")
        denied = self.client.get(f"/api/v1/exam-sessions/{self.session_id}")
        self.assertEqual(denied.status_code, 403)
        self.login("supervisor2@example.com", "password123")
        allowed = self.client.get(f"/api/v1/exam-sessions/{self.session_id}")
        self.assertEqual(allowed.status_code, 200)


class SupervisorAuthorizationTests(
    ApiIntegrationTestBase, unittest.TestCase
):
    def setUp(self):
        super().setUp()
        session = self.session_factory()
        self.admin = seed_user(
            session, email="admin@example.com", password="password123",
            role="administrator",
        )
        self.supervisor = seed_user(
            session, email="supervisor@example.com", password="password123",
            role="supervisor",
        )
        self.other_supervisor = seed_user(
            session, email="other@example.com", password="password123",
            role="supervisor",
        )
        self.student = seed_user(
            session, email="student@example.com", password="password123",
            role="student",
        )
        self.student2 = seed_user(
            session, email="student2@example.com", password="password123",
            role="student",
        )
        session.close()

        self.login("admin@example.com", "password123")
        self.exam_id, self.session_a = self._create_exam_and_session()
        self.session_b = self._create_session(self.exam_id)
        fixture = self.session_factory()
        seed_supervisor_assignment(
            fixture,
            exam_session_id=self.session_a,
            supervisor_id=self.supervisor.id,
            assigned_by=self.admin.id,
        )
        fixture.close()

        self.monitoring_a = self._prepare_monitoring_session(
            self.session_a, self.student.email
        )
        self.monitoring_b = self._prepare_monitoring_session(
            self.session_b, self.student2.email
        )

    def _create_exam_and_session(self):
        response = self.client.post(
            "/api/v1/exams",
            json={"title": "Scoped Exam", "duration_minutes": 60},
        )
        exam_id = response.json()["id"]
        publish = self.client.patch(
            f"/api/v1/exams/{exam_id}",
            json={"status": "published"},
        )
        self.assertEqual(publish.status_code, 200, publish.text)
        return exam_id, self._create_session(exam_id)

    def _create_session(self, exam_id):
        now = datetime.now(timezone.utc)
        response = self.client.post(
            "/api/v1/exam-sessions",
            json={
                "exam_id": exam_id,
                "scheduled_start": (now - timedelta(minutes=5)).isoformat(),
                "scheduled_end": (now + timedelta(hours=1)).isoformat(),
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        session_id = response.json()["id"]
        self.client.post(f"/api/v1/exam-sessions/{session_id}/start")
        return session_id

    def _prepare_monitoring_session(self, exam_session_id, email):
        self.login("admin@example.com", "password123")
        user_id = (
            self.student.id if email == self.student.email
            else self.student2.id
        )
        participant = self.client.post(
            f"/api/v1/exam-sessions/{exam_session_id}/participants",
            json={"student_id": user_id},
        )
        self.assertEqual(participant.status_code, 201, participant.text)
        self.login(email, "password123")
        self.client.post(f"/api/v1/exam-sessions/{exam_session_id}/join")
        self.client.post(
            f"/api/v1/exam-sessions/{exam_session_id}/"
            "monitoring-notice-acknowledgement",
            json={"notice_version": "1"},
        )
        response = self.client.post(
            f"/api/v1/exam-sessions/{exam_session_id}/monitoring-session"
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["monitoring_session"]["id"]

    def test_assigned_session_access_and_unassigned_denied(self):
        self.login("supervisor@example.com", "password123")
        allowed = self.client.get(f"/api/v1/exam-sessions/{self.session_a}")
        self.assertEqual(allowed.status_code, 200)
        denied = self.client.get(f"/api/v1/exam-sessions/{self.session_b}")
        self.assertEqual(denied.status_code, 403)

        listings = self.client.get("/api/v1/exam-sessions")
        self.assertEqual(listings.status_code, 200)
        self.assertEqual(listings.json()["total"], 1)
        self.assertEqual(listings.json()["items"][0]["id"], self.session_a)

        exams = self.client.get("/api/v1/exams")
        self.assertEqual(exams.status_code, 200)
        self.assertEqual(exams.json()["total"], 1)
        exam_detail = self.client.get(f"/api/v1/exams/{self.exam_id}")
        self.assertEqual(exam_detail.status_code, 200)
        participants = self.client.get(
            f"/api/v1/exam-sessions/{self.session_a}/participants"
        )
        self.assertEqual(participants.status_code, 200)
        denied_participants = self.client.get(
            f"/api/v1/exam-sessions/{self.session_b}/participants"
        )
        self.assertEqual(denied_participants.status_code, 403)

        self.login("other@example.com", "password123")
        self.assertEqual(
            self.client.get(f"/api/v1/exams/{self.exam_id}").status_code, 403
        )
        self.assertEqual(
            self.client.get("/api/v1/exam-sessions").json()["total"], 0
        )

        # Unassignment removes supervisor scope immediately.
        self.login("admin@example.com", "password123")
        self.client.delete(
            f"/api/v1/exam-sessions/{self.session_a}/supervisors/"
            f"{self.supervisor.id}"
        )
        self.login("supervisor@example.com", "password123")
        self.assertEqual(
            self.client.get(
                f"/api/v1/exam-sessions/{self.session_a}"
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get("/api/v1/exam-sessions").json()["total"], 0
        )
        self.assertEqual(self.client.get("/api/v1/exams").json()["total"], 0)

    def test_creator_without_assignment_is_denied(self):
        db = self.session_factory()
        try:
            exam = db.get(Exam, self.exam_id)
            exam.created_by = self.supervisor.id
            db.commit()
        finally:
            db.close()
        self.login("supervisor@example.com", "password123")
        # Session B has no assignment, even though the exam creator is
        # the caller. Session A is still allowed through assignment.
        self.assertEqual(
            self.client.get(
                f"/api/v1/exam-sessions/{self.session_b}"
            ).status_code,
            403,
        )
        db = self.session_factory()
        try:
            db.query(ExamSessionSupervisor).filter(
                ExamSessionSupervisor.exam_session_id == self.session_a
            ).delete()
            db.commit()
        finally:
            db.close()
        self.assertEqual(
            self.client.get(
                f"/api/v1/exam-sessions/{self.session_a}"
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/exams/{self.exam_id}").status_code, 403
        )

    def test_cross_session_child_resources_denied_and_stop_audited(self):
        self.login("supervisor@example.com", "password123")
        monitoring_b = self.monitoring_b
        checks = [
            self.client.get(f"/api/v1/monitoring-sessions/{monitoring_b}"),
            self.client.get(
                f"/api/v1/monitoring-sessions/{monitoring_b}/events"
            ),
            self.client.get(
                f"/api/v1/monitoring-sessions/{monitoring_b}/reviews"
            ),
            self.client.get(
                f"/api/v1/monitoring-sessions/{monitoring_b}/report"
            ),
            self.client.get(
                f"/api/v1/monitoring-sessions/{monitoring_b}/screen-recording"
            ),
            self.client.post(
                f"/api/v1/monitoring-sessions/{monitoring_b}/reviews",
                json={"decision": "no_issue", "notes": "x"},
            ),
            self.client.post(
                f"/api/v1/monitoring-sessions/{monitoring_b}/stop"
            ),
            self.client.get(
                f"/api/v1/exam-sessions/{self.session_b}/monitoring-sessions"
            ),
        ]
        for response in checks:
            self.assertEqual(response.status_code, 403, response.text)

        # Assigned session resources work, including review creation.
        self.assertEqual(
            self.client.get(
                f"/api/v1/monitoring-sessions/{self.monitoring_a}"
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                f"/api/v1/monitoring-sessions/{self.monitoring_a}/events"
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                f"/api/v1/exam-sessions/{self.session_a}/monitoring-sessions"
            ).status_code,
            200,
        )
        review = self.client.post(
            f"/api/v1/monitoring-sessions/{self.monitoring_a}/reviews",
            json={"decision": "no_issue", "notes": "ok"},
        )
        self.assertEqual(review.status_code, 201)
        stop = self.client.post(
            f"/api/v1/monitoring-sessions/{self.monitoring_a}/stop"
        )
        self.assertEqual(stop.status_code, 200)

        db = self.session_factory()
        try:
            rows = list(
                db.scalars(
                    select(MonitoringDataAccessAudit).where(
                        MonitoringDataAccessAudit.action
                        == "monitoring_session.stop",
                        MonitoringDataAccessAudit.actor_user_id
                        == self.supervisor.id,
                        MonitoringDataAccessAudit.target_resource_id
                        == self.monitoring_a,
                    )
                ).all()
            )
        finally:
            db.close()
        self.assertTrue(any(row.outcome == "success" for row in rows))

        # Administrators can read but cannot create reviews.
        self.login("admin@example.com", "password123")
        admin_review = self.client.post(
            f"/api/v1/monitoring-sessions/{self.monitoring_a}/reviews",
            json={"decision": "no_issue"},
        )
        self.assertEqual(admin_review.status_code, 403)
        self.assertEqual(
            self.client.get(
                f"/api/v1/monitoring-sessions/{self.monitoring_b}"
            ).status_code,
            200,
        )

    def test_pagination_totals_reflect_assigned_scope(self):
        self.login("admin@example.com", "password123")
        for _ in range(2):
            self._create_session(self.exam_id)
        db = self.session_factory()
        try:
            other_exam = Exam(
                title="Second Exam",
                duration_minutes=30,
                status="published",
                created_by=self.admin.id,
            )
            db.add(other_exam)
            db.flush()
            other_session = ExamSession(
                exam_id=other_exam.id,
                scheduled_start=datetime.now(timezone.utc),
                scheduled_end=datetime.now(timezone.utc)
                + timedelta(hours=1),
            )
            db.add(other_session)
            db.commit()
        finally:
            db.close()
        self.login("supervisor@example.com", "password123")
        page = self.client.get("/api/v1/exam-sessions?limit=1&offset=0")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.json()["total"], 1)
        self.assertEqual(len(page.json()["items"]), 1)
        exams = self.client.get("/api/v1/exams?limit=1&offset=0")
        self.assertEqual(exams.status_code, 200)
        self.assertEqual(exams.json()["total"], 1)

    def test_supervisor_management_endpoints_forbidden(self):
        self.login("admin@example.com", "password123")
        participant = self.client.post(
            f"/api/v1/exam-sessions/{self.session_b}/participants",
            json={"student_id": self.student.id},
        )
        self.assertEqual(participant.status_code, 201)
        participant_id = participant.json()["id"]

        self.login("supervisor@example.com", "password123")
        now = datetime.now(timezone.utc)
        responses = [
            self.client.post(
                "/api/v1/exams",
                json={"title": "No", "duration_minutes": 30},
            ),
            self.client.patch(
                f"/api/v1/exams/{self.exam_id}", json={"title": "No"}
            ),
            self.client.delete(f"/api/v1/exams/{self.exam_id}"),
            self.client.post(
                "/api/v1/exam-sessions",
                json={
                    "exam_id": self.exam_id,
                    "scheduled_start": now.isoformat(),
                    "scheduled_end": (now + timedelta(hours=1)).isoformat(),
                },
            ),
            self.client.patch(
                f"/api/v1/exam-sessions/{self.session_a}",
                json={"status": "cancelled"},
            ),
            self.client.delete(f"/api/v1/exam-sessions/{self.session_a}"),
            self.client.post(
                f"/api/v1/exam-sessions/{self.session_a}/participants",
                json={"student_id": self.student.id},
            ),
            self.client.patch(
                f"/api/v1/participants/{participant_id}",
                json={"join_status": "absent"},
            ),
        ]
        for response in responses:
            self.assertEqual(response.status_code, 403, response.text)


class SupervisorAccountLifecycleTests(
    ApiIntegrationTestBase, unittest.TestCase
):
    def setUp(self):
        super().setUp()
        session = self.session_factory()
        self.admin = seed_user(
            session, email="admin@example.com", password="password123",
            role="administrator",
        )
        self.supervisor = seed_user(
            session, email="supervisor@example.com", password="password123",
            role="supervisor",
        )
        self.student = seed_user(
            session, email="student@example.com", password="password123",
            role="student",
        )
        session.close()

        self.login("admin@example.com", "password123")
        exam = self.client.post(
            "/api/v1/exams",
            json={"title": "Lifecycle Exam", "duration_minutes": 30},
        )
        self.exam_id = exam.json()["id"]
        publish = self.client.patch(
            f"/api/v1/exams/{self.exam_id}",
            json={"status": "published"},
        )
        self.assertEqual(publish.status_code, 200, publish.text)
        now = datetime.now(timezone.utc)
        exam_session = self.client.post(
            "/api/v1/exam-sessions",
            json={
                "exam_id": self.exam_id,
                "scheduled_start": (now - timedelta(minutes=5)).isoformat(),
                "scheduled_end": (now + timedelta(hours=1)).isoformat(),
            },
        )
        self.session_id = exam_session.json()["id"]
        fixture = self.session_factory()
        self.assignment = seed_supervisor_assignment(
            fixture,
            exam_session_id=self.session_id,
            supervisor_id=self.supervisor.id,
            assigned_by=self.admin.id,
        )
        fixture.close()

    def test_disabled_supervisor_denied_and_reenabled_restores(self):
        self.login("supervisor@example.com", "password123")
        self.assertEqual(
            self.client.get(
                f"/api/v1/exam-sessions/{self.session_id}"
            ).status_code,
            200,
        )
        self.login("admin@example.com", "password123")
        disable = self.client.patch(
            f"/api/v1/users/{self.supervisor.id}",
            json={"status": "disabled"},
        )
        self.assertEqual(disable.status_code, 200)
        # Existing token no longer authenticates and login fails.
        self.client.headers.pop("Authorization", None)
        denied_login = self.client.post(
            "/api/v1/auth/login",
            json={"email": "supervisor@example.com", "password": "password123"},
        )
        self.assertEqual(denied_login.status_code, 401)

        self.login("admin@example.com", "password123")
        enable = self.client.patch(
            f"/api/v1/users/{self.supervisor.id}",
            json={"status": "active"},
        )
        self.assertEqual(enable.status_code, 200)
        self.login("supervisor@example.com", "password123")
        self.assertEqual(
            self.client.get(
                f"/api/v1/exam-sessions/{self.session_id}"
            ).status_code,
            200,
        )

    def test_role_change_blocked_with_active_assignment(self):
        self.login("admin@example.com", "password123")
        response = self.client.patch(
            f"/api/v1/users/{self.supervisor.id}",
            json={"role": "student"},
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.json()["error"]["code"],
            "supervisor_has_active_assignments",
        )
        self.assertEqual(
            self.client.get(f"/api/v1/users/{self.supervisor.id}").json()[
                "role"
            ],
            "supervisor",
        )
        unassign = self.client.delete(
            f"/api/v1/exam-sessions/{self.session_id}/supervisors/"
            f"{self.supervisor.id}"
        )
        self.assertEqual(unassign.status_code, 204)
        changed = self.client.patch(
            f"/api/v1/users/{self.supervisor.id}",
            json={"role": "student"},
        )
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(changed.json()["role"], "student")

    def test_physical_delete_blocked_and_history_kept(self):
        # Close the active row so history exists, then delete the user.
        self.client.delete(
            f"/api/v1/exam-sessions/{self.session_id}/supervisors/"
            f"{self.supervisor.id}"
        )
        response = self.client.delete(
            f"/api/v1/users/{self.supervisor.id}"
        )
        self.assertEqual(response.status_code, 204)
        user = self.client.get(f"/api/v1/users/{self.supervisor.id}")
        self.assertEqual(user.status_code, 200)
        self.assertEqual(user.json()["status"], "disabled")
        db = self.session_factory()
        try:
            rows = list(
                db.scalars(
                    select(ExamSessionSupervisor).where(
                        ExamSessionSupervisor.supervisor_id
                        == self.supervisor.id
                    )
                ).all()
            )
        finally:
            db.close()
        self.assertEqual(len(rows), 1)
        self.assertIsNotNone(rows[0].unassigned_at)
        self.assertEqual(rows[0].assigned_by, self.admin.id)


class SupervisorAssignmentModelAndMigrationTests(unittest.TestCase):
    def setUp(self):
        self.engine = _make_fk_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )
        self.session = self.Session()
        self.admin = User(
            id=str(uuid.uuid4()),
            email="admin@example.com",
            full_name="Admin",
            password_hash=hash_password("password123"),
            role="administrator",
            status="active",
        )
        self.supervisor = User(
            id=str(uuid.uuid4()),
            email="supervisor@example.com",
            full_name="Supervisor",
            password_hash=hash_password("password123"),
            role="supervisor",
            status="active",
        )
        self.disabled_supervisor = User(
            id=str(uuid.uuid4()),
            email="disabled@example.com",
            full_name="Disabled Supervisor",
            password_hash=hash_password("password123"),
            role="supervisor",
            status="disabled",
        )
        self.changed_role = User(
            id=str(uuid.uuid4()),
            email="changed@example.com",
            full_name="Changed Role",
            password_hash=hash_password("password123"),
            role="student",
            status="active",
        )
        self.session.add_all(
            [self.admin, self.supervisor]
        )
        self.session.commit()
        self.exam = Exam(
            title="Exam",
            duration_minutes=30,
            status="published",
            created_by=self.supervisor.id,
        )
        self.session.add(self.exam)
        self.session.flush()
        self.exam_session = ExamSession(
            exam_id=self.exam.id,
            scheduled_start=datetime.now(timezone.utc),
            scheduled_end=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        self.session.add(self.exam_session)
        self.session.commit()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_constraints_and_fk_behavior(self):
        now = datetime.now(timezone.utc)
        active = ExamSessionSupervisor(
            exam_session_id=self.exam_session.id,
            supervisor_id=self.supervisor.id,
            assigned_by=self.admin.id,
            assigned_at=now,
        )
        self.session.add(active)
        self.session.commit()

        duplicate = ExamSessionSupervisor(
            exam_session_id=self.exam_session.id,
            supervisor_id=self.supervisor.id,
            assigned_by=self.admin.id,
            assigned_at=now,
        )
        self.session.add(duplicate)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

        # Historical inactive row for the same pair is allowed.
        history = ExamSessionSupervisor(
            exam_session_id=self.exam_session.id,
            supervisor_id=self.supervisor.id,
            assigned_by=self.admin.id,
            assigned_at=now - timedelta(hours=2),
            unassigned_by=self.admin.id,
            unassigned_at=now - timedelta(hours=1),
        )
        self.session.add(history)
        self.session.commit()

        # Unassignment cannot predate assignment.
        bad = ExamSessionSupervisor(
            exam_session_id=self.exam_session.id,
            supervisor_id=self.supervisor.id,
            assigned_at=now,
            unassigned_at=now - timedelta(minutes=1),
        )
        self.session.add(bad)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

        # Supervisor FK restricts physical deletion.
        from sqlalchemy import delete

        with self.assertRaises(IntegrityError):
            self.session.execute(
                delete(User).where(User.id == self.supervisor.id)
            )
            self.session.commit()
        self.session.rollback()

        # Session deletion cascades assignment rows.
        self.session.execute(
            delete(ExamSession).where(
                ExamSession.id == self.exam_session.id
            )
        )
        self.session.commit()
        remaining = self.session.scalars(
            select(ExamSessionSupervisor).where(
                ExamSessionSupervisor.exam_session_id
                == self.exam_session.id
            )
        ).all()
        self.assertEqual(remaining, [])

    def test_legacy_backfill_is_complete_and_idempotent(self):
        engine = _make_fk_engine()
        Session = sessionmaker(bind=engine, expire_on_commit=False)
        db = Session()
        try:
            admin = User(
                id=str(uuid.uuid4()),
                email="admin@example.com",
                full_name="Admin",
                password_hash="hash",
                role="administrator",
                status="active",
            )
            supervisor = User(
                id=str(uuid.uuid4()),
                email="supervisor@example.com",
                full_name="Supervisor",
                password_hash="hash",
                role="supervisor",
                status="active",
            )
            disabled_sup = User(
                id=str(uuid.uuid4()),
                email="disabled@example.com",
                full_name="Disabled",
                password_hash="hash",
                role="supervisor",
                status="disabled",
            )
            student = User(
                id=str(uuid.uuid4()),
                email="student@example.com",
                full_name="Student",
                password_hash="hash",
                role="student",
                status="active",
            )
            db.add_all([admin, supervisor, disabled_sup, student])
            db.flush()
            now = datetime.now(timezone.utc)
            supervisor_exam = Exam(
                title="Supervisor Exam",
                duration_minutes=30,
                status="published",
                created_by=supervisor.id,
            )
            disabled_exam = Exam(
                title="Disabled Exam",
                duration_minutes=30,
                status="published",
                created_by=disabled_sup.id,
            )
            student_exam = Exam(
                title="Student Created",
                duration_minutes=30,
                status="published",
                created_by=student.id,
            )
            db.add_all([supervisor_exam, disabled_exam, student_exam])
            db.flush()
            supervisor_sessions = [
                ExamSession(
                    exam_id=supervisor_exam.id,
                    scheduled_start=now,
                    scheduled_end=now + timedelta(hours=1),
                    status=status,
                )
                for status in ("scheduled", "running", "finished", "cancelled")
            ]
            disabled_session = ExamSession(
                exam_id=disabled_exam.id,
                scheduled_start=now,
                scheduled_end=now + timedelta(hours=1),
            )
            student_session = ExamSession(
                exam_id=student_exam.id,
                scheduled_start=now,
                scheduled_end=now + timedelta(hours=1),
            )
            db.add_all(
                supervisor_sessions
                + [disabled_session, student_session]
            )
            db.commit()

            # Pre-existing active assignment must not be duplicated.
            db.add(
                ExamSessionSupervisor(
                    exam_session_id=supervisor_sessions[0].id,
                    supervisor_id=supervisor.id,
                    assigned_at=now,
                )
            )
            db.commit()

            module = _load_migration_module()
            count = module.backfill_legacy_supervisor_assignments(
                db.connection()
            )
            db.commit()
            self.assertEqual(count, 4)
            second = module.backfill_legacy_supervisor_assignments(
                db.connection()
            )
            db.commit()
            self.assertEqual(second, 0)

            rows = list(db.scalars(select(ExamSessionSupervisor)).all())
            self.assertEqual(len(rows), 5)
            self.assertTrue(
                all(row.assigned_by is None for row in rows)
            )
            self.assertTrue(
                all(row.unassigned_at is None for row in rows)
            )
            pairs = {
                (row.exam_session_id, row.supervisor_id) for row in rows
            }
            for exam_session in supervisor_sessions:
                self.assertIn((exam_session.id, supervisor.id), pairs)
            self.assertIn((disabled_session.id, disabled_sup.id), pairs)
            self.assertNotIn(
                (student_session.id, student.id), pairs
            )
        finally:
            db.close()
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
