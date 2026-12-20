"""Read-only retention dry-run evaluation engine.

This service identifies candidate records only. It never deletes,
updates, or archives any record.
"""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import func
from sqlalchemy.orm import Session

from api.errors import APIError
from api.models.auth_session import AuthSession
from api.models.exam import Exam
from api.models.exam_session import ExamSession
from api.models.login_attempt import LoginAttempt
from api.models.monitoring_data_access_audit import (
    MonitoringDataAccessAudit,
)
from api.models.monitoring_notice_acknowledgement import (
    MonitoringNoticeAcknowledgement,
)
from api.models.monitoring_session import MonitoringSession
from api.models.monitoring_event import MonitoringEvent
from api.models.participant import Participant
from api.models.retention_policy import RetentionPolicy
from api.models.supervisor_review import SupervisorReview


SUPPORTED_CATEGORIES = {
    "operational_monitoring",
    "academic_review",
    "acknowledgement_evidence",
    "access_audit",
    "authentication_sessions",
    "login_attempts",
    "exam_records",
}


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def is_policy_eligible(policy: RetentionPolicy, now: datetime) -> bool:
    if policy.approval_status != "approved":
        return False
    if policy.approval_status == "revoked":
        return False
    if not policy.active:
        return False
    if policy.retention_duration_days is None:
        return False
    if policy.retention_duration_days < 1:
        return False
    effective = _as_utc(policy.effective_date)
    if effective is not None and effective > now:
        return False
    return True


def _cutoff(now: datetime, days: int) -> datetime:
    return now - timedelta(days=days)


