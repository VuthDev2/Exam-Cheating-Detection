# Controlled Retention Deletion Architecture

## 1. Current architecture

The system currently has three layers:

1. Retention policy configuration.
   - Table: `retention_policies`.
   - Fields: `id`, `record_category`, `retention_duration_days`, `policy_version`, `approval_status`, `effective_date`, `approving_authority`, `legal_hold_supported`, `active`, `created_by`, `created_at`, `updated_at`.
   - Constraints: unique `(record_category, policy_version)`; one active policy per category through a partial unique index.
   - No default duration. A null duration blocks approval, activation, and evaluation.

2. Dry-run retention evaluation.
   - Service: `backend/api/services/retention_evaluation_service.py`.
   - Endpoint: `POST /api/v1/retention-policies/evaluate` and `POST /api/v1/retention-policies/{policy_id}/evaluate`.
   - The evaluation is read-only. It selects candidate records older than the cutoff.
   - Reports include evaluation ID, timestamp, policy ID/version, category, duration, counts, rules, and candidate IDs.

3. Source record models.
   - Monitoring: `monitoring_sessions`, `monitoring_events`, `supervisor_reviews`, `monitoring_notice_acknowledgements`, `monitoring_data_access_audits`.
   - Authentication: `auth_sessions`, `login_attempts`.
   - Exams: `exams`, `exam_sessions`, `participants`.
   - Identity: `users`.

No deletion endpoint, deletion job, or execution workflow exists.

## 2. Category-specific retention rules

### Operational monitoring
- Records included: `monitoring_sessions` with status `ended` and non-null `ended_at`.
- Eligibility timestamp: `monitoring_sessions.ended_at`.
- Related records: `monitoring_events` (required FK to session), `supervisor_reviews` (required FK to session and optional composite FK to event), `participants` (one-to-one session).
- Active-record exclusions: status != `ended`.
- Legal-hold requirements: none implemented; category cannot guarantee hold protection.
- Required institutional approval: yes, before any deletion design can become execution.
- Deletion currently permitted: no.

### Academic supervisor reviews
- Records included: `supervisor_reviews` with `created_at` older than cutoff.
- Eligibility timestamp: `supervisor_reviews.created_at`.
- Related records: `monitoring_sessions` (required FK), optional `monitoring_events` (composite FK), `users` reviewer (required FK).
- Active-record exclusions: reviews linked to non-ended monitoring sessions.
- Legal-hold requirements: none implemented.
- Required institutional approval: yes.
- Deletion currently permitted: no.

### Acknowledgement evidence
- Records included: `monitoring_notice_acknowledgements` with `acknowledged_at` older than cutoff.
- Eligibility timestamp: `acknowledged_at`.
- Related records: `users` student (required FK), `exam_sessions` (required FK).
- Active-record exclusions: acknowledgements linked to `scheduled` or `running` exam sessions.
- Legal-hold requirements: none implemented.
- Required institutional approval: yes.
- Deletion currently permitted: no.

### Access audit records
- Records included: `monitoring_data_access_audits` with `occurred_at` older than cutoff.
- Eligibility timestamp: `occurred_at`.
- Related records: `users.actor_user_id` (SET NULL on user deletion).
- Active-record exclusions: none beyond policy eligibility.
- Legal-hold requirements: none implemented.
- Required institutional approval: yes, including preservation period and deletion authority.
- Deletion currently permitted: no. This category remains blocked in execution.

### Authentication sessions
- Records included: `auth_sessions` where `expires_at < now` or `created_at < cutoff`.
- Eligibility timestamp: `expires_at` for expiry, `created_at` for age.
- Related records: `users` (required FK).
- Active-record exclusions: sessions with `expires_at >= now`, `created_at >= cutoff`, and `revoked_at IS NULL`.
- Legal-hold requirements: none implemented.
- Required institutional approval: yes.
- Deletion currently permitted: no.

### Login attempts
- Records included: `login_attempts` with `created_at` older than cutoff.
- Eligibility timestamp: `created_at`.
- Related records: none (no FK).
- Active-record exclusions: none beyond age.
- Legal-hold requirements: none implemented.
- Required institutional approval: yes.
- Deletion currently permitted: no.

### Exam records
- Records included: `exam_sessions` with status `finished` or `cancelled` and `scheduled_end` older than cutoff.
- Eligibility timestamp: `scheduled_end`.
- Related records: `exams` (required FK), `participants` (required FK to session), `monitoring_sessions` (one per participant).
- Active-record exclusions: status in (`scheduled`, `running`).
- Legal-hold requirements: none implemented.
- Required institutional approval: yes.
- Deletion currently permitted: no.

The `exam_records` category currently covers exam sessions and dependent participants/monitoring data. It does not directly evaluate `exams` definitions.

## 3. Approval requirements

Administrator access alone is not sufficient. Future deletion requires all of the following:

