"""True process-restart recovery test for monitoring sessions (Phase 9.2-C6-C).

Uses only the dedicated E2E database (exam_monitoring_e2e_test). Spawns a
dedicated backend process on a free port, starts a FakeWorker-backed
monitoring session, kills the process with SIGKILL (no graceful shutdown
path), then spawns a fresh process against the same database and verifies
startup reconciliation moves the stale session to ``disconnected``.
"""

import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(TESTS_DIR))

from e2e_support import (  # noqa: E402
    load_e2e_accounts,
    make_e2e_session_factory,
    verify_e2e_database_identity,
)

EXPECTED_ALEMBIC_REVISION = "k1f2g3h4i5j6"
JWT_SECRET = "e2e-test-jwt-secret-at-least-32-characters-long"


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    # Never collide with the Playwright frontend/backend ports.
    if port in (3000, 8000):
        return _free_port()
    return port


def _http_json(method, url, *, payload=None, token=None, timeout=10):
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(
        url, data=data, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8")
        try:
            body = json.loads(raw)
        except ValueError:
            body = raw
        return error.code, body


def _wait_health(port, process, log_path, timeout=30.0):
    url = f"http://127.0.0.1:{port}/api/v1/health"
    deadline = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < deadline:
        if process.poll() is not None:
            log_text = Path(log_path).read_text(encoding="utf-8", errors="replace")
            raise AssertionError(
                f"backend process exited early with code {process.returncode}:\n"
                f"{log_text}"
            )
        try:
            status, _body = _http_json("GET", url, timeout=2)
            if status == 200:
                return
        except Exception as error:  # connection refused while starting
            last_error = error
        time.sleep(0.1)
    raise AssertionError(f"backend did not become healthy: {last_error}")


class MonitoringRestartRecoveryE2ETests(unittest.TestCase):
    maxDiff = None

    def _start_backend(self, port, log_path, worker_log):
        env = dict(os.environ)
        env["DATABASE_URL"] = verify_e2e_database_identity()
        env["JWT_SECRET"] = JWT_SECRET
        env.pop("POSTGRES_TEST_DATABASE_URL", None)
        log_file = open(log_path, "a", encoding="utf-8")
        process = subprocess.Popen(
            [
                sys.executable,
                str(TESTS_DIR / "e2e_restart_server.py"),
                "--port",
                str(port),
                "--worker-log",
                str(worker_log),
            ],
            cwd=str(BACKEND_DIR),
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            text=True,
        )
        process._log_file = log_file
        return process

    def _stop_process(self, process):
        if process is None:
            return
        try:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)
        except Exception:
            pass
        finally:
            log_file = getattr(process, "_log_file", None)
            if log_file is not None:
                try:
                    log_file.close()
                except Exception:
                    pass

    def _worker_events(self, worker_log):
        path = Path(worker_log)
        if not path.exists():
            return []
        return [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def _cleanup_disposable(self, session_factory, disposable):
        """Delete only the exact disposable rows created by this test."""
        if not disposable or "monitoring_session_id" not in disposable:
            return
        from sqlalchemy import text

        session = session_factory()
        try:
            session.execute(
                text(
                    "DELETE FROM auth_sessions WHERE user_id IN (:sup, :stu)"
                ),
                {
                    "sup": disposable["supervisor_id"],
                    "stu": disposable["student_id"],
                },
            )
            session.execute(
                text(
                    "DELETE FROM monitoring_sessions "
                    "WHERE id = :id AND participant_id = :pid"
                ),
                {
                    "id": disposable["monitoring_session_id"],
                    "pid": disposable["participant_id"],
                },
            )
            session.execute(
                text(
                    "DELETE FROM monitoring_notice_acknowledgements "
                    "WHERE exam_session_id = :esid "
                    "AND student_id = :stu"
                ),
                {
                    "esid": disposable["exam_session_id"],
                    "stu": disposable["student_id"],
                },
            )
            session.execute(
                text(
                    "DELETE FROM participants "
                    "WHERE id = :id AND exam_session_id = :esid"
                ),
                {
                    "id": disposable["participant_id"],
                    "esid": disposable["exam_session_id"],
                },
            )
            session.execute(
                text(
                    "DELETE FROM exam_session_supervisors "
                    "WHERE exam_session_id = :esid"
                ),
                {"esid": disposable["exam_session_id"]},
            )
            session.execute(
                text(
                    "DELETE FROM exam_sessions "
                    "WHERE id = :id AND exam_id = :exam_id"
                ),
                {
                    "id": disposable["exam_session_id"],
                    "exam_id": disposable["exam_id"],
                },
            )
            session.execute(
                text(
                    "DELETE FROM exams "
                    "WHERE id = :id AND created_by = :sup"
                ),
                {
                    "id": disposable["exam_id"],
                    "sup": disposable["supervisor_id"],
                },
            )
            session.execute(
                text(
                    "DELETE FROM users WHERE id IN (:sup, :stu) "
                    "AND email IN (:sup_email, :stu_email)"
                ),
                {
                    "sup": disposable["supervisor_id"],
                    "stu": disposable["student_id"],
                    "sup_email": disposable["supervisor_email"],
                    "stu_email": disposable["student_email"],
                },
            )
            session.commit()
        except Exception as error:
            session.rollback()
            print(f"RESTART_RECOVERY_CLEANUP_ERROR {type(error).__name__}: {error}")
        finally:
            session.close()

    def _protected_snapshot(self, session, accounts):
        from sqlalchemy import text

        emails = []
        for key in ("E2E_STUDENT_A_EMAIL_ACTUAL", "E2E_STUDENT_B_EMAIL_ACTUAL"):
            email = accounts.get(key) or accounts.get(key.replace("_ACTUAL", ""))
            if email:
                emails.append(email)
        rows = session.execute(
            text(
                "SELECT ms.id, ms.status, ms.worker_instance_id, "
                "ms.worker_generation, "
                "(SELECT count(*) FROM monitoring_events e "
                " WHERE e.monitoring_session_id = ms.id), "
                "(SELECT count(*) FROM supervisor_reviews r "
                " WHERE r.monitoring_session_id = ms.id) "
                "FROM monitoring_sessions ms "
                "JOIN participants p ON p.id = ms.participant_id "
                "JOIN users u ON u.id = p.student_id "
                "WHERE u.email = ANY(:emails) "
                "ORDER BY ms.id"
            ),
            {"emails": emails},
        ).fetchall()
        return [
            (str(r[0]), r[1], str(r[2]), int(r[3]), int(r[4]), int(r[5]))
            for r in rows
        ]

    def test_process_kill_restart_reconciles_active_monitoring_session(self):
        # 1. Safeguards: configuration, actual DB identity, migration revision.
        database_url = verify_e2e_database_identity()
        session_factory, engine = make_e2e_session_factory(database_url)
        from sqlalchemy import text

        with engine.connect() as connection:
            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar()
        self.assertEqual(revision, EXPECTED_ALEMBIC_REVISION)

        accounts = load_e2e_accounts()
        protected_before_session = session_factory()
        protected_before = self._protected_snapshot(
            protected_before_session, accounts
        )
        protected_before_session.close()
        self.assertGreater(len(protected_before), 0)

        # 2. Disposable records owned by this test only.
        token = uuid.uuid4().hex[:12]
        supervisor_email = f"e2e-restart-supervisor-{token}@example.test"
        student_email = f"e2e-restart-student-{token}@example.test"
        password = "RestartTestPass123!"
        now = datetime.now(timezone.utc)

        from api.models.exam_session_supervisor import (
            ExamSessionSupervisor,
        )
        from api.services.exam_service import ExamService
        from api.services.participant_service import ParticipantService
        from api.services.user_service import UserService

        setup_session = session_factory()
        disposable = {}
        try:
            user_service = UserService()
            supervisor = user_service.create_user(
                setup_session,
                email=supervisor_email,
                full_name="Restart Test Supervisor",
                password=password,
                role="supervisor",
            )
            student = user_service.create_user(
                setup_session,
                email=student_email,
                full_name="Restart Test Student",
                password=password,
                role="student",
            )
            setup_session.flush()
            exam_service = ExamService()
            exam = exam_service.create_exam(
                setup_session,
                title=f"Restart Recovery Exam {token}",
                description="Disposable restart recovery test exam",
                scheduled_start=now - timedelta(minutes=5),
                scheduled_end=now + timedelta(hours=2),
                duration_minutes=30,
                status="draft",
                created_by=supervisor.id,
            )
            exam_service.update_exam(
                setup_session, exam, status="published"
            )
            setup_session.flush()
            exam_session = exam_service.create_exam_session(
                setup_session,
                exam_id=exam.id,
                scheduled_start=now - timedelta(minutes=5),
                scheduled_end=now + timedelta(hours=2),
            )
            exam_service.start_exam_session(setup_session, exam_session)
            setup_session.flush()
            setup_session.add(
                ExamSessionSupervisor(
                    id=str(uuid.uuid4()),
                    exam_session_id=exam_session.id,
                    supervisor_id=supervisor.id,
                    assigned_at=now,
                )
            )
            setup_session.flush()
            participant_service = ParticipantService()
            participant = participant_service.assign_participant(
                setup_session,
                exam_session_id=exam_session.id,
                student_id=student.id,
            )
            setup_session.flush()
            participant_service.join(
                setup_session, participant=participant, now=now
            )
            setup_session.commit()
            disposable = {
                "supervisor_id": str(supervisor.id),
                "student_id": str(student.id),
                "exam_id": str(exam.id),
                "exam_session_id": str(exam_session.id),
                "participant_id": str(participant.id),
                "supervisor_email": supervisor_email,
                "student_email": student_email,
            }
        finally:
            setup_session.close()

        # 3. First backend process.
        temp_dir = Path(tempfile.mkdtemp(prefix="e2e-restart-"))
        worker_log = temp_dir / "workers.jsonl"
        log1 = temp_dir / "server1.log"
        log2 = temp_dir / "server2.log"
        port1 = _free_port()
        port2 = None
        process1 = None
        process2 = None

        try:
            process1 = self._start_backend(port1, log1, worker_log)
            _wait_health(port1, process1, log1)
            pid1 = process1.pid

            base1 = f"http://127.0.0.1:{port1}/api/v1"

            # 4. Start a FakeWorker-backed monitoring session via the API.
            status, login_body = _http_json(
                "POST",
                f"{base1}/auth/login",
                payload={"email": student_email, "password": password},
            )
            self.assertEqual(status, 200, login_body)
            student_token = login_body["access_token"]

            ack_status, ack_body = _http_json(
                "POST",
                f"{base1}/exam-sessions/{disposable['exam_session_id']}"
                "/monitoring-notice-acknowledgement",
                token=student_token,
                payload={"notice_version": "1"},
            )
            self.assertEqual(ack_status, 200, ack_body)

            status, start_body = _http_json(
                "POST",
                f"{base1}/exam-sessions/{disposable['exam_session_id']}"
                "/monitoring-session",
                token=student_token,
            )
            self.assertEqual(status, 201, start_body)
            # Student start responses intentionally omit worker internals.
            self.assertEqual(
                start_body["monitoring_session"]["status"], "connecting"
            )
            monitoring_id = start_body["monitoring_session"]["id"]
            disposable["monitoring_session_id"] = monitoring_id

            check = session_factory()
            try:
                row = check.execute(
                    text(
                        "SELECT status, worker_instance_id, worker_generation "
                        "FROM monitoring_sessions WHERE id = :id"
                    ),
                    {"id": monitoring_id},
                ).fetchone()
            finally:
                check.close()
            self.assertIsNotNone(row)
            persisted_status_before = row[0]
            worker_instance_id_before = str(row[1])
            worker_generation_before = int(row[2])
            self.assertEqual(persisted_status_before, "connecting")

            events = self._worker_events(worker_log)
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["pid"], pid1)
            self.assertEqual(
                events[0]["monitoring_session_id"], monitoring_id
            )

            # 5. Unexpected termination: SIGKILL, no graceful shutdown path.
            if os.name == "posix":
                os.kill(pid1, signal.SIGKILL)
            else:
                process1.kill()
            process1.wait(timeout=10)
            self.assertIsNotNone(process1.poll())
            self.assertNotEqual(process1.returncode, 0)

            # No graceful shutdown happened: row is still active.
            check = session_factory()
            try:
                row = check.execute(
                    text(
                        "SELECT status, worker_instance_id, worker_generation "
                        "FROM monitoring_sessions WHERE id = :id"
                    ),
                    {"id": monitoring_id},
                ).fetchone()
            finally:
                check.close()
            self.assertEqual(row[0], "connecting")
            self.assertEqual(str(row[1]), worker_instance_id_before)

            # 6. Fresh backend process against the same isolated E2E DB.
            port2 = _free_port()
            process2 = self._start_backend(port2, log2, worker_log)
            _wait_health(port2, process2, log2)
            pid2 = process2.pid
            self.assertNotEqual(pid1, pid2)
            log2_text = log2.read_text(encoding="utf-8", errors="replace")
            self.assertIn(f'"pid": {pid2}', log2_text)

            # 7-8. Startup reconciliation marked the stale session disconnected.
            check = session_factory()
            try:
                row = check.execute(
                    text(
                        "SELECT status, worker_instance_id, worker_generation "
                        "FROM monitoring_sessions WHERE id = :id"
                    ),
                    {"id": monitoring_id},
                ).fetchone()
                session_count = check.execute(
                    text(
                        "SELECT count(*) FROM monitoring_sessions "
                        "WHERE participant_id = :pid"
                    ),
                    {"pid": disposable["participant_id"]},
                ).scalar()
            finally:
                check.close()
            self.assertEqual(row[0], "disconnected")
            self.assertEqual(str(row[1]), worker_instance_id_before)
            self.assertEqual(int(row[2]), worker_generation_before)
            self.assertEqual(session_count, 1)

            # 10. No duplicate worker was constructed in the fresh process.
            events = self._worker_events(worker_log)
            self.assertEqual(len(events), 1)

            # 9. Session remains accessible through authenticated API.
            base2 = f"http://127.0.0.1:{port2}/api/v1"
            status, login_body = _http_json(
                "POST",
                f"{base2}/auth/login",
                payload={"email": student_email, "password": password},
            )
            self.assertEqual(status, 200, login_body)
            student_token2 = login_body["access_token"]

            status, detail = _http_json(
                "GET",
                f"{base2}/monitoring-sessions/{monitoring_id}",
                token=student_token2,
            )
            self.assertEqual(status, 200, detail)
            self.assertEqual(detail["id"], monitoring_id)
            self.assertEqual(detail["status"], "disconnected")

            status, supervisor_login = _http_json(
                "POST",
                f"{base2}/auth/login",
                payload={"email": supervisor_email, "password": password},
            )
            self.assertEqual(status, 200, supervisor_login)
            supervisor_token2 = supervisor_login["access_token"]
            status, supervisor_detail = _http_json(
                "GET",
                f"{base2}/monitoring-sessions/{monitoring_id}",
                token=supervisor_token2,
            )
            self.assertEqual(status, 200, supervisor_detail)
            self.assertEqual(supervisor_detail["status"], "disconnected")

            status, events_body = _http_json(
                "GET",
                f"{base2}/monitoring-sessions/{monitoring_id}/events",
                token=supervisor_token2,
            )
            self.assertEqual(status, 200, events_body)
            status, reviews_body = _http_json(
                "GET",
                f"{base2}/monitoring-sessions/{monitoring_id}/reviews",
                token=supervisor_token2,
            )
            self.assertEqual(status, 200, reviews_body)
            status, mine = _http_json(
                "GET", f"{base2}/me/monitoring-sessions", token=student_token2
            )
            self.assertEqual(status, 200, mine)
            ids = [item["id"] for item in mine.get("items", [])]
            self.assertIn(monitoring_id, ids)

            # Protected C4/C5 data unchanged.
            protected_after_session = session_factory()
            try:
                protected_after = self._protected_snapshot(
                    protected_after_session, accounts
                )
            finally:
                protected_after_session.close()
            self.assertEqual(protected_after, protected_before)

            print(
                "RESTART_RECOVERY_EVIDENCE "
                + json.dumps(
                    {
                        "monitoring_session_id": monitoring_id,
                        "pid_before": pid1,
                        "pid_after": pid2,
                        "status_before": persisted_status_before,
                        "status_after": row[0],
                        "worker_instance_id": worker_instance_id_before,
                        "worker_generation": worker_generation_before,
                        "worker_constructions": len(events),
                        "disposable": disposable,
                    },
                    sort_keys=True,
                )
            )
        finally:
            self._stop_process(process1)
            self._stop_process(process2)
            self._cleanup_disposable(session_factory, disposable)
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
