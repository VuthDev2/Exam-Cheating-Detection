# Monitoring Data Retention and Safe Deletion — Technical Specification

## 1. Verified foreign-key dependency graph

Roots: `users`, `exams`.

```
users
 ├── exams (created_by) [FK users.id, no ondelete]
 ├── participants (student_id) [FK users.id]
 ├── supervisor_reviews (reviewer_id) [FK users.id]
 ├── auth_sessions (user_id) [FK users.id]
 ├── monitoring_notice_acknowledgements (student_id) [FK users.id]
 └── monitoring_data_access_audits (actor_user_id) [FK users.id, ON DELETE SET NULL]

exams
 └── exam_sessions (exam_id) [FK exams.id]

exam_sessions
 ├── participants (exam_session_id) [FK exam_sessions.id]
 └── monitoring_notice_acknowledgements (exam_session_id) [FK exam_sessions.id]

participants
 └── monitoring_sessions (participant_id, UNIQUE) [FK participants.id]

monitoring_sessions
 ├── monitoring_events (monitoring_session_id) [FK monitoring_sessions.id]
 └── supervisor_reviews (monitoring_session_id) [FK monitoring_sessions.id]

monitoring_events
 └── supervisor_reviews (monitoring_event_id, monitoring_session_id) [COMPOSITE FK to (id, monitoring_session_id)]
```

No CASCADE or SET NULL except `monitoring_data_access_audits.actor_user_id` (SET NULL). All other FKs default to RESTRICT.

## 2. Corrected deletion order (FK-safe)

From leaves to roots:
1. `supervisor_reviews` (depends on monitoring_events, monitoring_sessions, users)
2. `monitoring_events` (depends on monitoring_sessions)
3. `monitoring_sessions` (depends on participants)
4. `monitoring_notice_acknowledgements` (depends on users, exam_sessions)
5. `monitoring_data_access_audits` (depends on users, SET NULL) — handle per audit preservation policy
6. `participants` (depends on exam_sessions, users)
7. `exam_sessions` (depends on exams)
8. `auth_sessions` (depends on users)
9. `login_attempts` (no FK)
10. `exams` (depends on users)
11. `users` (root)

Note: `monitoring_data_access_audits` should be preserved per its own policy and not deleted merely because a user or session is deleted.

## 3. Retention category matrix

| Category | Records | Linkage | Preservation |
|---|---|---|---|
| Operational monitoring data | monitoring_sessions, monitoring_events | linked to participant/exam | shortest candidate |
| Academic review records | supervisor_reviews | linked to monitoring session/event | longer (dispute/appeal) |
| Acknowledgement evidence | monitoring_notice_acknowledgements | linked to user/exam session | at least as long as exam data |
| Access audit records | monitoring_data_access_audits | actor SET NULL on user delete | longest; independent preservation |
| Authentication records | auth_sessions, login_attempts | linked to user | short |
| Exam and participant records | exams, exam_sessions, participants | linked chain | academic record policy |

All durations require institutional approval. No duration is approved in this specification.

## 4. Configurable policy schema proposal

A policy record (future table, not implemented):
- `id` (uuid)
- `record_category` (string, enum of categories above)
- `retention_duration_days` (integer, nullable = unset)
- `policy_version` (string)
- `approval_status` (draft | approved | revoked)
- `effective_date` (timestamp, nullable)
- `approving_authority` (string, nullable)
- `legal_hold_supported` (boolean)
- `active` (boolean)
- `created_at`, `updated_at`

Rules:
- A policy with unset duration cannot be activated.
- Only approved policies may be used by the deletion job.
- Policy version must be recorded in each deletion execution.

## 5. Approval requirements
- Retention durations by category: institutional approval required.
- Institutional ownership and responsibility: required.
- Academic review and dispute requirements: required.
- Exceptions and legal holds: required.
- Backup retention and restoration policy: required.
- Audit record separate preservation: required.
- User deletion policy and audit attribution trade-off: required.

## 6. Dry-run and execution workflow
1. Load approved, active retention policies.
2. Identify candidate records older than policy duration.
3. Exclude active exam sessions and active monitoring sessions.
4. Exclude records under legal hold or exception.
5. Generate dry-run report (counts, IDs, categories).
6. Require authorized execution (administrator role + explicit confirmation).
7. Delete in verified FK-safe batches (leaves to roots).
8. Record execution results (deleted counts, errors, policy version).
9. Handle partial failures: retry idempotently; do not skip failed records silently.
10. Produce completion report.

Idempotency: re-running must not fail on already-deleted records.
Concurrency: single-job lock (DB advisory lock or equivalent).
Batch sizing: configurable, default small.
Transaction boundaries: per batch.
Alerts: on failure, on unusually large deletion counts, on missing policy.

## 7. Audit preservation strategy
- Deletion activity itself must be audited (new action names, e.g. `retention.deletion.execute`).
- Access audit records (`monitoring_data_access_audits`) must not be deleted merely because the associated monitoring session or user is deleted.
- Actor attribution degrades to NULL on user deletion (SET NULL); role and action remain.
- Application-level append-only is not DB-level immutability; DB administrators retain full capability.

## 8. Backup and restoration requirements
- Define backup schedule and retention (infrastructure, outside application repo).
- Define restoration procedure.
- Reconciliation: after restore, records deleted before backup may reappear; a reconciliation process must re-apply approved deletions.
- Legal holds must survive backup/restore.
- These requirements cannot be implemented within the application repository alone.

## 9. Failure recovery design
- Per-batch transactions with rollback on failure.
- Retry with idempotency.
- Alert on partial failure.
- Preserve dry-run report for audit.
- No deletion of active or protected records.

## 10. Implementation roadmap
1. Policy storage and approval workflow (future phase).
2. Dry-run reporting tool (future phase).
3. Batch deletion job with FK-safe order (future phase).
4. Concurrency lock and alerts (future phase).
5. Backup/restore reconciliation (infrastructure + future phase).
6. Legal-hold mechanism (future phase).

## 11. Remaining institutional decisions
- Retention durations by category.
- Institutional ownership and responsibility.
- Academic review and dispute requirements.
- Legal holds and exceptions.
- Backup retention and restoration policy.
- Audit record separate preservation.
- User deletion policy and audit attribution trade-off.