1. An approved, active, and effective retention policy for the category.
2. A non-null retention duration.
3. An eligible dry-run evaluation produced after the latest policy change.
4. Explicit institutional authorization for the category.
5. No active exam or monitoring workflow in the affected scope.
6. No applicable legal hold.
7. No unresolved academic review or dispute in the affected scope.
8. A valid backup and recovery policy.
9. Revalidation immediately before execution.

If any condition is missing or unsupported, deletion is blocked.

## 4. Foreign-key dependency diagram

```
users
  <- exams.created_by
  <- participants.student_id
  <- supervisor_reviews.reviewer_id
  <- auth_sessions.user_id
  <- monitoring_data_access_audits.actor_user_id (SET NULL)
  <- retention_policies.created_by (SET NULL)

exams
  <- exam_sessions.exam_id

exam_sessions
  <- participants.exam_session_id
  <- monitoring_notice_acknowledgements.exam_session_id

participants
  <- monitoring_sessions.participant_id (unique)

monitoring_sessions
  <- monitoring_events.monitoring_session_id
  <- supervisor_reviews.monitoring_session_id

monitoring_events
  <- supervisor_reviews (monitoring_event_id, monitoring_session_id) composite FK

retention_policies
  (no FK to source records)
```

Required deletion order for operational monitoring:

1. `supervisor_reviews` that reference affected events/sessions.
2. `monitoring_events` for affected sessions.
3. `monitoring_sessions` for affected participants.
4. `participants` only if their exam session is also being removed.
5. `monitoring_notice_acknowledgements` only under acknowledgement policy.
6. `exam_sessions` only under exam policy.

Records subject to a longer retention requirement must be preserved. Deletion must not cascade broadly without justification.

## 5. Legal-hold design

No legal hold currently exists. Future design:

- Hold table: `retention_legal_holds`.
- Fields: `id`, `target_type`, `target_id`, `scope`, `reason`, `created_by`, `created_at`, `released_by`, `released_at`, `status`.
- Authorized creation and release: administrator plus a designated compliance role.
- Attribution: actor user ID, role, timestamp, and reason.
- Enforcement during dry-run: exclude held records and report `legal_hold_excluded_count`.
- Enforcement immediately before deletion: re-check holds for every candidate.
- Auditability: append-only history of hold creation and release.

Until this exists, legal-hold protection is reported as not implemented.

## 6. Audit preservation strategy

Access-audit records remain deletion-blocked until institutional approval establishes:

1. Required preservation period.
2. Authorized deletion authority.
3. Audit preservation during deletion operations.
4. Backup retention and restoration behavior.

During any future deletion, the system must write deletion audit records before and after execution. Those audit records must not be deletable by the same operation.

## 7. Proposed execution workflow

Future workflow:

1. Dry-run preview.
   - Run the existing dry-run evaluation.
   - Store an evaluation snapshot ID and timestamp.

2. Explicit approval.
   - A designated authority approves the deletion batch.
   - Approval references the evaluation snapshot.

3. Revalidation.
   - Re-run eligibility checks immediately before execution.
   - Reject if any candidate changed status, gained a hold, or no longer matches the policy.

4. Transaction boundaries.
   - Use one transaction per bounded batch.
   - Commit only after all deletes in the batch succeed.

5. Bounded batches.
   - Delete in fixed-size batches.
   - Pause between batches for operational monitoring.

6. Idempotent behavior.
   - Re-running a batch must not fail if records are already gone.
   - Track processed IDs.

7. Failure recovery.
   - On failure, roll back the current batch.
   - Record the failure and resume from the last committed batch.

8. Concurrency protection.
   - Use a category-level execution lock.
   - Prevent two deletion runs for the same category at the same time.

9. Deletion audit records.
   - Record actor, authority, policy ID/version, batch ID, counts, and timestamps.
   - Mark outcome as success or failed.

10. Operational alerts.
    - Alert on failures, unexpected counts, and policy mismatches.

11. Backup and restore reconciliation.
    - Verify backup availability before execution.
    - Reconcile counts after restore tests.

## 8. Failure and recovery scenarios

- Policy changed after evaluation: block execution.
- New legal hold applied: exclude the record and continue with the remainder.
- Active session appears: exclude the record.
- Foreign-key violation: roll back the batch and report the dependency.
- Partial batch failure: roll back the batch and retry from the last committed point.
- Stale evaluation: reject execution.
- Concurrent execution attempt: reject the second run.

## 9. Outstanding institutional decisions

1. Whether access-audit records may ever be deleted.
2. Required preservation period for each category.
3. Authorized deletion authority beyond administrator.
4. Legal-hold scope and release authority.
5. Whether exams definitions may be deleted or only sessions.
6. Backup retention and restore testing requirements.
7. Whether authentication sessions may be deleted before expiry in bulk.

## 10. Explicit implementation readiness assessment

Implementation is not ready. The design is complete with blockers. Legal holds, audit preservation authority, and category approvals are not yet implemented or approved.

Final verdict: DESIGN COMPLETE WITH BLOCKERS.