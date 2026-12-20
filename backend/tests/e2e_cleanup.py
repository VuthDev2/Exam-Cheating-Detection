"""Test-only cleanup for E2E test-owned records (Phase 9.2-C7).

Reads a JSON payload from stdin:

    {"resources": [
        {"type": "monitoring_session_artifacts",
         "monitoring_session_id": "...", "participant_id": "..."},
        {"type": "monitoring_session",
         "id": "...", "participant_id": "..."},
        {"type": "participant",
         "id": "...", "exam_session_id": "...", "student_id": "..."},
        {"type": "exam_session", "id": "...", "exam_id": "..."},
        {"type": "exam", "id": "...", "created_by": "..."},
        {"type": "user", "id": "...", "email": "..."}
    ]}

Rules:
- Uses only the dedicated E2E database and verifies its identity first.
- Deletes only exact primary keys.
- Requires an ownership proof for each record before any delete.
- Never deletes protected seeded manifest records.
- Idempotent: missing records are skipped.
- If ownership cannot be verified, nothing is deleted and the script
  exits non-zero.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(TESTS_DIR))

from e2e_support import (  # noqa: E402
    MANIFEST_ID_KEYS,
    load_e2e_accounts,
    make_e2e_session_factory,
    verify_e2e_database_identity,
)

RESOURCE_TYPES = {
    "user",
    "exam",
    "exam_session",
    "participant",
    "monitoring_session",
    "monitoring_session_artifacts",
}


class OwnershipError(RuntimeError):
    pass


def _protected_ids():
    accounts = load_e2e_accounts()
    ids = set()
    for key in MANIFEST_ID_KEYS:
        value = accounts.get(key)
        if value:
            ids.add(str(value).strip())
    emails = set()
    for key in (
        "E2E_ADMIN_EMAIL",
        "E2E_SUPERVISOR_A_EMAIL_ACTUAL",
        "E2E_SUPERVISOR_A_EMAIL",
        "E2E_SUPERVISOR_B_EMAIL_ACTUAL",
        "E2E_SUPERVISOR_B_EMAIL",
        "E2E_STUDENT_A_EMAIL_ACTUAL",
        "E2E_STUDENT_A_EMAIL",
        "E2E_STUDENT_B_EMAIL_ACTUAL",
        "E2E_STUDENT_B_EMAIL",
        "E2E_DISABLED_STUDENT_EMAIL",
    ):
        value = accounts.get(key)
        if value:
            emails.add(value.strip().lower())
    return ids, emails


def _parse_resources(payload):
    resources = payload.get("resources")
    if not isinstance(resources, list):
        raise OwnershipError("payload must contain a resources list")
    for item in resources:
        if not isinstance(item, dict):
            raise OwnershipError("each resource must be an object")
        kind = item.get("type")
        if kind not in RESOURCE_TYPES:
            raise OwnershipError(f"unsupported resource type: {kind}")
    return resources


def _require_id(item, field):
    value = item.get(field)
    if not isinstance(value, str) or not value.strip():
        raise OwnershipError(f"missing {field} for {item.get('type')}")
    return value.strip()


def _validate_resources(session, resources, protected_ids, protected_emails):
    from api.models.exam import Exam
    from api.models.exam_session import ExamSession
    from api.models.monitoring_session import MonitoringSession
    from api.models.participant import Participant
    from api.models.user import User

    action = []

    for item in resources:
        kind = item["type"]

        if kind == "user":
            user_id = _require_id(item, "id")
            email = _require_id(item, "email").lower()
            if user_id in protected_ids or email in protected_emails:
                raise OwnershipError(f"refusing protected user {user_id}")
            user = session.get(User, user_id)
            if user is None:
                continue
            if user.email.lower() != email:
                raise OwnershipError(
                    f"user ownership mismatch for {user_id}"
                )
            if user.role == "administrator":
                raise OwnershipError(
                    f"refusing administrator cleanup for {user_id}"
                )
            action.append(("auth_sessions", user_id))
            action.append(("login_attempts", email))
            action.append(("user", user_id))

        elif kind == "exam":
            exam_id = _require_id(item, "id")
            created_by = _require_id(item, "created_by")
            if exam_id in protected_ids:
                raise OwnershipError(f"refusing protected exam {exam_id}")
            exam = session.get(Exam, exam_id)
            if exam is None:
                continue
            if str(exam.created_by) != created_by:
                raise OwnershipError(
                    f"exam ownership mismatch for {exam_id}"
                )
            action.append(("exam", exam_id))

        elif kind == "exam_session":
            session_id = _require_id(item, "id")
            exam_id = _require_id(item, "exam_id")
            if session_id in protected_ids:
                raise OwnershipError(
                    f"refusing protected exam session {session_id}"
                )
            row = session.get(ExamSession, session_id)
            if row is None:
                continue
            if str(row.exam_id) != exam_id:
                raise OwnershipError(
                    f"exam session ownership mismatch for {session_id}"
                )
            action.append(("exam_session", session_id))

        elif kind == "participant":
            participant_id = _require_id(item, "id")
            exam_session_id = _require_id(item, "exam_session_id")
            student_id = _require_id(item, "student_id")
            if (
                participant_id in protected_ids
                or exam_session_id in protected_ids
            ):
                raise OwnershipError(
                    f"refusing protected participant {participant_id}"
                )
            row = session.get(Participant, participant_id)
            if row is None:
                continue
            if (
                str(row.exam_session_id) != exam_session_id
                or str(row.student_id) != student_id
            ):
                raise OwnershipError(
                    f"participant ownership mismatch for {participant_id}"
                )
            action.append(("participant", participant_id))

        elif kind == "monitoring_session":
            ms_id = _require_id(item, "id")
            participant_id = _require_id(item, "participant_id")
            if ms_id in protected_ids or participant_id in protected_ids:
                raise OwnershipError(
                    f"refusing protected monitoring session {ms_id}"
                )
            row = session.get(MonitoringSession, ms_id)
            if row is None:
                continue
            if str(row.participant_id) != participant_id:
                raise OwnershipError(
                    f"monitoring session ownership mismatch for {ms_id}"
                )
            participant = session.get(Participant, participant_id)
            if (
                participant is None
                or str(participant.exam_session_id) in protected_ids
            ):
                raise OwnershipError(
                    f"monitoring session on protected exam context: {ms_id}"
                )
            action.append(("monitoring_session", ms_id))

        elif kind == "monitoring_session_artifacts":
            ms_id = _require_id(item, "monitoring_session_id")
            participant_id = _require_id(item, "participant_id")
            if ms_id in protected_ids or participant_id in protected_ids:
                raise OwnershipError(
                    f"refusing protected monitoring artifacts {ms_id}"
                )
            row = session.get(MonitoringSession, ms_id)
            if row is None:
                continue
            if str(row.participant_id) != participant_id:
                raise OwnershipError(
                    f"artifact ownership mismatch for {ms_id}"
                )
            participant = session.get(Participant, participant_id)
            if (
                participant is None
                or str(participant.exam_session_id) in protected_ids
            ):
                raise OwnershipError(
                    f"artifacts on protected exam context: {ms_id}"
                )
            action.append(("monitoring_artifacts", ms_id))

    return action


def _check_remaining_references(session, action):
    from sqlalchemy import func, select
    from api.models.exam import Exam
    from api.models.exam_session import ExamSession
    from api.models.participant import Participant
    from api.models.supervisor_review import SupervisorReview
    from api.models.user import User

    user_ids = [value for kind, value in action if kind == "user"]
    exam_ids = [value for kind, value in action if kind == "exam"]
    session_ids = [value for kind, value in action if kind == "exam_session"]
    participant_ids = [
        value for kind, value in action if kind == "participant"
    ]

    if user_ids:
        checks = [
            (Exam, Exam.created_by, Exam.id, exam_ids),
            (Participant, Participant.student_id, Participant.id, participant_ids),
            (SupervisorReview, SupervisorReview.reviewer_id, None, []),
        ]
        for model, column, id_column, excluded_ids in checks:
            condition = column.in_(user_ids)
            if excluded_ids:
                condition = condition & id_column.notin_(excluded_ids)
            count = session.scalar(
                select(func.count()).select_from(model).where(condition)
            )
            if int(count or 0) > 0:
                raise OwnershipError(
                    "owned user still has references; refusing cleanup"
                )
    if exam_ids:
        condition = ExamSession.exam_id.in_(exam_ids)
        if session_ids:
            condition = condition & ExamSession.id.notin_(session_ids)
        count = session.scalar(
            select(func.count()).select_from(ExamSession).where(condition)
        )
        if int(count or 0) > 0:
            raise OwnershipError(
                "owned exam still has sessions; refusing cleanup"
            )
    if session_ids:
        condition = Participant.exam_session_id.in_(session_ids)
        if participant_ids:
            condition = condition & Participant.id.notin_(participant_ids)
        count = session.scalar(
            select(func.count()).select_from(Participant).where(condition)
        )
        if int(count or 0) > 0:
            raise OwnershipError(
                "owned exam session still has participants; refusing cleanup"
            )
    if participant_ids:
        from api.models.monitoring_session import MonitoringSession

        ms_ids = [value for kind, value in action if kind == "monitoring_session"]
        condition = MonitoringSession.participant_id.in_(participant_ids)
        if ms_ids:
            condition = condition & MonitoringSession.id.notin_(ms_ids)
        count = session.scalar(
            select(func.count()).select_from(MonitoringSession).where(condition)
        )
        if int(count or 0) > 0:
            raise OwnershipError(
                "owned participant still has monitoring sessions; "
                "refusing cleanup"
            )


def cleanup_resources(payload):
    url = verify_e2e_database_identity()
    resources = _parse_resources(payload)
    protected_ids, protected_emails = _protected_ids()
    session_factory, engine = make_e2e_session_factory(url)
    session = session_factory()
    summary = {"checked": len(resources), "deleted": 0, "skipped": 0}
    try:
        action = _validate_resources(
            session, resources, protected_ids, protected_emails
        )
        _check_remaining_references(session, action)

        from sqlalchemy import delete
        from api.models.auth_session import AuthSession
        from api.models.exam import Exam
        from api.models.exam_session import ExamSession
        from api.models.login_attempt import LoginAttempt
        from api.models.monitoring_event import MonitoringEvent
        from api.models.monitoring_notice_acknowledgement import (
            MonitoringNoticeAcknowledgement,
        )
        from api.models.monitoring_session import MonitoringSession
        from api.models.participant import Participant
        from api.models.supervisor_review import SupervisorReview
        from api.models.user import User

        def delete_rows(model, condition):
            result = session.execute(delete(model).where(condition))
            return int(result.rowcount or 0)

        # Monitoring artifacts and sessions first.
        for kind, value in action:
            if kind == "monitoring_artifacts":
                summary["deleted"] += delete_rows(
                    SupervisorReview,
                    SupervisorReview.monitoring_session_id == value,
                )
                summary["deleted"] += delete_rows(
                    MonitoringEvent,
                    MonitoringEvent.monitoring_session_id == value,
                )
        for kind, value in action:
            if kind == "monitoring_session":
                summary["deleted"] += delete_rows(
                    MonitoringSession, MonitoringSession.id == value
                )
        for kind, value in action:
            if kind == "participant":
                summary["deleted"] += delete_rows(
                    Participant, Participant.id == value
                )
        for kind, value in action:
            if kind == "exam_session":
                summary["deleted"] += delete_rows(
                    MonitoringNoticeAcknowledgement,
                    MonitoringNoticeAcknowledgement.exam_session_id == value,
                )
                summary["deleted"] += delete_rows(
                    ExamSession, ExamSession.id == value
                )
        for kind, value in action:
            if kind == "exam":
                summary["deleted"] += delete_rows(
                    Exam, Exam.id == value
                )
        for kind, value in action:
            if kind == "auth_sessions":
                summary["deleted"] += delete_rows(
                    AuthSession, AuthSession.user_id == value
                )
            elif kind == "login_attempts":
                summary["deleted"] += delete_rows(
                    LoginAttempt, LoginAttempt.key == value
                )
            elif kind == "user":
                summary["deleted"] += delete_rows(
                    User, User.id == value
                )
        session.commit()
        return summary
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
        engine.dispose()


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {"resources": []}
        summary = cleanup_resources(payload)
        print(json.dumps({"ok": True, **summary}))
        return 0
    except Exception as error:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": f"{type(error).__name__}: {error}",
                }
            ),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
