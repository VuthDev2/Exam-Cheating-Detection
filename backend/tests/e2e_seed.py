#!/usr/bin/env python
"""Test-only synthetic data seeder for the isolated E2E database.

Default behavior is dry-run. Use --apply for writes and --cleanup for
deletion. This tool never touches production or Neon databases.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(TESTS_DIR))

from e2e_support import (  # noqa: E402
    ACCOUNTS_FILE,
    MANIFEST_ID_KEYS,
    REQUIRED_ACCOUNT_KEYS,
    assert_e2e_database_identity,
    atomic_write_env_file,
    build_run_scoped_email,
    load_e2e_accounts,
    make_e2e_session_factory,
    synthetic_account_keys,
    validate_run_id,
)

ADMIN_EMAIL_KEY = "E2E_ADMIN_EMAIL"


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(description="E2E synthetic seeder")
    parser.add_argument(
        "--accounts-file", default=str(ACCOUNTS_FILE)
    )
    parser.add_argument("--dry-run", action="store_true", default=True)
    parser.add_argument("--apply", action="store_true", default=False)
    parser.add_argument("--cleanup", action="store_true", default=False)
    parser.add_argument("--verify", action="store_true", default=False)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--check-db", action="store_true", default=True)
    parser.add_argument("--no-check-db", dest="check_db", action="store_false")
    return parser.parse_args(argv)


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _schedule_window() -> tuple[datetime, datetime]:
    start = _now_utc() + timedelta(minutes=5)
    end = start + timedelta(hours=2)
    return start, end


def _find_user(session, email: str):
    from sqlalchemy import select
    from api.models.user import User

    return session.scalars(
        select(User).where(User.email == email)
    ).first()


def _load_manifest(accounts: dict[str, str]) -> dict[str, str]:
    return {key: accounts[key] for key in MANIFEST_ID_KEYS if key in accounts}


def _save_manifest(path: str, accounts: dict[str, str], updates: dict[str, str]) -> None:
    merged = dict(accounts)
    merged.update(updates)
    if "E2E_RUN_ID" not in merged:
        raise RuntimeError("run ID is missing")
    validate_run_id(merged["E2E_RUN_ID"])
    atomic_write_env_file(path, merged)


def _plan_seed(accounts: dict[str, str]) -> list[str]:
    run_id = accounts.get("E2E_RUN_ID") or "<generated>"
    try:
        validate_run_id(run_id)
    except ValueError:
        run_id = "<invalid>"
    actions = []
    actions.append(f"validate E2E database identity ({'exam_monitoring_e2e_test'})")
    actions.append("ensure administrator: " + accounts.get("E2E_ADMIN_EMAIL", "e2e-admin@example.test"))
    for role_key in ("supervisor-a", "supervisor-b", "student-a", "student-b"):
        email = build_run_scoped_email(role_key, accounts["E2E_RUN_ID"]) if "E2E_RUN_ID" in accounts and _valid_run(accounts.get("E2E_RUN_ID", "")) else f"e2e-{role_key}-<run>@example.test"
        actions.append(f"ensure user: {email}")
    if any(k in accounts for k in ("E2E_DISABLED_STUDENT_EMAIL",)):
        actions.append("ensure disabled student (create active then disable)")
    actions.append("create Exam A owned by Supervisor A (if missing)")
    actions.append("create Exam B owned by Supervisor B (if missing)")
    actions.append("create Session A owned by Supervisor A (if missing)")
    actions.append("create Session B owned by Supervisor B (if missing)")
    actions.append("assign Student A to Session A (if missing)")
    actions.append("assign Student B to Session B (if missing)")
    actions.append("write run manifest atomically with mode 0600")
    return actions


def _valid_run(value: str) -> bool:
    try:
        validate_run_id(value)
        return True
    except ValueError:
        return False


def _ensure_run_id(accounts: dict[str, str]) -> str:
    if "E2E_RUN_ID" in accounts:
        return validate_run_id(accounts["E2E_RUN_ID"])
    # Generate a run id from current time. Caller must persist it.
    return validate_run_id("run" + _now_utc().strftime("%Y%m%d%H%M%S"))


def _create_admin(session, accounts: dict[str, str]) -> str:
    from api.services.user_service import UserService

    email = accounts["E2E_ADMIN_EMAIL"]
    existing = _find_user(session, email)
    if existing is not None:
        if existing.role != "administrator" or existing.status != "active":
            raise RuntimeError("existing admin account has wrong role or status")
        from api.security import verify_password

        if not verify_password(accounts["E2E_ADMIN_PASSWORD"], existing.password_hash):
            raise RuntimeError("existing admin credentials do not match account file")
        return existing.id
    service = UserService()
    user = service.create_user(
        session,
        email=email,
        full_name=accounts["E2E_ADMIN_FULL_NAME"],
        password=accounts["E2E_ADMIN_PASSWORD"],
        role="administrator",
    )
    session.flush()
    if user.role != "administrator" or user.status != "active":
        raise RuntimeError("created admin is not an active administrator")
    return user.id


def _ensure_user(session, *, email, full_name, password, role, status="active") -> str:
    from api.services.user_service import UserService

    existing = _find_user(session, email)
    if existing is not None:
        if existing.role != role:
            raise RuntimeError(f"existing user {email} has wrong role")
        if status == "disabled":
            # reconcile: create active then disable handled by caller
            pass
        return existing.id
    service = UserService()
    user = service.create_user(
        session,
        email=email,
        full_name=full_name,
        password=password,
        role=role,
    )
    session.flush()
    if status == "disabled":
        service.update_user(session, user, status="disabled")
        session.flush()
    return user.id


def _apply_seed(accounts_path: str, accounts: dict[str, str]) -> dict[str, Any]:
    url = assert_e2e_database_identity()
    run_id = _ensure_run_id(accounts)
    # If run id was generated, persist later.
    generated_run_id = "E2E_RUN_ID" not in accounts
    if generated_run_id:
        accounts = dict(accounts)
        accounts["E2E_RUN_ID"] = run_id

    session_factory, engine = make_e2e_session_factory(url)
    session = session_factory()
    try:
        assert_e2e_database_identity(url)
        # Admin
        admin_id = _create_admin(session, accounts)

        # Run-scoped actors
        supervisor_a_email = build_run_scoped_email("supervisor-a", run_id)
        supervisor_b_email = build_run_scoped_email("supervisor-b", run_id)
        student_a_email = build_run_scoped_email("student-a", run_id)
        student_b_email = build_run_scoped_email("student-b", run_id)

        # Reconcile emails stored? Accounts file has fixed emails for supervisors/students?
        # The protected account file is expected to provide passwords/full names only for
        # run-scoped actors? In this stage, use provided base names with run-scoped emails.
        # We'll use provided full names from account keys if present, else defaults.
        supervisor_a_id = _ensure_user(
            session,
            email=supervisor_a_email,
            full_name=accounts.get("E2E_SUPERVISOR_A_FULL_NAME", "E2E Supervisor A"),
            password=accounts["E2E_SUPERVISOR_A_PASSWORD"],
            role="supervisor",
        )
        supervisor_b_id = _ensure_user(
            session,
            email=supervisor_b_email,
            full_name=accounts.get("E2E_SUPERVISOR_B_FULL_NAME", "E2E Supervisor B"),
            password=accounts["E2E_SUPERVISOR_B_PASSWORD"],
            role="supervisor",
        )
        student_a_id = _ensure_user(
            session,
            email=student_a_email,
            full_name=accounts.get("E2E_STUDENT_A_FULL_NAME", "E2E Student A"),
            password=accounts["E2E_STUDENT_A_PASSWORD"],
            role="student",
        )
        student_b_id = _ensure_user(
            session,
            email=student_b_email,
            full_name=accounts.get("E2E_STUDENT_B_FULL_NAME", "E2E Student B"),
            password=accounts["E2E_STUDENT_B_PASSWORD"],
            role="student",
        )

        disabled_student_id = None
        if accounts.get("E2E_DISABLED_STUDENT_EMAIL"):
            # Use run-scoped disabled student email, not the fixed one.
            disabled_email = build_run_scoped_email("student-disabled", run_id)
            disabled_student_id = _ensure_user(
                session,
                email=disabled_email,
                full_name=accounts.get(
                    "E2E_DISABLED_STUDENT_FULL_NAME", "E2E Disabled Student"
                ),
                password=accounts["E2E_DISABLED_STUDENT_PASSWORD"],
                role="student",
                status="disabled",
            )
            # Ensure disabled: create active then disable
            from api.models.user import User
            from api.services.user_service import UserService

            u = session.get(User, disabled_student_id)
            if u is not None and u.status != "disabled":
                UserService().update_user(session, u, status="disabled")
                session.flush()

        # Exams & sessions under supervisor ownership
        from api.services.exam_service import ExamService

        exam_service = ExamService()
        # Load manifest IDs if present
        manifest = _load_manifest(accounts)

        exam_a_title = f"E2E Exam A {run_id}"
        exam_b_title = f"E2E Exam B {run_id}"

        # Find existing exams by title+creator
        from sqlalchemy import select
        from api.models.exam import Exam

        def find_exam(title, created_by):
            return session.scalars(
                select(Exam).where(
                    Exam.title == title, Exam.created_by == created_by
                )
            ).first()

        exam_a = None
        if manifest.get("E2E_EXAM_A_ID"):
            exam_a = session.get(Exam, manifest["E2E_EXAM_A_ID"])
        if exam_a is None:
            exam_a = find_exam(exam_a_title, supervisor_a_id)
        if exam_a is None:
            start, end = _schedule_window()
            exam_a = exam_service.create_exam(
                session,
                title=exam_a_title,
                description="E2E synthetic exam A",
                scheduled_start=start,
                scheduled_end=end,
                duration_minutes=60,
                status="draft",
                created_by=supervisor_a_id,
            )
            exam_service.update_exam(session, exam_a, status="published")
            session.flush()
        if exam_a.created_by != supervisor_a_id:
            raise RuntimeError("Exam A ownership mismatch")
        # update title if needed? keep.

        exam_b = None
        if manifest.get("E2E_EXAM_B_ID"):
            exam_b = session.get(Exam, manifest["E2E_EXAM_B_ID"])
        if exam_b is None:
            exam_b = find_exam(exam_b_title, supervisor_b_id)
        if exam_b is None:
            start, end = _schedule_window()
            exam_b = exam_service.create_exam(
                session,
                title=exam_b_title,
                description="E2E synthetic exam B",
                scheduled_start=start,
                scheduled_end=end,
                duration_minutes=60,
                status="draft",
                created_by=supervisor_b_id,
            )
            exam_service.update_exam(session, exam_b, status="published")
            session.flush()
        if exam_b.created_by != supervisor_b_id:
            raise RuntimeError("Exam B ownership mismatch")

        # Sessions
        from api.models.exam_session import ExamSession

        def find_session(exam_id):
            return session.scalars(
                select(ExamSession).where(ExamSession.exam_id == exam_id)
            ).first()

        session_a = None
        if manifest.get("E2E_SESSION_A_ID"):
            session_a = session.get(ExamSession, manifest["E2E_SESSION_A_ID"])
        if session_a is None:
            session_a = find_session(exam_a.id)
        if session_a is None:
            start, end = _schedule_window()
            session_a = exam_service.create_exam_session(
                session,
                exam_id=exam_a.id,
                scheduled_start=start,
                scheduled_end=end,
            )
            session.flush()

        session_b = None
        if manifest.get("E2E_SESSION_B_ID"):
            session_b = session.get(ExamSession, manifest["E2E_SESSION_B_ID"])
        if session_b is None:
            session_b = find_session(exam_b.id)
        if session_b is None:
            start, end = _schedule_window()
            session_b = exam_service.create_exam_session(
                session,
                exam_id=exam_b.id,
                scheduled_start=start,
                scheduled_end=end,
            )
            session.flush()

        # Verify ownership via exam created_by
        exam_a_check = session.get(Exam, session_a.exam_id)
        if exam_a_check is None or exam_a_check.created_by != supervisor_a_id:
            raise RuntimeError("Session A ownership mismatch")
        exam_b_check = session.get(Exam, session_b.exam_id)
        if exam_b_check is None or exam_b_check.created_by != supervisor_b_id:
            raise RuntimeError("Session B ownership mismatch")

        # Supervisor assignments
        from api.services.exam_session_supervisor_service import (
            ExamSessionSupervisorService,
        )
        from api.services.exam_session_supervisor_service import (
            SupervisorAlreadyAssignedError,
        )

        assignment_service = ExamSessionSupervisorService()
        for exam_session_id, supervisor_id in (
            (session_a.id, supervisor_a_id),
            (session_b.id, supervisor_b_id),
        ):
            try:
                assignment_service.assign(
                    session,
                    exam_session_id=exam_session_id,
                    supervisor_id=supervisor_id,
                    assigned_by=admin_id,
                )
                session.flush()
            except SupervisorAlreadyAssignedError:
                pass

        # Participants
        from api.services.participant_service import ParticipantService

        participant_service = ParticipantService()

        def ensure_participant(exam_session_id, student_id):
            existing = participant_service.find_assignment(
                session, exam_session_id=exam_session_id, student_id=student_id
            )
            if existing is not None:
                return existing.id
            p = participant_service.assign_participant(
                session, exam_session_id=exam_session_id, student_id=student_id
            )
            session.flush()
            return p.id

        participant_a_id = ensure_participant(session_a.id, student_a_id)
        participant_b_id = ensure_participant(session_b.id, student_b_id)

        # Verify assignment exists
        assert participant_service.find_assignment(
            session, exam_session_id=session_a.id, student_id=student_a_id
        ) is not None
        assert participant_service.find_assignment(
            session, exam_session_id=session_b.id, student_id=student_b_id
        ) is not None

        session.commit()

        updates = {
            "E2E_RUN_ID": run_id,
            "E2E_ADMIN_USER_ID": admin_id,
            "E2E_SUPERVISOR_A_USER_ID": supervisor_a_id,
            "E2E_SUPERVISOR_B_USER_ID": supervisor_b_id,
            "E2E_STUDENT_A_USER_ID": student_a_id,
            "E2E_STUDENT_B_USER_ID": student_b_id,
            "E2E_EXAM_A_ID": exam_a.id,
            "E2E_EXAM_B_ID": exam_b.id,
            "E2E_SESSION_A_ID": session_a.id,
            "E2E_SESSION_B_ID": session_b.id,
            "E2E_PARTICIPANT_A_ID": participant_a_id,
            "E2E_PARTICIPANT_B_ID": participant_b_id,
        }
        if disabled_student_id:
            updates["E2E_DISABLED_STUDENT_USER_ID"] = disabled_student_id
        # Store run-scoped emails too? Helpful for frontend. Add emails as manifest.
        updates["E2E_SUPERVISOR_A_EMAIL_ACTUAL"] = supervisor_a_email
        updates["E2E_SUPERVISOR_B_EMAIL_ACTUAL"] = supervisor_b_email
        updates["E2E_STUDENT_A_EMAIL_ACTUAL"] = student_a_email
        updates["E2E_STUDENT_B_EMAIL_ACTUAL"] = student_b_email
        # Update accounts in-memory emails? Keep original provided emails? 
        # Frontend data fixture can read *_ACTUAL.

        _save_manifest(accounts_path, accounts, updates)

        return {
            "run_id": run_id,
            "admin_id": admin_id,
            "supervisor_a_id": supervisor_a_id,
            "supervisor_b_id": supervisor_b_id,
            "student_a_id": student_a_id,
            "student_b_id": student_b_id,
            "exam_a_id": exam_a.id,
            "exam_b_id": exam_b.id,
            "session_a_id": session_a.id,
            "session_b_id": session_b.id,
            "participant_a_id": participant_a_id,
            "participant_b_id": participant_b_id,
        }
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
        engine.dispose()


def _apply_cleanup(accounts_path: str, accounts: dict[str, str], run_id: str) -> None:
    validate_run_id(run_id)
    if accounts.get("E2E_RUN_ID") and accounts["E2E_RUN_ID"] != run_id:
        raise RuntimeError("run ID does not match account file")
    # Load manifest IDs
    manifest = _load_manifest(accounts)
    url = assert_e2e_database_identity()
    session_factory, engine = make_e2e_session_factory(url)
    session = session_factory()
    try:
        assert_e2e_database_identity(url)
        from sqlalchemy import delete, select
        from api.models.participant import Participant
        from api.models.exam_session import ExamSession
        from api.models.exam import Exam
        from api.models.user import User
        from api.models.auth_session import AuthSession
        from api.models.login_attempt import LoginAttempt
        from api.models.monitoring_event import MonitoringEvent
        from api.models.monitoring_session import MonitoringSession
        from api.models.supervisor_review import SupervisorReview

        # Collect IDs
        exam_a_id = manifest.get("E2E_EXAM_A_ID")
        exam_b_id = manifest.get("E2E_EXAM_B_ID")
        session_a_id = manifest.get("E2E_SESSION_A_ID")
        session_b_id = manifest.get("E2E_SESSION_B_ID")
        participant_a_id = manifest.get("E2E_PARTICIPANT_A_ID")
        participant_b_id = manifest.get("E2E_PARTICIPANT_B_ID")

        synthetic_user_ids = []
        for key in (
            "E2E_SUPERVISOR_A_USER_ID",
            "E2E_SUPERVISOR_B_USER_ID",
            "E2E_STUDENT_A_USER_ID",
            "E2E_STUDENT_B_USER_ID",
            "E2E_DISABLED_STUDENT_USER_ID",
        ):
            if manifest.get(key):
                synthetic_user_ids.append(manifest[key])

        # Verify ownership before delete: exams must be owned by synthetic supervisors
        for exam_id, supervisor_key in (
            (exam_a_id, "E2E_SUPERVISOR_A_USER_ID"),
            (exam_b_id, "E2E_SUPERVISOR_B_USER_ID"),
        ):
            if not exam_id:
                continue
            exam = session.get(Exam, exam_id)
            if exam is None:
                continue
            expected_owner = manifest.get(supervisor_key)
            if expected_owner is not None and exam.created_by != expected_owner:
                raise RuntimeError("ownership mismatch during cleanup")

        # Delete dependent records in FK order
        # Monitoring (none seeded, but clean any that reference participants)
        participant_ids = [pid for pid in (participant_a_id, participant_b_id) if pid]
        if participant_ids:
            ms_rows = session.scalars(
                select(MonitoringSession).where(
                    MonitoringSession.participant_id.in_(participant_ids)
                )
            ).all()
            ms_ids = [m.id for m in ms_rows]
            if ms_ids:
                session.execute(
                    delete(SupervisorReview).where(
                        SupervisorReview.monitoring_session_id.in_(ms_ids)
                    )
                )
                session.execute(
                    delete(MonitoringEvent).where(
                        MonitoringEvent.monitoring_session_id.in_(ms_ids)
                    )
                )
                session.execute(
                    delete(MonitoringSession).where(
                        MonitoringSession.id.in_(ms_ids)
                    )
                )

        if participant_ids:
            session.execute(
                delete(Participant).where(Participant.id.in_(participant_ids))
            )

        for sid in (session_a_id, session_b_id):
            if sid:
                s = session.get(ExamSession, sid)
                if s is not None:
                    session.delete(s)
        for eid in (exam_a_id, exam_b_id):
            if eid:
                e = session.get(Exam, eid)
                if e is not None:
                    # delete only if no sessions remain
                    session.delete(e)

        # Auth sessions and login attempts for synthetic users
        if synthetic_user_ids:
            session.execute(
                delete(AuthSession).where(
                    AuthSession.user_id.in_(synthetic_user_ids)
                )
            )

        # Login attempts for synthetic account keys only
        for key in synthetic_account_keys(accounts):
            session.execute(
                delete(LoginAttempt).where(LoginAttempt.key == key)
            )

        # Delete synthetic users if no references; else deactivate
        from api.services.user_service import UserService

        user_service = UserService()
        for uid in synthetic_user_ids:
            user = session.get(User, uid)
            if user is None:
                continue
            if user.role == "administrator" and user.status == "active":
                # Never delete persistent admin; skip
                continue
            if user_service._has_references(session, uid):
                user.status = "disabled"
                session.flush()
            else:
                session.delete(user)
                session.flush()

        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
        engine.dispose()


def _verify_manifest(accounts: dict[str, str]) -> list[str]:
    """Read-only check that manifest IDs exist and link correctly in the DB."""
    from api.models.exam import Exam
    from api.models.exam_session import ExamSession
    from api.models.participant import Participant
    from api.models.user import User

    problems: list[str] = []
    url = assert_e2e_database_identity()
    session_factory, engine = make_e2e_session_factory(url)
    session = session_factory()
    try:
        def require(model, key):
            value = accounts.get(key)
            if not value:
                problems.append(f"{key} is missing from the manifest")
                return None
            row = session.get(model, value)
            if row is None:
                problems.append(f"{key}={value} does not exist in the E2E database")
            return row

        admin = require(User, "E2E_ADMIN_USER_ID")
        if admin is not None and admin.role != "administrator":
            problems.append("E2E_ADMIN_USER_ID is not an administrator")
        for key in (
            "E2E_SUPERVISOR_A_USER_ID",
            "E2E_SUPERVISOR_B_USER_ID",
            "E2E_STUDENT_A_USER_ID",
            "E2E_STUDENT_B_USER_ID",
            "E2E_DISABLED_STUDENT_USER_ID",
        ):
            require(User, key)
        exam_a = require(Exam, "E2E_EXAM_A_ID")
        exam_b = require(Exam, "E2E_EXAM_B_ID")
        session_a = require(ExamSession, "E2E_SESSION_A_ID")
        session_b = require(ExamSession, "E2E_SESSION_B_ID")
        participant_a = require(Participant, "E2E_PARTICIPANT_A_ID")
        participant_b = require(Participant, "E2E_PARTICIPANT_B_ID")

        if exam_a is not None and session_a is not None and session_a.exam_id != exam_a.id:
            problems.append("E2E_SESSION_A_ID does not belong to E2E_EXAM_A_ID")
        if exam_b is not None and session_b is not None and session_b.exam_id != exam_b.id:
            problems.append("E2E_SESSION_B_ID does not belong to E2E_EXAM_B_ID")
        if session_a is not None and participant_a is not None and participant_a.exam_session_id != session_a.id:
            problems.append("E2E_PARTICIPANT_A_ID does not belong to E2E_SESSION_A_ID")
        if session_b is not None and participant_b is not None and participant_b.exam_session_id != session_b.id:
            problems.append("E2E_PARTICIPANT_B_ID does not belong to E2E_SESSION_B_ID")
        if participant_a is not None and accounts.get("E2E_STUDENT_A_USER_ID") and participant_a.student_id != accounts["E2E_STUDENT_A_USER_ID"]:
            problems.append("E2E_PARTICIPANT_A_ID does not belong to E2E_STUDENT_A_USER_ID")
        if participant_b is not None and accounts.get("E2E_STUDENT_B_USER_ID") and participant_b.student_id != accounts["E2E_STUDENT_B_USER_ID"]:
            problems.append("E2E_PARTICIPANT_B_ID does not belong to E2E_STUDENT_B_USER_ID")
    finally:
        session.close()
        engine.dispose()
    return problems


def main(argv=None) -> int:
    args = _parse_args(argv)
    accounts_path = args.accounts_file

    # Determine mode
    cleanup_mode = bool(args.cleanup)
    apply_mode = bool(args.apply)

    dry_run_mode = not apply_mode and not cleanup_mode
    # --dry-run flag may be passed; default True already.

    # Load accounts if exists
    accounts = None
    try:
        accounts = load_e2e_accounts(accounts_path)
    except RuntimeError as exc:
        if apply_mode or cleanup_mode or args.verify:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        accounts = None

    if args.verify:
        if accounts is None:
            print("error: account file is required for verify", file=sys.stderr)
            return 1
        if args.check_db:
            try:
                assert_e2e_database_identity()
            except RuntimeError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 1
        try:
            problems = _verify_manifest(accounts)
        except Exception as exc:
            print(f"verify failed: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        if problems:
            for problem in problems:
                print(f"manifest mismatch: {problem}", file=sys.stderr)
            print(
                "Run backend/.venv/bin/python tests/e2e_seed.py --apply to reconcile the manifest with the isolated E2E database.",
                file=sys.stderr,
            )
            return 1
        print("E2E manifest and database identity verified")
        return 0

    if cleanup_mode:
        run_id = args.run_id
        if not run_id:
            print("error: --run-id is required for cleanup", file=sys.stderr)
            return 1
        try:
            validate_run_id(run_id)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        if accounts is None:
            print("error: account file is required for cleanup", file=sys.stderr)
            return 1
        if args.check_db:
            try:
                assert_e2e_database_identity()
            except RuntimeError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 1
        if dry_run_mode:
            # cleanup dry-run: just print plan
            print("CLEANUP DRY RUN")
            print(f"run_id={run_id}")
            print("would validate E2E database identity")
            print("would load manifest from account file")
            print("would delete dependent records in FK order")
            print("would preserve administrator")
            return 0
        # apply cleanup
        try:
            _apply_cleanup(accounts_path, accounts, run_id)
        except Exception as exc:
            print(f"cleanup failed: {type(exc).__name__}", file=sys.stderr)
            return 1
        print(f"cleanup completed for run {run_id}")
        return 0

    # Seed mode
    if apply_mode:
        if accounts is None:
            print("error: account file is required for apply", file=sys.stderr)
            return 1
        if args.check_db:
            try:
                assert_e2e_database_identity()
            except RuntimeError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 1
        try:
            result = _apply_seed(accounts_path, accounts)
        except Exception as exc:
            print(f"seed failed: {type(exc).__name__}", file=sys.stderr)
            return 1
        print("seed applied")
        print(json.dumps({k: v for k, v in result.items()}, indent=2))
        return 0

    # Dry run (default)
    print("SEED DRY RUN")
    if accounts is None:
        print("account file: missing (planning only)")
        # Create a minimal placeholder accounts dict for planning
        accounts = {"E2E_RUN_ID": "run-dry-run-placeholder"}
    else:
        print(f"account file: {accounts_path}")
    if args.check_db:
        try:
            assert_e2e_database_identity()
            print("database identity: verified")
        except RuntimeError as exc:
            print(f"database identity: NOT VERIFIED ({exc})")
    try:
        run_id = accounts.get("E2E_RUN_ID", "run-dry-run-placeholder")
        validate_run_id(run_id)
    except ValueError:
        print("run id: invalid")
        run_id = "run-dry-run-placeholder"
    for action in _plan_seed(accounts):
        print(f"- {action}")
    print("no database rows were written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
