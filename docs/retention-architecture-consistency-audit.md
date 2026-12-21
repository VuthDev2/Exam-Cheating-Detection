# Retention Architecture Consistency Audit

## Documents and implementation inspected

- `docs/monitoring-retention-specification.md`
- `docs/controlled-retention-deletion-architecture.md`
- `backend/api/models/retention_policy.py`
- `backend/api/schemas/retention_policy.py`
- `backend/api/services/retention_policy_service.py`
- `backend/api/services/retention_evaluation_service.py`
- `backend/api/routers/retention_policies.py`
- `backend/alembic/versions/b2c3d4e5f6a7_retention_policies.py`
- Monitoring, review, acknowledgement, auth, exam, participant, user, and audit models.
- `backend/tests/test_retention_policy_api.py`
- `backend/tests/test_retention_evaluation_api.py`

## Category-to-model mapping

| Policy category | Table | Timestamp used | Status exclusions |
|---|---|---|---|
| operational_monitoring | monitoring_sessions | ended_at | status != ended |
| academic_review | supervisor_reviews | created_at | linked active monitoring sessions |
| acknowledgement_evidence | monitoring_notice_acknowledgements | acknowledged_at | linked scheduled/running exam sessions |
| access_audit | monitoring_data_access_audits | occurred_at | none beyond policy |
| authentication_sessions | auth_sessions | expires_at or created_at | active sessions |
| login_attempts | login_attempts | created_at | none beyond age |
| exam_records | exam_sessions | scheduled_end | scheduled/running sessions |

## Inconsistencies found

1. The specification says the policy table is a future proposal, but it is implemented.
2. The specification describes legal-hold exclusion as a workflow step, but no legal-hold mechanism exists.
3. The evaluation report marks `legal_hold_status` as `supported` when a policy flag is true, even though no enforcement exists.
4. The specification and architecture document use different category display names, but the underlying categories match.
5. The evaluation report counts dependent monitoring events, but not dependent supervisor reviews.
6. The specification deletion order and architecture document differ in the placement of participants and acknowledgements.
7. The specification presents a deletion workflow that could imply execution exists, although both documents state it is future work.

## Required documentation corrections

- Update the specification to state that the policy table is implemented.
- State clearly that legal holds are not implemented in both documents.
- Clarify that the evaluation report legal-hold status is metadata only.
- Align category names between documents.
- Clarify that the deletion workflow is design-only.

## Required code changes, if any

- Optional: rename report `legal_hold_status` values to reflect metadata-only status.
- Optional: add dependent supervisor review counts to operational monitoring reports.
- No required code change for this audit.

## Institutional decisions still outstanding

- Retention durations by category.
- Authorized deletion authority.
- Legal-hold scope and release authority.
- Access-audit preservation period.
- Backup and restore reconciliation.
- Whether exam definitions may be deleted.

## Whether destructive retention implementation is authorized

No. Destructive retention implementation is not authorized.

## Test tracking

- `test_concurrent_activation_leaves_one_active`: fails under SQLite shared-connection threading. Single-run passes.
- `test_process_kill_restart_reconciles_active_monitoring_session`: pre-existing infrastructure/camera baseline failure.

Final verdict: CONSISTENT WITH LIMITATIONS.