def evaluate_policy(
    db: Session, policy: RetentionPolicy, now: datetime | None = None
) -> dict:
    if now is None:
        now = datetime.now(timezone.utc)
    now = _as_utc(now) or now

    report = {
        "evaluation_id": str(uuid4()),
        "evaluated_at": now.isoformat(),
        "policy_id": str(policy.id),
        "policy_version": policy.policy_version,
        "record_category": policy.record_category,
        "retention_duration_days": policy.retention_duration_days,
        "effective_date": (
            _as_utc(policy.effective_date).isoformat()
            if policy.effective_date is not None
            else None
        ),
        "candidate_count": 0,
        "excluded_count": 0,
        "blocked_count": 0,
        "unsupported": False,
        "legal_hold_status": (
            "supported" if policy.legal_hold_supported else "not_supported"
        ),
        "eligibility_rules": "",
        "candidate_ids": [],
        "dependent_counts": {},
    }

    if not is_policy_eligible(policy, now):
        report["blocked_count"] = 1
        report["eligibility_rules"] = (
            "Policy is not eligible (must be approved, active, "
            "effective, and have a duration)."
        )
        return report

    if policy.record_category not in SUPPORTED_CATEGORIES:
        report["unsupported"] = True
        report["blocked_count"] = 1
        report["eligibility_rules"] = (
            "Record category is not supported for evaluation."
        )
        return report

    days = policy.retention_duration_days
    cutoff = _cutoff(now, days)
    category = policy.record_category

    if category == "operational_monitoring":
        # Active sessions are excluded.
        active_sessions = (
            db.query(MonitoringSession)
            .filter(MonitoringSession.status != "ended")
            .all()
        )
        excluded = len(active_sessions)
        candidates = (
            db.query(MonitoringSession)
            .filter(
                MonitoringSession.status == "ended",
                MonitoringSession.ended_at.isnot(None),
                MonitoringSession.ended_at < cutoff,
            )
            .all()
        )
        candidate_ids = [str(s.id) for s in candidates]
        # Dependent events for candidate sessions.
        candidate_session_ids = [s.id for s in candidates]
        dependent_events = 0
        if candidate_session_ids:
            dependent_events = (
                db.query(func.count(MonitoringEvent.id))
                .filter(
                    MonitoringEvent.monitoring_session_id.in_(
                        candidate_session_ids
                    )
                )
                .scalar()
                or 0
            )
        report["candidate_count"] = len(candidate_ids)
        report["excluded_count"] = excluded
        report["candidate_ids"] = candidate_ids
        report["dependent_counts"] = {
            "monitoring_events": dependent_events
        }
        report["eligibility_rules"] = (
            "MonitoringSession with status 'ended' and ended_at "
            "older than the retention cutoff. Active sessions "
            "excluded. Dependent events counted separately."
        )

    elif category == "academic_review":
        # Exclude reviews linked to active monitoring sessions.
        active_session_ids = [
            s.id
            for s in db.query(MonitoringSession.id).filter(
                MonitoringSession.status != "ended"
            )
        ]
        base = db.query(SupervisorReview)
        excluded = 0
        if active_session_ids:
            excluded = (
                base.filter(
                    SupervisorReview.monitoring_session_id.in_(
                        active_session_ids
                    )
                ).count()
            )
        candidates = (
            db.query(SupervisorReview)
            .filter(SupervisorReview.created_at < cutoff)
        )
        if active_session_ids:
            candidates = candidates.filter(
                ~SupervisorReview.monitoring_session_id.in_(
                    active_session_ids
                )
            )
        candidate_rows = candidates.all()
        report["candidate_count"] = len(candidate_rows)
        report["excluded_count"] = excluded
        report["candidate_ids"] = [str(r.id) for r in candidate_rows]
        report["eligibility_rules"] = (
            "SupervisorReview with created_at older than the "
            "retention cutoff. Reviews linked to active "
            "monitoring sessions excluded."
        )

    elif category == "acknowledgement_evidence":
        active_session_ids = [
            s.id
            for s in db.query(ExamSession.id).filter(
                ExamSession.status.in_(("scheduled", "running"))
            )
        ]
        excluded = 0
        if active_session_ids:
            excluded = (
                db.query(MonitoringNoticeAcknowledgement)
                .filter(
                    MonitoringNoticeAcknowledgement.exam_session_id.in_(
                        active_session_ids
                    )
                )
                .count()
            )
        candidates = db.query(MonitoringNoticeAcknowledgement).filter(
            MonitoringNoticeAcknowledgement.acknowledged_at < cutoff
        )
        if active_session_ids:
            candidates = candidates.filter(
                ~MonitoringNoticeAcknowledgement.exam_session_id.in_(
                    active_session_ids
                )
            )
        candidate_rows = candidates.all()
        report["candidate_count"] = len(candidate_rows)
        report["excluded_count"] = excluded
        report["candidate_ids"] = [str(r.id) for r in candidate_rows]
        report["eligibility_rules"] = (
            "MonitoringNoticeAcknowledgement with acknowledged_at "
            "older than the retention cutoff. Records linked to "
            "active exam sessions excluded."
        )

    elif category == "access_audit":
        candidates = (
            db.query(MonitoringDataAccessAudit)
            .filter(MonitoringDataAccessAudit.occurred_at < cutoff)
            .all()
        )
        report["candidate_count"] = len(candidates)
        report["candidate_ids"] = [str(r.id) for r in candidates]
        report["eligibility_rules"] = (
            "MonitoringDataAccessAudit with occurred_at older than "
            "the retention cutoff."
        )

    elif category == "authentication_sessions":
        # Candidate: expired or created before cutoff.
        candidates = (
            db.query(AuthSession)
            .filter(
                (AuthSession.expires_at < now)
                | (AuthSession.created_at < cutoff)
            )
            .all()
        )
        excluded = (
            db.query(AuthSession)
            .filter(
                AuthSession.expires_at >= now,
                AuthSession.created_at >= cutoff,
                AuthSession.revoked_at.is_(None),
            )
            .count()
        )
        report["candidate_count"] = len(candidates)
        report["excluded_count"] = excluded
        report["candidate_ids"] = [str(r.id) for r in candidates]
        report["eligibility_rules"] = (
            "AuthSession that is expired or created before the "
            "retention cutoff. Active sessions excluded."
        )

    elif category == "login_attempts":
        candidates = (
            db.query(LoginAttempt)
            .filter(LoginAttempt.created_at < cutoff)
            .all()
        )
        report["candidate_count"] = len(candidates)
        report["candidate_ids"] = [str(r.id) for r in candidates]
        report["eligibility_rules"] = (
            "LoginAttempt with created_at older than the retention "
            "cutoff."
        )

    elif category == "exam_records":
        active_exam_sessions = (
            db.query(ExamSession)
            .filter(
                ExamSession.status.in_(("scheduled", "running"))
            )
            .all()
        )
        excluded = len(active_exam_sessions)
        candidates = (
            db.query(ExamSession)
            .filter(
                ExamSession.status.in_(("finished", "cancelled")),
                ExamSession.scheduled_end < cutoff,
            )
            .all()
        )
        candidate_ids = [str(s.id) for s in candidates]
        dependent_participants = 0
        candidate_session_ids = [s.id for s in candidates]
        if candidate_session_ids:
            dependent_participants = (
                db.query(func.count(Participant.id))
                .filter(
                    Participant.exam_session_id.in_(
                        candidate_session_ids
                    )
                )
                .scalar()
                or 0
            )
        report["candidate_count"] = len(candidate_ids)
        report["excluded_count"] = excluded
        report["candidate_ids"] = candidate_ids
        report["dependent_counts"] = {
            "participants": dependent_participants
        }
        report["eligibility_rules"] = (
            "ExamSession with status finished/cancelled and "
            "scheduled_end older than the retention cutoff. "
            "Active sessions excluded. Dependent participants "
            "counted separately."
        )

    return report


def evaluate_all(
    db: Session, now: datetime | None = None
) -> list[dict]:
    if now is None:
        now = datetime.now(timezone.utc)
    policies = (
        db.query(RetentionPolicy)
        .filter(RetentionPolicy.active.is_(True))
        .all()
    )
    results = []
    for policy in policies:
        if not is_policy_eligible(policy, now):
            continue
        results.append(evaluate_policy(db, policy, now))
    return results
