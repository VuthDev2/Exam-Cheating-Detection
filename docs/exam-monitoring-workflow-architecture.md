# Phase UX-1 — Exam Monitoring Platform Workflow Architecture Audit

Status: **READ-ONLY AUDIT**. No application source code, database migration,
API contract, detector setting, or UI implementation was changed.

Date: 2026-12-23

## 1. Executive summary

The platform currently supports a working **exam-session monitoring and human
review loop**. It does not yet support a complete examination lifecycle.

What exists now:

- Administrator and supervisor accounts, student accounts, role-based API
  permissions, JWT sessions, and role-guarded workspaces.
- Exam metadata (title, description, schedule, duration, status).
- Exam sessions (one scheduled occurrence of an exam).
- Per-session participant assignment and student join/submit states.
- A monitoring notice acknowledgement record.
- Browser camera capture, JPEG frame upload, voice level upload, optional screen
  recording upload, and a server-side monitoring worker per participant.
- Persisted monitoring observations (insert-only events) and reports.
- Supervisor-only append-only human review decisions with notes.
- Read-only monitoring/event views for administrators, monitoring reports,
  screen recording download, and limited student history.
- In-process real-time WebSocket invalidation for monitoring views.

What is missing or only partial:

1. **No exam content or exam delivery.** An exam has no questions,
   instructions body separate from description, answers, files, attempts, or
   submitted work artifact. "Join" and "Submit" only update a participant row.
2. **No supervisor assignment model.** There is no assignment of a supervisor
   to an exam session or participant. A supervisor can only access exams they
   created (`exam.created_by == supervisor.id`). An administrator-created exam
   and its sessions are invisible to supervisors.
3. **Publishing is not enforced by workflow gates.** Sessions can be created
   for draft exams. Students see assigned sessions without an exam-published
   check. Archived exams still allow metadata edits even though UI copy calls
   them read-only.
4. **Lifecycle status and time rules are not aligned.** Exam-session status is
   changed manually. Joining is allowed by time window while a session is still
   `scheduled`; monitoring can start for a joined participant without requiring
   the session to be `running`. Submitting does not finish the session.
   `started_at` / `ended_at` are not set automatically by status changes.
5. **Monitoring recovery is limited.** There is one monitoring session per
   participant for its lifetime. An `ended` or `failed` monitoring session
   cannot be restarted; only `pending` and `disconnected` sessions can bind a
   new worker.
6. **Review scope and history are fragmented.** Administrators have read-only
   event review but no dedicated review-history page. Supervisor review history
   loads at most 100 exam sessions, 100 monitoring sessions per exam session,
   and 100 reviews per monitoring session, then filters in the browser.
7. **Student visibility is limited and partly technical.** Students cannot read
   exam title or description because `GET /exams/{id}` is restricted to
   administrators and supervisors. Student detail shows internal concepts such
   as worker state and calibration. The step bar omits the required join step.
8. **Retention/support/dispute workflow is not exposed.** A retention policy API
   exists for administrators, but there is no frontend route. The monitoring
   notice states that retention policy and support/dispute procedures are not
   yet provided.

Existing automated tests cover much of the backend workflow: exam and session
status transitions, lifecycle cleanup on submit/finish/cancel, participant join
and submit windows, monitoring start/stop/access rules, duplicate review rows,
event persistence, and cross-session review integrity. Frontend tests cover
navigation, role guards, status presentation, exam/session actions, student
notice gating, and event review screens. They do not cover a complete exam
delivery flow because that flow does not exist.

**Final verdict: READY WITH GAPS.** The workflow architecture and existing core
are clear enough to plan the next phase, but a full examination lifecycle
cannot be presented to users as complete until the gaps in section 9 are
resolved or explicitly descoped.

## 2. Existing architecture

### 2.1 Technology and structure

| Layer | Actual implementation |
|---|---|
| Frontend | Next.js App Router, TypeScript, React Query, React Hook Form + Zod, Tailwind-based component library. Route layouts guard roles on the client with `RoleGuard`; `AppShell` renders role navigation and breadcrumbs. |
| API client | `frontend/src/lib/api/client.ts` uses `NEXT_PUBLIC_API_BASE_URL` or `/api/v1`. Fetch bearer token is held in memory and restored from `sessionStorage`. A 401 clears the session. |
| Backend | FastAPI, SQLAlchemy ORM, Alembic migrations, JWT bearer authentication backed by an auth-session table, Pydantic schemas. |
| Real-time | WebSocket route `GET /api/v1/ws` with topics `exam-session:{id}` and `monitoring:{id}`. The frontend hook `use-monitoring-socket.ts` invalidates React Query caches. |
| Monitoring runtime | FastAPI lifespan creates a `WorkerRegistry` and watchdog. Each monitoring session has an in-process worker thread. Startup reconciliation marks stale active sessions `disconnected`. Worker failure callback marks them `failed`. |
| Observation persistence | The worker processes frames and persists event batches through `MonitoringEventService` on an independent session. Events are insert-only. |
| Auditing | `MonitoringDataAccessAudit` records access and actions for monitoring reads, starts, stops, frame/audio attempts, reports, recordings, events list, and reviews. |
| Retention | Retention policy models, service, and administrator-only API exist. No UI route and no automatic deletion in this workflow. |

### 2.2 Role and permission model

`require_role(...)` checks the active authenticated user's role from the
database. Disabled users and revoked/expired sessions fail authentication.
Frontend role guards hide routes but are not a security boundary; backend
dependencies enforce permissions.

| Capability | Administrator | Supervisor | Student |
|---|---|---|---|
| Manage users (list/create/update/disable/delete) | Yes | No | No |
| Create/list/read/update/delete exams | All exams | Only exams with `created_by = self` | No |
| Create/list/read/update/delete exam sessions | All sessions | Only sessions for own-created exams | Read own assigned session only via participant assignment |
| Assign participants / mark participant absent | All managed sessions | Own-created exam sessions | No |
| Join and submit an exam session | No | No | Own assignment only |
| Acknowledge monitoring notice | No | No | Own assignment only |
| Start monitoring session | No | No | Own assignment only (plus notice and joined checks) |
| Read monitoring session | Yes | Own-created exam's sessions | Own monitoring session only |
| Stop monitoring session | Yes | Own-created exam's sessions | Own monitoring session only |
| Upload frames/audio/screen recording | Any authorized session | Own-created exam's session | Own monitoring session only |
| List monitoring events/reviews | Yes | Own-created exam's sessions | No |
| Create supervisor review | **No** (endpoint requires supervisor) | Yes, own-created exam's session | No |
| Download monitoring report / screen recording | Yes | Own-created exam's sessions | No |
| Retention policy API | Yes | No | No |

Important consequence: the supervisor workspace labels sessions as "Assigned
exam sessions", but the backend does not have a supervisor assignment entity.
It filters by exam creator. There is no endpoint or UI to assign a supervisor
to an administrator-created session.

### 2.3 Database entities and relationships (actual)

| Entity | Key fields | Relationships / notes |
|---|---|---|
| `User` | `id`, `email`, `full_name`, `password_hash`, `role`, `status`, timestamps | Role is `student`, `supervisor`, or `administrator`. Status is `active` or `disabled`. |
| `AuthSession` | session record backing JWT `jti`; revocation fields | Not part of the exam lifecycle but controls sign-in validity. |
| `LoginAttempt` | rate-limit key and timestamp | Login abuse protection. |
| `Exam` | `title`, `description`, `scheduled_start`, `scheduled_end`, `duration_minutes`, `status`, `created_by`, timestamps | Creator is a FK to `User`. No questions/content, no assigned supervisor field. |
| `ExamSession` | `exam_id`, `scheduled_start`, `scheduled_end`, `status`, `started_at`, `ended_at`, timestamps | FK to `Exam`. No supervisor field, no room/location, no automatic status scheduler. |
| `Participant` | `exam_session_id`, `student_id`, `join_status`, `joined_at`, `submitted_at`, timestamps | Unique `(exam_session_id, student_id)`. One row per student per session. One `MonitoringSession` at most per participant. |
| `MonitoringNoticeAcknowledgement` | `student_id`, `exam_session_id`, `notice_version`, `acknowledged_at` | Unique `(student_id, exam_session_id, notice_version)`. Current version is `"1"`. |
| `MonitoringSession` | `participant_id` (unique), `status`, `calibration_status`, `worker_instance_id`, `worker_generation`, `started_at`, `ended_at`, timestamps | One row per participant for its lifetime. Status values mirror runtime states. |
| `MonitoringEvent` | `monitoring_session_id`, `event_type`, `description`, `confidence`, `face_count`, `occurred_at`, `created_at` | Insert-only. No review-status column. Review absence means "not reviewed". |
| `SupervisorReview` | `monitoring_session_id`, `monitoring_event_id` (nullable), `reviewer_id`, `decision`, `notes`, `created_at` | Append-only. Composite FK ensures an event review belongs to the same monitoring session. No update/delete service methods. |
| `MonitoringDataAccessAudit` | `actor_user_id`, `actor_role`, `action`, `target_resource_type`, `target_resource_id`, `outcome`, `reason`, `occurred_at` | Append-only audit. |
| `RetentionPolicy` | `record_category`, `retention_duration_days`, `policy_version`, `approval_status`, `effective_date`, `approving_authority`, `legal_hold_supported`, `active`, `created_by` | Policy metadata only; not linked to lifecycle screens. |

Relationships:

```text
User(administrator/supervisor) 1 ── * Exam (created_by)
Exam 1 ── * ExamSession
ExamSession 1 ── * Participant * ── 1 User(student)
Participant 1 ── 0..1 MonitoringSession
MonitoringSession 1 ── * MonitoringEvent
MonitoringSession 1 ── * SupervisorReview * ── 1 User(reviewer)
MonitoringEvent 1 ── * SupervisorReview (nullable link)
User(student) + ExamSession 1 ── 0..1 MonitoringNoticeAcknowledgement
```

There is no table linking a supervisor to an exam session or participant.
There is no table for exam content, attempts, answers, or submitted work.

### 2.4 Backend route groups (all under `/api/v1`)

| Router | Routes | Roles |
|---|---|---|
| `health.py` | `GET /health` | Public |
| `auth.py` | `POST /auth/login`, `GET /auth/me`, logout/revoke/session endpoints | Public/authenticated user |
| `users.py` | `GET/POST /users`, `GET/PATCH/DELETE /users/{user_id}` | Administrator |
| `exams.py` | `GET/POST /exams`, `GET/PATCH/DELETE /exams/{exam_id}` | Administrator/supervisor (supervisor own exams) |
| `exam_sessions.py` | `GET/POST /exam-sessions`, `GET/PATCH/DELETE /exam-sessions/{session_id}`, participant assign/list/patch, `GET /me/exam-sessions`, `GET /exam-sessions/{id}/participation`, `POST /exam-sessions/{id}/join`, `POST /exam-sessions/{id}/submit` | Administrator/supervisor for management; student for own participation actions |
| `monitoring_sessions.py` | start monitoring, notice acknowledgement get/post, list sessions by exam session, `GET /me/monitoring-sessions`, get monitoring session, frame/audio/screen-recording upload, screen-recording download, report, events list, review create/list, stop | Role varies by route; details in section 8 |
| `retention_policies.py` | list/create/get/patch/approve/activate/deactivate/revoke/evaluate | Administrator |
| `websocket.py` | `WS /ws` | Authenticated user; topic access checked |

## 3. Examination lifecycle diagram (actual state)

Legend: `[OK]` implemented; `[PARTIAL]` only part is implemented; `[MISSING]`
no backend capability or no frontend path.

```text
[OK] 1. Admin creates exam metadata
        Route: /admin/exams (admin UI; supervisor API also allowed)
        POST /exams
             |
             v
[PARTIAL] 2. Prepare + publish exam
        Prepare = edit metadata only (no content/questions)
        Publish = PATCH /exams/{id} status -> published
        No gate prevents scheduling draft exams or student access
             |
             v
[OK] 3. Schedule exam session
        Route: /admin/exam-sessions (admin UI; supervisor can manage
        own-exam sessions from /supervisor/exams/[id], no create button)
        POST /exam-sessions
             |
             v
[PARTIAL] 4. Assign participants and supervisors
        Participants: session detail -> POST .../participants [OK]
        Supervisors: no assignment entity/endpoint/UI [MISSING]
             |
             v
[OK] 5. Student accesses scheduled session
        /student/exams -> GET /me/exam-sessions
        /student/exams/[id] -> GET /exam-sessions/{id} + participation
        Student sees schedule/IDs only, not exam title/description [PARTIAL]
             |
             v
[OK] 6. Student acknowledges monitoring notice
        POST /exam-sessions/{id}/monitoring-notice-acknowledgement
        Version "1"; requires participant assignment only
             |
             v
[PARTIAL] 7. Student prepares and starts examination
        Join: POST /exam-sessions/{id}/join (time window required)
        Start monitoring: POST /exam-sessions/{id}/monitoring-session
        No exam content or preflight step; no session == running gate
             |
             v
[OK] 8. Monitoring begins and processes camera frames
        Browser getUserMedia -> POST /monitoring-sessions/{id}/frame
        Audio POST .../audio; optional screen recording POST .../screen-recording
        Worker processes frame and persists events
             |
             v
[OK] 9. Monitoring observations are generated
        MonitoringEvent rows: NO_FACE_DETECTED, MULTIPLE_FACES,
        HEAD_ORIENTATION_CHANGE, EYE_MOVEMENT, MOUTH_MOVEMENT,
        PROHIBITED_OBJECT, VOICE_DETECTED
        Observations are signals, not proof of misconduct
             |
             v
[OK] 10. Supervisor reviews observations and records decisions
        /supervisor/reviews -> POST /monitoring-sessions/{id}/reviews
        Supervisor-only; append-only; no_issue / needs_attention / inconclusive
        Admin /admin/events is read-only
             |
             v
[PARTIAL] 11. Examination session is completed
        Staff: PATCH /exam-sessions/{id} status -> finished/cancelled
        Student: POST /exam-sessions/{id}/submit
        Submit does not finish the session; no automatic status/time update
             |
             v
[PARTIAL] 12. Authorized users access history
        Admin: read-only event review, reports, recordings; no review history page
        Supervisor: /supervisor/history (capped loading) + review event views
        Student: /student/history -> own sessions + monitoring session states only
        Student cannot see observations, reviews, reports, or recordings
```

### 3.1 Step-by-step lifecycle evidence

Each step below lists only behavior supported by the current backend and
frontend. Unsupported parts are marked explicitly.

#### Step 1 — Administrator creates an exam

| Attribute | Actual behavior |
|---|---|
| Responsible role | Administrator in the UI. Backend also permits a supervisor, with `created_by = supervisor.id`. |
| Frontend route | `/admin/exams` (`Create exam` dialog); `/admin/exams/[examId]` for edit. No supervisor exam creation UI. |
| User action | Open the create dialog, enter title, description, duration, optional schedule, choose status; submit. |
| Backend endpoint | `POST /api/v1/exams` |
| Database entities | `Exam`, `User` (creator), `MonitoringDataAccessAudit` where applicable. |
| Preconditions | Active administrator (or supervisor) session; valid title, duration > 0, and optional schedule end after start; status is one of `draft`, `published`, `archived`. |
| Success state | HTTP 201; exam exists with creator and selected status; it appears in the admin exam list (supervisor list shows only own-created exams). Frontend defaults the form to `draft`. |
| Failure and recovery | 400/422 validation error shown in the form; 401 expired session; 403 wrong role. User corrects fields and retries. No partial record is expected. |

Note: the frontend admin form allows all three statuses on create, matching the
backend model. Selecting `published` at creation bypasses a separate prepare
and publish step.

#### Step 2 — Administrator prepares and publishes an exam

| Attribute | Actual behavior |
|---|---|
| Responsible role | Administrator UI. Supervisor API can update own-created exams, but there is no supervisor edit screen. |
| Frontend route | `/admin/exams/[examId]` (edit dialog); `/admin/exams` also shows a Publish action for draft exams. |
| User action | Edit metadata; publish using either the edit dialog status field or the separate Publish button; archive from edit dialog. |
| Backend endpoint | `PATCH /api/v1/exams/{exam_id}` |
| Database entities | `Exam`. |
| Preconditions | Active administrator or owning supervisor; valid status transition: `draft -> published/archived`, `published -> archived`, `archived -> archived`. |
| Success state | Exam status changes and is reflected in lists. **Preparation is metadata-only**: there is no exam content, question bank, instructions document, or publish checklist. |
| Failure and recovery | 409/400 for an illegal transition, 403/404 for inaccessible exam; UI shows the API error. There is no unpublish transition. Editing metadata on an archived exam is still accepted by the backend, although UI copy describes archived as read-only. |

Publishing is **not** a real gate: session creation blocks only `archived`
exams, the scheduling exam dropdown lists all exams, and student assignment
checks do not require `published`. Duplicate publish controls exist in the
list action and the edit dialog.

#### Step 3 — Administrator schedules an exam session

| Attribute | Actual behavior |
|---|---|
| Responsible role | Administrator UI. Backend permits an owning supervisor to create a session; supervisor UI has no create-session action. |
| Frontend route | `/admin/exam-sessions` (`Schedule session` dialog). Supervisor can read and manage an existing own-exam session at `/supervisor/exams/[sessionId]`. |
| User action | Choose an exam, enter scheduled start and end; submit. |
| Backend endpoint | `POST /api/v1/exam-sessions` |
| Database entities | `ExamSession`, `Exam`, `User` (implicit auth actor). |
| Preconditions | Active administrator or owning supervisor; exam exists and is not archived; valid schedule end after start. The UI creates `scheduled`; backend creation accepts any of `scheduled`, `running`, `finished`, `cancelled`. |
| Success state | HTTP 201; session appears in `/admin/exam-sessions`; admin can open session detail. |
| Failure and recovery | 404 exam not found, 403 not owning supervisor, 409 archived exam, 400 validation. User corrects exam/time and retries. Draft exams are accepted. |

#### Step 4 — Participants and supervisors are assigned

| Attribute | Actual behavior |
|---|---|
| Responsible role | Administrator or owning supervisor for participants. Supervisor assignment is not supported. |
| Frontend route | Session detail `/admin/exam-sessions/[sessionId]` or `/supervisor/exams/[sessionId]` → Participants section → Add participant / Mark absent. |
| User action | Select an active student and add them to the session; optionally mark an invited/joined participant absent. |
| Backend endpoint | `POST /api/v1/exam-sessions/{session_id}/participants`; `GET /api/v1/exam-sessions/{session_id}/participants`; `PATCH /api/v1/participants/{participant_id}` |
| Database entities | `Participant`, `ExamSession`, `User` (student), `Exam` via ownership check. |
| Preconditions | Managed session (administrator any; supervisor owns the exam); student exists and is active; student not already assigned. PATCH allows `invited -> absent` or `joined -> absent` only. |
| Success state | Participant row created with `join_status = invited`; appears in session participant list and in the student's `/me/exam-sessions` list. |
| Failure and recovery | 409 duplicate participant, 400/422 invalid student or state, 403/404 access. No unassign or restore-from-absent action exists. **Supervisor assignment has no endpoint, model field, or UI.** |

#### Step 5 — Student accesses the scheduled examination

| Attribute | Actual behavior |
|---|---|
| Responsible role | Student. |
| Frontend route | `/student/exams` (list); `/student/exams/[id]` (session page); `/student/dashboard` also summarizes upcoming sessions. |
| User action | Open the student exams list and select an assigned session. |
| Backend endpoint | `GET /api/v1/me/exam-sessions`; `GET /api/v1/exam-sessions/{session_id}` (own assignment only); `GET /api/v1/exam-sessions/{session_id}/participation`; notice and monitoring endpoints load on the detail page. |
| Database entities | `ExamSession`, `Participant`, `Exam`, `MonitoringNoticeAcknowledgement`, `MonitoringSession`. |
| Preconditions | Active student account with a `Participant` row for the session. Exam status is not checked. Session status is not restricted for reading. |
| Success state | Student sees session date/time, session status, and session identifier. **Student does not see exam title, description, or instructions**: there is no student-read endpoint for `Exam`, and the page labels sessions as “Exam session” plus a short ID. |
| Failure and recovery | 403/404 if not assigned or inaccessible; page shows an error state or empty list. No way to self-assign. If the student is unassigned, an administrator must add them. |

#### Step 6 — Student acknowledges the monitoring notice

| Attribute | Actual behavior |
|---|---|
| Responsible role | Student. |
| Frontend route | `/student/exams/[id]` → Monitoring notice card. |
| User action | Read the notice and check the confirmation checkbox; the page calls the acknowledgement endpoint. |
| Backend endpoint | `GET /api/v1/exam-sessions/{session_id}/monitoring-notice-acknowledgement`; `POST /api/v1/exam-sessions/{session_id}/monitoring-notice-acknowledgement` |
| Database entities | `MonitoringNoticeAcknowledgement`, `Participant`, `ExamSession`, `User`. |
| Preconditions | Active student with participant assignment. Notice version is hardcoded to `"1"` in frontend and service. Assignment only; joining and session status are not required. The API does not block acknowledgement for finished/cancelled sessions. |
| Success state | Acknowledgement row created (or existing row returned); UI marks the notice acknowledged and unlocks the Start monitoring action. Repeating is idempotent. |
| Failure and recovery | 403/404/422 shown on the page with retry. The UI explicitly states the acknowledgement is not camera permission and not legal consent. There is no revoke or notice-version history UI. |

#### Step 7 — Student prepares and starts the examination

| Attribute | Actual behavior |
|---|---|
| Responsible role | Student. |
| Frontend route | `/student/exams/[id]` → Participation (`Join exam session`) and Monitoring (`Start monitoring`). |
| User action | Join the session, then start monitoring after the notice is acknowledged. There is no separate camera preflight or exam content step. |
| Backend endpoint | Join: `POST /api/v1/exam-sessions/{session_id}/join`. Start monitoring: `POST /api/v1/exam-sessions/{session_id}/monitoring-session`. |
| Database entities | `Participant`, `ExamSession`, `MonitoringNoticeAcknowledgement`, `MonitoringSession`, `MonitoringDataAccessAudit`. |
| Preconditions | Join: assigned student; session not `finished`/`cancelled`; current time within `scheduled_start..scheduled_end`; participant not `absent`. Start monitoring: assigned student; notice acknowledged (version `"1"`); participant `join_status = joined`; session not `finished`/`cancelled`; monitoring worker available. Starting monitoring does **not** require session status `running` or the time window. |
| Success state | Join returns participant with `join_status = joined` and `joined_at`. Start returns 201 for a new monitoring session or 200 for an existing bindable session; status is `connecting` while the worker starts, then calibration advances. Browser begins camera capture. |
| Failure and recovery | Join outside window or terminal/absent returns 409; 403 unassigned. Start returns 409 if not joined/already active/unbindable, 503 if worker unavailable. Frontend shows an error and retry. Repeating join/submit is idempotent. A participant can become stuck `joined` after the time window if staff never change session status. No exam questions exist to answer. |

#### Step 8 — Monitoring begins and processes camera frames

| Attribute | Actual behavior |
|---|---|
| Responsible role | Student browser and backend monitoring worker; staff observe. |
| Frontend route | `/student/exams/[id]` active monitoring panel; staff views `/admin/monitoring/[id]`, `/supervisor/monitoring/[id]`. |
| User action | Student grants camera (and optionally microphone/screen share); client captures and sends frames until submit, stop, or terminal session. Staff can stop an active monitoring session from the monitoring detail page. |
| Backend endpoint | `POST /api/v1/monitoring-sessions/{id}/frame`; `POST /api/v1/monitoring-sessions/{id}/audio`; `POST /api/v1/monitoring-sessions/{id}/screen-recording`; `POST /api/v1/monitoring-sessions/{id}/stop`. |
| Database entities | `MonitoringSession` (status, calibration, worker binding), `MonitoringEvent`, `MonitoringDataAccessAudit`; screen recording is appended to a file on the server. |
| Preconditions | Student owns the monitoring session; worker bound and available. Frame upload expects an image; screen recording chunks have MIME and size checks. Camera permission and browser secure context are required for capture. |
| Success state | Camera frames are processed; calibration moves through `collecting` to `calibrated` when ready; monitoring status moves to `monitoring`; worker availability is reported. Screen recording becomes downloadable by staff when at least one chunk exists. |
| Failure and recovery | Camera denied/unavailable/disconnected shows local camera status and retry. Worker absent returns 503. Repeated transport failures retry with backoff and then stop capture. Worker crash marks monitoring `failed`; startup reconciliation marks stale sessions `disconnected`. `failed`/`ended` cannot restart; `disconnected` can bind again. Stop returns `already_ended` for terminal sessions; a stop timeout can leave state uncertain until reconciliation. |

#### Step 9 — Monitoring observations are generated

| Attribute | Actual behavior |
|---|---|
| Responsible role | Monitoring worker generates; backend persists; staff read; student sees only live local signals. |
| Frontend route | Student `/student/exams/[id]` overlay/snapshots/voice alert; staff event lists at `/admin/events`, `/supervisor/reviews`, `/admin/monitoring/[id]`, `/supervisor/monitoring/[id]`. |
| User action | No direct user creation action. Staff filter and open events; student sees recent observations while monitoring is active. |
| Backend endpoint | Worker-internal persistence through `MonitoringEventService`; reads via `GET /api/v1/monitoring-sessions/{id}/events` (administrator/supervisor). Frame/audio responses include `recorded_events`. |
| Database entities | `MonitoringEvent` rows linked to `MonitoringSession`. |
| Preconditions | Active monitoring worker processing uploaded frames/audio; events are insert-only with type, description, confidence (nullable), face count (nullable), and occurred time. |
| Success state | Observations are persisted and broadcast over the monitoring WebSocket topic. Event types: `NO_FACE_DETECTED`, `MULTIPLE_FACES`, `HEAD_ORIENTATION_CHANGE`, `EYE_MOVEMENT`, `MOUTH_MOVEMENT`, `PROHIBITED_OBJECT`, `VOICE_DETECTED`. Events remain **reviewable signals, not proof of misconduct**. |
| Failure and recovery | Failed persistence does not change the monitoring lifecycle; worker processing errors are reported separately. Students have no API access to persisted events. There is no delete, edit, or dismiss event action. |

#### Step 10 — Supervisor reviews observations and records decisions

| Attribute | Actual behavior |
|---|---|
| Responsible role | Supervisor (create); administrator (read-only). |
| Frontend route | Supervisor `/supervisor/reviews` (also `/supervisor/events` redirects here) → select exam session, monitoring session, event → Review action. Admin `/admin/events` is read-only. |
| User action | Supervisor opens an event, chooses a decision and optional notes, confirms. Administrator can inspect events/reviews, export CSV, open reports/recordings, and stop active monitoring, but cannot create a review. |
| Backend endpoint | `POST /api/v1/monitoring-sessions/{monitoring_session_id}/reviews` (supervisor only); `GET /api/v1/monitoring-sessions/{monitoring_session_id}/reviews` (administrator/supervisor). |
| Database entities | `SupervisorReview`, `MonitoringEvent`, `MonitoringSession`, `Participant`, `Exam`. |
| Preconditions | Active supervisor; monitoring session belongs to an exam owned by the supervisor; event belongs to the same monitoring session; decision is one of `no_issue`, `needs_attention`, `inconclusive`; notes follow schema limits; optional `monitoring_event_id` may be null for a session-level review (API supports it; no dedicated UI action). |
| Success state | HTTP 201 creates a new append-only row with reviewer and timestamp. Event rows display the latest review or “Not reviewed”. Duplicate reviews are permitted by design; history is preserved. |
| Failure and recovery | 403 for administrators, students, or supervisors who do not own the exam; 404 missing event/session; 422 validation. UI shows the API error. There is no edit or delete; a correction requires a new review row. No “confirmed misconduct” decision exists. |

#### Step 11 — Examination session is completed

| Attribute | Actual behavior |
|---|---|
| Responsible role | Staff finish/cancel the session. Student submits their own participation. |
| Frontend route | Staff session detail `/admin/exam-sessions/[sessionId]` or `/supervisor/exams/[sessionId]` → Start / Finish / Cancel. Student `/student/exams/[id]` → Submit. |
| User action | Staff transition session status; student confirms submit. Monitoring stop is triggered for active sessions on terminal transition/submit cleanup. |
| Backend endpoint | Staff: `PATCH /api/v1/exam-sessions/{session_id}` with status `running`, `finished`, or `cancelled`. Student: `POST /api/v1/exam-sessions/{session_id}/submit`. |
| Database entities | `ExamSession`, `Participant`, `MonitoringSession`, `MonitoringDataAccessAudit`. |
| Preconditions | Staff: owning administrator/supervisor; legal transition only (`scheduled -> running/cancelled`, `running -> finished/cancelled`). Student: assigned participant with `join_status = joined`; session not finished/cancelled; current time `<= scheduled_end`. |
| Success state | Staff transition updates session status; finish/cancel cleanup attempts to end active monitoring workers (`connecting`, `calibrating`, `monitoring`) and mark monitoring `ended`. Student submit sets participant `submitted` and cleanup disconnects a running worker. **Submit does not transition the exam session.** `started_at`/`ended_at` are not set automatically unless included in the PATCH payload. |
| Failure and recovery | 409 illegal transition or submit outside rules; 403/404 access. Cleanup failure is best-effort and does not roll back the status change. Finished/cancelled sessions are terminal and cannot reopen; stale workers reconcile as disconnected. No automatic completion when all participants submit. |

#### Step 12 — Authorized users access relevant history

| Attribute | Actual behavior |
|---|---|
| Responsible role | Administrator, supervisor, student, each scoped by role. |
| Frontend route | Admin: `/admin/monitoring`, `/admin/monitoring/[id]`, `/admin/events`, `/admin/exam-sessions/[id]`. Supervisor: `/supervisor/history`, `/supervisor/reviews`, `/supervisor/monitoring/[id]`, `/supervisor/exams/[id]`, `/supervisor/users/[userId]` (requires `exam_session_id` query). Student: `/student/history`, `/student/exams/[id]`, `/student/profile`. |
| User action | Browse lists, open details, download report/screen recording (staff), export event CSV (admin), inspect review history (supervisor). |
| Backend endpoint | `GET /api/v1/exam-sessions`, `GET /api/v1/exam-sessions/{id}`, `GET /api/v1/monitoring-sessions/{id}`, `GET /api/v1/exam-sessions/{id}/monitoring-sessions`, `GET /api/v1/me/exam-sessions`, `GET /api/v1/me/monitoring-sessions`, `GET /api/v1/monitoring-sessions/{id}/events`, `GET /api/v1/monitoring-sessions/{id}/reviews`, report and recording downloads, `GET /api/v1/exams/{id}` (staff only), participants list. |
| Database entities | Session, participant, monitoring, event, review, audit rows. |
| Preconditions | Active authenticated role; resource within scope. Supervisor scope is owning-exam only. Student scope is own participant/monitoring rows. |
| Success state | Role-appropriate history is visible. **Limits:** admin has no global review-history page; supervisor history loads max 100 exam sessions × 100 monitoring sessions × 100 reviews into the browser; student history shows assigned sessions and own monitoring records but no observations, review outcomes, reports, or recordings. Monitoring reports and recording downloads are audited. |
| Failure and recovery | 401/403/404 states use `ErrorState` with retry or role redirect. There is no retention-policy UI and no support/dispute workflow for students. |

## 4. Administrator workflow

Canonical admin navigation (actual): Dashboard, Users, Exams, Exam sessions,
Monitoring, Events. Role guard allows only `administrator`.

| Workflow area | Route and actions | Actual behavior and limits |
|---|---|---|
| Account management | `/admin/users`: list/filter users; create user; `/admin/users/[userId]`: view, edit name/email/role/status, disable/delete. | Only active administrators. Last active administrator is protected from disabling/deleting. Deleting a referenced user disables it instead of removing history. Disabled users cannot sign in and sessions are revoked. No self-service password reset. |
| Exam preparation | `/admin/exams`: list exams, create exam, publish draft; `/admin/exams/[examId]`: edit metadata, archive, delete, view exam sessions for the exam. | Metadata only. There is no content authoring, instructions body, publish validation, or unpublish. Publish appears in both list and edit dialog. |
| Scheduling | `/admin/exam-sessions`: filter/list sessions; schedule session from a dropdown that includes all exams; open detail. | Session creation defaults to `scheduled`. Draft exams can be scheduled; archived exams are blocked by backend. |
| Assignments | Session detail → Participants: add active student, mark absent; links to student detail. | No supervisor assignment exists. No bulk participant import or unassign. |
| Session lifecycle | Session detail → Start / Finish / Cancel; edit schedule; delete session; monitoring records and links. | Only legal transitions are accepted. Status changes are manual. Starting a session does not auto-join students or start monitoring. Deleting a session is a hard delete when allowed by service checks. |
| Monitoring | `/admin/monitoring`: select exam session from latest 100 sessions, view monitoring sessions, open detail. `/admin/monitoring/[id]`: view lifecycle, calibration, worker availability, recent events, reviews, report/recording, Stop action. | Stop is shown for every non-ended monitoring session (including pending/disconnected/failed), though stop may return `worker_not_found`/`already_ended`. Admin cannot edit/delete events or reviews. |
| Administrative review | `/admin/events`: select exam session → monitoring session → event type; read event list, latest review decision, review history; open monitoring/student context; export filtered CSV. | Read-only. Admin cannot create a supervisor review. No global review history/queue page; events require two selectors before data appears. |
| History and retention | Monitoring list, event review, reports, screen recordings; retention policy backend only. | No retention-policy UI, no global data/audit history screen. |

Primary admin tasks that work end-to-end today: create metadata exam →
schedule session → assign students → observe monitoring → inspect read-only
events/reviews/reports. Tasks that do not: deliver exam content, assign a
supervisor to an admin-created session, enforce publish before scheduling.

## 5. Supervisor workflow

Canonical supervisor navigation (actual): Dashboard, Assigned exam sessions
(route `/supervisor/exams`), Monitoring, Reviews, History. Role guard allows
only `supervisor`. Legacy paths `/supervisor/exam-sessions*`,
`/supervisor/sessions*`, and `/supervisor/events` redirect to the canonical
paths. `/supervisor/users/[userId]` is intentionally hidden from navigation
and requires `?exam_session_id=`.

| Workflow area | Route and actions | Actual behavior and limits |
|---|---|---|
| Assigned sessions | `/supervisor/exams`: lists sessions for exams created by this supervisor; open session `/supervisor/exams/[sessionId]`. | Label says “Assigned exam sessions”, but assignment is creator ownership. Sessions for administrator-created exams do not appear. No UI to create exams or sessions, although backend permits creating sessions for the supervisor's own exams. |
| Session management | `/supervisor/exams/[sessionId]`: edit schedule, Start/Finish/Cancel, manage participants, view monitoring records. | Same shared session detail component as admin, scoped to owned exams. Supervisor can add/mark absent participants. |
| Session monitoring | `/supervisor/monitoring`: latest 100 exam sessions for owned exams, monitoring sessions, open detail. `/supervisor/monitoring/[id]`: lifecycle, calibration, worker state, recent events, reviews, report/recording, Stop. | Stop action is available on non-ended sessions. Same worker failure/recovery constraints as admin. |
| Event review | `/supervisor/reviews` (alias `/supervisor/events`): pick exam session, monitoring session, event type; inspect event and review history; open Review dialog; confirm decision (`no_issue`, `needs_attention`, `inconclusive`) with notes. | Only supervisor can create reviews. Duplicate reviews are allowed and preserved. No dedicated session-level review UI though API supports null event id. Links to student detail go to `/supervisor/users/{student_id}?exam_session_id=...`, which loads participant-scoped context, not account details. |
| Review history | `/supervisor/history`: loads up to 100 exam sessions, each up to 100 monitoring sessions, each up to 100 reviews; filters/paginates client-side. | Capped and browser-side; no direct links from history rows to session/event, no server-side filtering. |
| History access | Reports/recordings from monitoring detail; event views; student detail. | Only owned exams. No supervisor profile page. |

## 6. Student workflow

Canonical student navigation (actual): Dashboard, My exams (`/student/exams`),
History, Profile. No internal monitoring terms in navigation tests. Role guard
allows only `student`.

| Workflow stage | Route and actions | Actual behavior and limits |
|---|---|---|
| Upcoming exams | `/student/dashboard`: next session summary, session counts, “Before you start” guidance; `/student/exams`: assigned sessions list with status and schedule. | Only assigned sessions appear. Student sees session identifier and schedule, not exam title/description/instructions. |
| Exam details | `/student/exams/[id]`: session metadata, participation card, monitoring notice, monitoring steps, monitor status, local overlay/snapshots/voice alerts. | Start monitoring requires notice acknowledgement **and** joined status. Step strip omits Join; Join is a separate button in the participation card. Backend join window errors are not pre-empted in UI. |
| Monitoring notice | Notice card checkbox on `/student/exams/[id]`. | Calls notice endpoint; copy says not camera permission/legal consent and that retention policy/support procedures are not yet provided. Version hardcoded to `"1"`. |
| Camera readiness / start | Camera permission requested when monitoring starts; Start monitoring button gated by notice acknowledgement; camera status and calibration shown locally. | No preflight screen before starting; no server-persisted camera availability. Student UI exposes technical terms such as worker state/calibration in places. Failed/ended monitoring cannot be restarted. |
| Participation / completion | Join button, then monitoring capture, then Submit button; Stop monitoring control. | Join allowed only in scheduled time window. Submit allowed for joined participants until `scheduled_end`; it sets participant `submitted` and ends/disconnects monitoring, but does not finish the session. No exam questions exist. |
| Permitted history | `/student/history`: assigned sessions and own monitoring records (status, calibration, worker availability); `/student/profile`: account details read-only. | No observations, review outcomes, reports, recordings, or acknowledgement history. History rows do not link to monitoring details. Profile is read-only; no password change/reset flow. |

## 7. Actual status transitions

Only status values present in backend models/services are listed. Backend
statuses are enforced by service transition tables; frontend status label maps
mirror them but role guards and disabled states are as described.

### 7.1 Account status (`User.status`)

Values: `active`, `disabled`. No transition table: update accepts either value,
subject to last-active-administrator protection and reference checks on delete.
Disabling revokes sessions and blocks login.

### 7.2 Exam status (`Exam.status`)

| From | Allowed to | Notes |
|---|---|---|
| `draft` | `draft`, `published`, `archived` | Creation may set any status. No content/publish gate. No unpublish. |
| `published` | `published`, `archived` | Cannot return to draft. |
| `archived` | `archived` | Creating sessions for archived exams is blocked. Metadata PATCH is still accepted; UI copy calls archived read-only. |

### 7.3 Exam-session status (`ExamSession.status`)

| From | Allowed to | Notes |
|---|---|---|
| `scheduled` | `scheduled`, `running`, `cancelled` | Creation may set any status. UI creates `scheduled` and exposes manual Start/Finish/Cancel. |
| `running` | `running`, `finished`, `cancelled` | No automatic transition from time window. `started_at` is not auto-set. |
| `finished` | `finished` | Terminal. Cleanup attempts to end active monitoring workers. `ended_at` not auto-set. |
| `cancelled` | `cancelled` | Terminal. Cleanup attempts to end active monitoring workers. `ended_at` not auto-set. |

Frontend session detail displays available actions from the same state map.
Deletion is separate from cancellation and depends on service constraints.

### 7.4 Participant status (`Participant.join_status`)

| Event | Transition | Rule |
|---|---|---|
| Student joins | `invited -> joined` | Assigned student; not `absent`; session not finished/cancelled; now in `scheduled_start..scheduled_end`. Idempotent if already joined. |
| Staff marks absent | `invited -> absent` or `joined -> absent` | PATCH endpoint only accepts target `invited` or `absent` (no staff join/submit). |
| Student submits | `joined -> submitted` | Not finished/cancelled; now `<= scheduled_end`. No start-time guard. Idempotent if already submitted. |
| Terminal behavior | `submitted` and `absent` cannot change | No unassign, restore absent, or reopen submitted in current API. |

### 7.5 Monitoring-session status (`MonitoringSession.status`)

| From | Allowed to | Notes |
|---|---|---|
| `pending` | `connecting`, `failed`, `ended` | Binding a worker requires `pending` or `disconnected`. |
| `connecting` | `connecting`, `calibrating`, `disconnected`, `failed`, `ended` | Worker startup/calibration progress. |
| `calibrating` | `calibrating`, `monitoring`, `disconnected`, `failed`, `ended` | Calibration must be sufficient before monitoring. |
| `monitoring` | `monitoring`, `disconnected`, `failed`, `ended` | Active capture/processing. |
| `disconnected` | `disconnected`, `connecting`, `failed`, `ended` | Can bind a replacement worker. |
| `failed` | `failed`, `ended` | Cannot restart. No new monitoring session can be created for the same participant. |
| `ended` | `ended` | Terminal. Cannot restart. |

Worker startup reconciliation marks stale active sessions `disconnected`.
Session finish/cancel cleanup targets active sessions `ended`. Student submit
cleanup targets the worker's active session `disconnected`. Stop maps worker
results (`stopped`, `already_stopped`, `worker_not_found`, `failed`, timeout)
to a disconnect or failure result; timeout leaves state unresolved until
reconciliation.

### 7.6 Camera calibration status (`MonitoringSession.calibration_status`)

Values: `not_started`, `collecting`, `calibrated`, `failed`.

| From | Allowed to |
|---|---|
| `not_started` | `not_started`, `collecting`, `failed` |
| `collecting` | `collecting`, `calibrated`, `failed` |
| `calibrated` | `calibrated`, `failed` |
| `failed` | `failed` |

Binding a pending/disconnected session resets calibration to `not_started`.
Calibration is a server-side signal derived from frame processing; selecting
camera input in the browser is not the same state.

### 7.7 Camera availability

**No server-persisted camera availability field or entity exists.** What the
system has instead:

- Browser-local camera states in the student client: idle, starting, ready,
  disconnected, error (labels derive from capture and MediaStream events).
- Server calibration status (`not_started`, `collecting`, `calibrated`,
  `failed`) on the monitoring session.
- Worker availability/state reported by the in-process registry
  (`worker_available`, `worker_state`) separately from the lifecycle.

Monitoring detail explicitly states that camera/video hardware is “Not
reported by the backend”. A real camera-availability check before start does
not exist.

### 7.8 Monitoring events

`MonitoringEvent` has **no status column and no transitions**. It is insert-only
with seven event types listed in step 9. “Not reviewed” is derived from the
absence of a corresponding `SupervisorReview`. There is no reviewed/confirmed/
dismissed event state, no edit, and no delete. Review decisions belong to review
rows, not to the event itself.

### 7.9 Supervisor review decisions (`SupervisorReview.decision`)

Values: `no_issue`, `needs_attention`, `inconclusive`. Append-only; no update or
delete; duplicate reviews are allowed. A review can reference an event or be
session-level (`monitoring_event_id = null`, API only). The reviewer is
recorded. There is no `pending`, `approved`, `rejected`, or “misconduct”
status. The table displays the latest review, while review history is loaded
separately.

### 7.10 Notice acknowledgement

Boolean-like record per student/session/version (`notice_version = "1"`),
immutable and idempotent. There is no revoke, expiry, or version-change UI.

### 7.11 Recommended wording: internal vs student-facing

Keep internal status names in admin/supervisor operational views where exact
system state matters; use plain, non-technical wording for students. Do not
call observations “cheating”, “violation”, or “proof”.

| Internal value | Student-facing label | Notes |
|---|---|---|
| Exam `draft` | Not open yet | Student should not see drafts unless intentionally granted access. |
| Exam `published` | Scheduled / Open | Show only when publish gating is implemented. |
| Exam `archived` | Closed | Do not expose archive details to students. |
| Session `scheduled` | Upcoming | Show date/time and join window explicitly. |
| Session `running` | In progress | Student action: Join / Start exam. |
| Session `finished` | Completed | Student action: View session summary if allowed. |
| Session `cancelled` | Cancelled | State that no action is needed; show contact route if available. |
| Participant `invited` | Not joined yet | Avoid “invited” in student UI. |
| Participant `joined` | Checked in / In session | Align with the presence of exam content. |
| Participant `submitted` | Submitted | Show submission confirmation and time. |
| Participant `absent` | Absent | Staff-facing reason should not leak automatically. |
| Monitoring `pending` | Waiting to start | Do not show worker internals. |
| Monitoring `connecting` | Starting camera | Include retry guidance on failure. |
| Monitoring `calibrating` | Checking camera | Explain positioning/lighting requirements. |
| Monitoring `monitoring` | Monitoring active | Reassure that observations are reviewed by a person, not automatic proof. |
| Monitoring `disconnected` | Camera stopped / Reconnecting | Explain whether the student can restart and how. |
| Monitoring `failed` | Camera check failed | Explain next step; today restart is not possible, so wording must not promise retry. |
| Monitoring `ended` | Monitoring finished | Avoid “session ended” confusion with exam session state. |
| Calibration `not_started` | Not checked | Hide unless action is needed. |
| Calibration `collecting` | Checking camera | Keep minimal progress indication. |
| Calibration `calibrated` | Camera ready | Use as readiness confirmation. |
| Calibration `failed` | Camera check needs attention | Pair with concrete fix steps. |
| Review `no_issue` | No follow-up needed | For staff; do not expose raw decision values to students without policy. |
| Review `needs_attention` | Follow-up needed | Phrase as a review outcome, not a finding of misconduct. |
| Review `inconclusive` | Not enough information | Same caution. |
| Event “no review row” | Not reviewed (staff) / No outcome shared (student) | Never label as “cheating detected”. |
| Notice acknowledged | Monitoring notice acknowledged | State explicitly it is not camera permission or legal consent. |

## 8. Frontend route-to-backend endpoint mapping

All API paths below are relative to `/api/v1`. `GET /auth/me` is called during
session bootstrap; `POST /auth/logout` (and session-revocation endpoints) is
called from the account menu. A WebSocket at `/api/v1/ws` is used by monitoring
and event-review views for cache invalidation.

### 8.1 Public and shared routes

| Route | Guard / component | Frontend action and backend calls |
|---|---|---|
| `/` | Redirect | Sends unauthenticated users to `/login`; authenticated users route by role home. |
| `/login` | Public `LoginForm` | `POST /auth/login`; auth context then calls `GET /auth/me`. Redirects authenticated users to role home. |
| `/forgot-password` | Public static page | No API call. States that password reset is not available. |
| `/unauthorized` | Public/client | Offers sign-out (`POST /auth/logout`) and role-appropriate navigation. |
| `/not-found` | Public | Navigation only. |
| Shared shell | `AppShell` | `GET /auth/me` context; navigation by role; logout API; no shared domain calls. |

### 8.2 Administrator routes

| Route | Feature / actions | Backend endpoints |
|---|---|---|
| `/admin/dashboard` | Counts, recent users, exams, recent sessions | `GET /users?limit=200`, `GET /exams?status=published&limit=1`, `GET /exams?status=draft&limit=1`, `GET /exams?limit=5`, `GET /exam-sessions?limit=5` (exact query params mirror list wrappers). |
| `/admin/users` | User list/filter/create | `GET /users` (role/status filters), `POST /users` |
| `/admin/users/[userId]` | User detail/edit/disable/delete | `GET /users/{user_id}`, `PATCH /users/{user_id}`, `DELETE /users/{user_id}` |
| `/admin/exams` | Exam list, create dialog, quick publish | `GET /exams`, `POST /exams`, `PATCH /exams/{exam_id}` |
| `/admin/exams/[examId]` | Exam detail, edit/archive/delete, sessions for exam | `GET /exams/{exam_id}`, `GET /exam-sessions?exam_id={id}&limit=5`, `PATCH /exams/{exam_id}`, `DELETE /exams/{exam_id}` |
| `/admin/exam-sessions` | Session list/filter/schedule | `GET /exams?limit=100` (schedule dropdown; includes all statuses), `GET /exam-sessions`, `POST /exam-sessions` |
| `/admin/exam-sessions/[sessionId]` | Shared session detail: lifecycle, participants, monitoring records | `GET /exam-sessions/{session_id}`, `GET /exams/{exam_id}`, `GET /exam-sessions/{session_id}/participants`, `GET /exam-sessions/{session_id}/monitoring-sessions`, `PATCH /exam-sessions/{session_id}`, `DELETE /exam-sessions/{session_id}`, `POST /exam-sessions/{session_id}/participants`, `PATCH /participants/{participant_id}` |
| `/admin/monitoring` | Choose latest exam session; list monitoring sessions | `GET /exam-sessions` (latest 100 options via list endpoints), `GET /exam-sessions/{session_id}/monitoring-sessions` |
| `/admin/monitoring/[monitoringSessionId]` | Monitoring detail, recent events, reviews, stop, report/recording | `GET /monitoring-sessions/{id}`, `GET /monitoring-sessions/{id}/events`, `GET /monitoring-sessions/{id}/reviews`, `POST /monitoring-sessions/{id}/stop`, `GET /monitoring-sessions/{id}/report?format=html|pdf`, `GET /monitoring-sessions/{id}/screen-recording`; WebSocket topic |
| `/admin/events` | Read-only event/review review, CSV export, links to monitoring | `GET /exam-sessions` (options), `GET /exams` (options), `GET /exam-sessions/{session_id}/participants`, `GET /monitoring-sessions/{id}/events`, `GET /monitoring-sessions/{id}/reviews`, `GET /exam-sessions/{session_id}`; WebSocket topic. No review-create call; CSV is generated client-side. |

### 8.3 Supervisor routes

| Route | Feature / actions | Backend endpoints |
|---|---|---|
| `/supervisor/dashboard` | Own-exam session summary | `GET /exam-sessions?limit=100`, `GET /exams?limit=100` |
| `/supervisor/exams` | “Assigned exam sessions” list | `GET /exams?limit=100` (selector), `GET /exam-sessions` |
| `/supervisor/exams/[sessionId]` | Shared session detail with supervisor context | `GET /exam-sessions/{session_id}`, `GET /exams/{exam_id}`, participants list/add/absent, monitoring sessions list, `PATCH /exam-sessions/{session_id}`, `DELETE /exam-sessions/{session_id}` (all scoped by owning exam). |
| `/supervisor/monitoring` | Latest 100 exam sessions; monitoring list | `GET /exam-sessions` (latest options), `GET /exam-sessions/{session_id}/monitoring-sessions` |
| `/supervisor/monitoring/[monitoringSessionId]` | Monitoring detail, stop, report/recording, events/reviews | Same monitoring endpoints as admin monitoring detail; scoped to owned exams. |
| `/supervisor/reviews` | Event/review workspace; create review | `GET /exam-sessions` (options), `GET /exams` (options), `GET /exam-sessions/{session_id}/participants`, `GET /exam-sessions/{session_id}/monitoring-sessions`, `GET /monitoring-sessions/{id}/events`, `GET /monitoring-sessions/{id}/reviews`, `POST /monitoring-sessions/{id}/reviews`; WebSocket topic. |
| `/supervisor/history` | Capped review history, client-side filtering/pagination | `GET /exam-sessions?limit=100`, `GET /exam-sessions/{id}/monitoring-sessions?limit=100`, `GET /monitoring-sessions/{id}/reviews?limit=100` |
| `/supervisor/users/[userId]` | Hidden participant-scoped student page; requires `?exam_session_id=` | `GET /exam-sessions/{exam_session_id}`, `GET /exams/{exam_id}`, `GET /exam-sessions/{exam_session_id}/participants`, `GET /exam-sessions/{exam_session_id}/monitoring-sessions`; **does not call `/users/{id}`**. |
| `/supervisor/events` | Redirect | Redirects to `/supervisor/reviews` (query preserved). |
| `/supervisor/exam-sessions*`, `/supervisor/sessions*` | Redirect | Redirect legacy aliases to `/supervisor/exams*` with query preserved. |

### 8.4 Student routes

| Route | Feature / actions | Backend endpoints |
|---|---|---|
| `/student/dashboard` | Next session, counts, preparation guidance | `GET /me/exam-sessions` |
| `/student/exams` | Assigned sessions list | `GET /me/exam-sessions` |
| `/student/exams/[id]` | Session detail; notice acknowledgement; join; start/stop monitoring; frame/audio/screen upload; submit | `GET /exam-sessions/{session_id}`, `GET /exam-sessions/{session_id}/participation`, `GET/POST /exam-sessions/{session_id}/monitoring-notice-acknowledgement`, `POST /exam-sessions/{session_id}/join`, `POST /exam-sessions/{session_id}/submit`, `POST /exam-sessions/{session_id}/monitoring-session`, `GET /me/monitoring-sessions` (monitoring state), `POST /monitoring-sessions/{id}/frame`, `POST /monitoring-sessions/{id}/audio`, `POST /monitoring-sessions/{id}/screen-recording`, `POST /monitoring-sessions/{id}/stop`; WebSocket topic if available. |
| `/student/history` | Assigned sessions and own monitoring records | `GET /me/exam-sessions`, `GET /me/monitoring-sessions` |
| `/student/profile` | Read-only profile from auth context | No dedicated profile API; uses `GET /auth/me` bootstrap. No password-change endpoint in UI. |

### 8.5 Routes without a frontend page

- Retention policies (`/api/v1/retention-policies*`) have no frontend route;
  admin navigation deliberately has no “Retention policies” link.
- No route exists for exam content authoring/delivery, supervisor assignment,
  admin global review history, or student support/dispute.

## 9. Identified workflow gaps

### 9.1 Missing backend capabilities

1. **No exam content or delivery model.** No questions, instructions,
   attachments, attempts, answers, or submitted artifacts. Join/Submit change
   only participant status; the student page has no work to complete.
2. **No supervisor assignment.** No relation between a supervisor and an exam
   session/participant. Supervisor authorization is creator ownership only,
   so administrator-created sessions cannot be supervised by any supervisor.
3. **No publish enforcement or unpublish path.** Draft exams can be scheduled;
   student assignment does not check exam status; archived status is not a full
   read-only lock on metadata. There is no transition back to draft.
4. **No server-side session scheduler or automatic lifecycle.** Status changes
   are manual; `started_at`/`ended_at` are not set by status PATCH; no automatic
   join-window enforcement on UI; no automatic finish when the schedule ends or
   when all participants submit.
5. **No recoverable monitoring after failure/end.** One monitoring session per
   participant; `failed`/`ended` cannot restart; failed start has no new
   attempt path without data intervention/cleanup; `disconnected` reconnect
   depends on matching worker binding.
6. **No persisted camera availability or preflight state.** Only browser-local
   camera status, server calibration, and worker availability exist separately.
7. **No notice management/versioning UI.** Version `"1"` is hardcoded; no
   notice authoring, version history, withdrawal, or acknowledgement audit view
   in the UI.
8. **No retention/support workflow in the UI.** Retention policy API exists but
   is not presented; notice explicitly says retention policy and support/dispute
   procedures are not yet provided.

### 9.2 Missing or ambiguous transitions

- Session `scheduled -> running` is manual, but join allows entry inside the
  time window while status is still `scheduled`; monitoring can start without
  `running`; submit does not require `running`. The session status is therefore
  not a reliable description of what students can do.
- Join and monitoring use different preconditions: join checks the time window,
  monitoring checks notice+joined+non-terminal but not time/status. A student
  can be `joined` after the scheduled end if the session remains scheduled,
  then see limited/error behavior.
- Submit checks only `now <= scheduled_end`, not `now >= scheduled_start`, and
  there is no content requirement; a joined student can submit immediately.
- Starting a monitoring session has no time-window or `running` guard; an
  acknowledged notice plus joined status is enough unless the session is
  finished/cancelled. Notice acknowledgement itself is allowed for terminal
  sessions and before join.
- `finished`/`cancelled` are terminal with no reopen; cancellation deletion is
  separate. Failed/ended monitoring has no next state or replacement attempt.
- Review has no resolved/closed state; duplicate reviews are allowed and latest
  is shown, which is intentional append-only history but leaves “current status
  of an event” implicit.

### 9.3 Dead ends, duplicate actions, and confusing navigation

- **False “Assigned exam sessions” label:** supervisor `/supervisor/exams`
  shows creator-owned sessions, not sessions assigned to them. Admin-created
  sessions are absent with no explanation.
- **Legacy alias routes:** `/supervisor/exam-sessions*`, `/supervisor/sessions*`,
  and `/supervisor/events` redirect to other routes. They preserve links but
  create duplicate route concepts and inconsistent naming between nav and URLs.
- **Hidden student detail route:** `/supervisor/users/[userId]` is not in nav
  and shows an empty-state dead end without `?exam_session_id=`; only reachable
  from session/event links.
- **Admin event review selection friction:** `/admin/events` requires choosing an exam session and then a monitoring session before any event appears; there is no global review queue or cross-session filter. Admin can read reviews but cannot record a decision.
- **Duplicate publish action:** `/admin/exams` has a quick Publish button while the edit dialog also exposes the status field; both call `PATCH /exams/{id}`.
- **Breadcrumb and link dead ends:** the “Students” breadcrumb segment has no index route; exam detail’s “Manage sessions” link opens the unfiltered session page instead of sessions for that exam; student detail step strip omits Join; supervisor history rows do not link to session/event.
- **Student identity confusion:** student lists and detail show “Exam session” plus short session IDs instead of exam title/description because no student-safe exam read exists.
- **Admin event/student links:** supervisor event review links to student context correctly, but only for owned sessions; there is no equivalent for admin-created sessions under a supervisor.
- **Technical language for students:** “calibration”, “worker state/availability”, and monitoring lifecycle terms appear in student detail; these should be translated for students.

### 9.4 Missing loading, empty, error, and success states

Existing shared components (`LoadingState`, `EmptyState`, `ErrorState`, `AlertMessage`, `StatusBadge`) are used on most list/detail pages. Remaining specific gaps:

- **Success feedback:** status-changing actions rely on query invalidation and toast/alert where present; review creation success is clear, but join/submit/notice/start/stop/status changes lack a consistent confirmation pattern across pages (some use toasts, some rely on state changes only).
- **Monitor detail stop action:** stop remains visible for non-ended sessions including `pending`, `disconnected`, and `failed`; clicking can produce `worker_not_found`/`already_ended` without a clear state-specific disabled explanation.
- **Time-window awareness:** student join/submit buttons are not disabled or annotated based on the scheduled window; errors appear only after clicking.
- **Empty states:** admin event review shows an empty state when no monitoring session/event exists but gives no direct route to scheduling or assigning participants; supervisor with no owned-creator sessions is not told why “Assigned” sessions are empty; student history monitoring rows give no details path.
- **Supervisor history:** loading is capped and client-filtered; a session beyond the first 100 exam sessions or 100 monitoring sessions per exam session or 100 reviews is silently absent.
- **Retention/support:** no UI state communicates retention policy specifics beyond notice copy.
- **Dashboard:** counts come from limited list queries (for example recent users, 100-session options); labels should not imply global totals when the source is capped.

### 9.5 Frontend/backend mismatches and permission concerns

| Area | Finding |
|---|---|
| Supervisor exam APIs | Backend permits supervisors to create/update/delete own exams and create sessions; supervisor UI provides no exam creation or session creation screen. This is a capability gap, not an over-permission. |
| Supervisor student detail | Route named `/supervisor/users/[userId]` does not call `/users/{id}`; it is participant-scoped and requires an `exam_session_id`. Labeling can mislead users into expecting account details. |
| Archived exam copy | UI says archived stays read-only, but backend metadata PATCH can still edit archived exam fields (status must stay archived). |
| Session creation options | Scheduling dropdown lists all exams including draft; archived is blocked only at API. |
| Notice timing | Notice GET/POST allow assigned students even for terminal sessions; UI copy and placement imply preparation before start. |
| Review permissions | Backend correctly restricts review creation to supervisors and read access to admin/supervisor; frontend prevents admin review creation. No privilege escalation found here. |
| Monitoring access | Tests cover student cross-access rejection, worker-unavailable 503, and supervisor scope; `_authorize_monitoring_access` enforces per-role scoping. |
| Frontend role helpers | `canManageUsers`, `canManageExams`, `canMonitorSessions`, `canReviewEvents` exist in `frontend/src/lib/permissions/index.ts` but most page guards rely on layouts/`RoleGuard`; helper drift risk exists if reused later. |
| Sensitive data | Reports/recording/event access are role-scoped and report/recording access is audited; screen recordings are stored server-side files. Retention enforcement is policy metadata only. |
| Observations vs proof | No schema or UI status labels an observation as cheating/misconduct; reviews are human decisions with neutral outcomes. The main remaining risk is user interpretation, addressed by wording and separating automated observations from review outcomes. |
| Student privacy | Students cannot list events/reviews/reports/recordings; student history exposes only session and monitoring state. |
| Tests | Backend tests cover transition tables, cleanup, participant windows, monitoring lifecycle, cross-access, and review integrity. Frontend tests cover navigation, guards, forms, and review/notice gating. No tests exist for supervisor assignment, exam content, publish gating, student exam title visibility, or full join→monitor→submit→finish flow because those are missing/mismatched. |

## 10. Recommended UI architecture

Keep the existing clean, minimalist, professional direction: flat tables, restrained cards, clear typography, status badges, plain empty/error/loading states, no gradients, no decorative charts, no fake data, no unnecessary technical language. Recommend targeted structural changes only after the P0 backend/policy decisions in section 11.

### 10.1 Role-specific navigation and page hierarchy

Use one canonical route per concept. Keep compatibility redirects temporarily, but navigation and new links should use canonical paths.

**Administrator navigation (proposed groups):**

- Overview — `/admin/dashboard`
- People — `/admin/users` (with `/admin/users/[userId]`)
- Exams — `/admin/exams` (exam list + create; `/admin/exams/[examId]` includes metadata, publish state, and sessions for that exam)
- Sessions — `/admin/exam-sessions` (with `/admin/exam-sessions/[sessionId]` as the operational workspace for participants, lifecycle, and monitoring links)
- Monitoring — `/admin/monitoring` (with `/admin/monitoring/[monitoringSessionId]` for observations, reviews, report, recording, stop)
- Review (read-only) — `/admin/reviews` (proposed canonical page; `/admin/events` redirects or is renamed) with filters by exam/session/event type and links to monitoring detail

**Supervisor navigation (proposed):**

- Overview — `/supervisor/dashboard`
- Sessions — `/supervisor/exams` (rename to “Supervised sessions” only when assignment is real; until then label truthfully, for example “Sessions for my exams”) with `/supervisor/exams/[sessionId]`
- Monitoring — `/supervisor/monitoring` with `/supervisor/monitoring/[monitoringSessionId]`
- Review — `/supervisor/reviews` (review queue; event detail and decision side by side)
- History — `/supervisor/history` (server-filtered, linked rows)
- Remove hidden `/supervisor/users/[userId]` from URL concepts by making student context a section/panel inside session/review or a canonical `/supervisor/sessions/[sessionId]/students/[studentId]` route that requires a valid session context.

**Student navigation (proposed, unchanged minimal count):**

- Overview — `/student/dashboard`
- My exams — `/student/exams` with `/student/exams/[sessionId]` (single linear preparation and exam workspace)
- History — `/student/history`
- Account/Profile — `/student/profile`

Do not show student navigation entries for monitoring, reviews, or administration. Remove internal terms such as worker/calibration from student-facing labels.

### 10.2 Dashboard information architecture

| Role | Primary information | Primary action | Secondary actions |
|---|---|---|---|
| Administrator | Active vs published exams, upcoming/running sessions, active monitoring count, unreviewed observation summary if backed by data | Create exam or schedule session | Open users, open session detail, open read-only review |
| Supervisor | Sessions needing attention (running or recently finished), unreviewed event count for owned sessions, recent review activity | Open review queue | Open monitoring, open history |
| Student | Next upcoming/in-progress session with time and status, required preparation steps | Continue to next exam | View all exams, view history |

Only show metrics backed by actual queries; label any capped list as a list count, not a global total. Prefer a simple “Next action” block over decorative metric cards.

### 10.3 Primary and secondary actions

- One primary action per page/state. For a session: Start (when scheduled and intended), Finish/Cancel (when running), Join/Start exam (student). Place destructive actions (delete, cancel, stop monitoring) in a secondary/danger area with confirmation.
- Remove duplicate publish controls: publish action belongs to exam detail (primary lifecycle action) and optionally list row as a single secondary action with the same label.
- Disable actions that are not currently valid and explain why (for example “Joining opens at 09:00” or “Start monitoring after joining and acknowledging the notice”).
- Student session page should have one ordered stepper: **Review details → Camera check → Acknowledge notice → Join/Start → Active exam & monitoring → Submit**. Reflect actual backend prerequisites and do not claim a step is complete unless the backend state confirms it.

### 10.4 Exam creation and scheduling flow (recommended)

1. Create exam as draft with title, description, duration, and optional schedule; keep explicit Save draft.
2. On exam detail, show a compact preparation checklist (metadata complete; content capability only if added; publish readiness). Provide one clear Publish action and one Archive action. Archived exams must be truly read-only in UI and backend if that is the policy.
3. Schedule a session from the exam detail (“Schedule session”) or session page with the exam preselected and locked; offer only eligible (published, non-archived) exams if publish gating is adopted.
4. Show whether a session uses manual or automatic lifecycle; if manual, make Start/Finish/Cancel a clear status bar with expected transitions and timestamp behavior.
5. If the platform will not deliver exam content, state this explicitly in exam setup and student UI so “Join/Submit” does not imply a quiz that does not exist.

### 10.5 Session detail layout (recommended)

Header: exam title, session schedule, session status badge, primary lifecycle button. Below, in order:

1. **Schedule and lifecycle** — planned window, actual started/ended timestamps, state-specific actions (Start/Finish/Cancel).
2. **Participants** — student roster with join/submit status and monitoring link; add student and mark absent actions; supervisor assignment section only after backend support exists.
3. **Monitoring sessions** — list with distinct badges for monitoring lifecycle and calibration; worker availability shown only to staff.
4. **Review summary** — counts of unreviewed observations and latest review state, with link into review workspace (read-only for admin).
5. **Danger zone** — delete/cancel rules stated plainly.

Use tabs or anchored sections only if content grows; avoid stacking unrelated cards.

### 10.6 Student exam preparation flow (recommended)

1. **Exam details** — title, description/instructions, duration, schedule, allowed materials; requires a student-safe exam read or enriched session response (backend gap).
2. **Camera check** — explicit preflight page/panel that requests camera (and microphone/screen if required), shows plain “camera ready/not ready” state, and lets the student retry before the timer.
3. **Monitoring notice** — plain language, what is observed, what is stored, retention/support statement when available; acknowledgment is separate from camera permission.
4. **Join/Start** — one clear action with window messaging; start monitoring automatically only when prerequisites are met. If monitoring cannot restart after failure, say so and give a support path rather than promising a retry.
5. **Active exam** — minimal persistent status (time remaining, camera active, connection state), clear Submit action, and a confirmation step. Do not surface worker IDs or raw calibration internals.
6. **Completion** — confirmation with submitted time and what happens next; history shows final states.

### 10.7 Supervisor monitoring and review flow (recommended)

- **Review queue:** server-filtered list of unreviewed events (and optionally recent decisions), grouped or filterable by session/student; each row shows event type, time, confidence if present, and current review state.
- **Event workspace:** event detail (type, time, confidence, description, student/session context) beside or above a compact review form with three neutral decisions and notes. After save, show the new decision and preserve prior reviews in a history list. Support “next unreviewed” navigation if volume warrants it.
- **Session-level review:** expose the existing nullable-event review capability only after product rules define when it applies; otherwise keep event-only UI.
- **Monitoring detail:** show lifecycle and calibration to staff, recent events, latest reviews, report/recording controls, and a state-aware stop action. Keep history separate from current state.
- **History:** server-side pagination/filtering with links to session/event; do not load nested 100×100×100 sets.
- **Admin read-only review:** same information architecture without decision form; clear “Read-only” label.

### 10.8 Consistent lifecycle presentation

- Show separate badges for **session state**, **monitoring state**, **calibration**, and **review state**; never combine them into one ambiguous “status”.
- Use tone consistently from existing status maps; keep neutral labels for observation data and human decisions.
- Staff views may use exact internal labels; student views use the wording table in section 7.11.
- Automated observations are always labeled as reviewable signals. Review decisions use neutral outcomes (`no_issue`, `needs_attention`, `inconclusive`) and never “misconduct confirmed”.

## 11. Prioritized implementation roadmap

Do not start a broad visual redesign before the P0 workflow decisions. Several current UI problems are symptoms of missing or mismatched backend rules; restyling them would not make the workflow coherent.

### P0 — Workflow foundation decisions and backend alignment (prerequisite)

1. **Decide the product boundary for exam delivery.** Either add an exam content/instructions/attempt/submission model, or explicitly position this platform as monitoring-only for exams delivered elsewhere. Document the choice in UI copy and architecture. Do not invent fake questions or fake submission artifacts.
2. **Add a supervisor assignment model.** Introduce an explicit relation from supervisor to exam session (or exam plus session overrides), with API and UI for administrators to assign/unassign supervisors. Replace creator-only supervisor scoping with assignment-based scoping, and update “Assigned exam sessions” to match reality. This is a backend/schema change and is out of scope for this read-only audit.
3. **Define and enforce publish/access rules.** Block session scheduling for unpublished/archived exams (or explicitly allow drafts), gate student visibility on published status, add an unpublish/archive policy, and make archived exams truly read-only in API and UI.
4. **Align time windows and session states.** Decide whether students can join only when session is `running` or within the scheduled window, enforce the same rule for join, monitoring, and submit, pre-empt invalid actions in UI, and define automatic timestamp updates and/or automatic finish behavior. Document manual vs automatic lifecycle.
5. **Provide student-safe exam context.** Add a student read path for exam title, description/instructions, and schedule, or enrich the student session response; remove “Exam session + short ID” as the only identity.
6. **Define monitoring recovery policy.** Decide whether a participant gets one monitoring attempt or a replacement attempt after `failed`/`ended`; if replacement is allowed, add explicit attempt/restart rules. Align stop button visibility and server responses with state. If camera preflight is required, define a backend-persisted check or an explicit client-only preflight contract.

Exit criteria: approved workflow rules; API/schema plan; updated transition matrix; acceptance tests for supervisor assignment, publish gating, join/monitor/submit window alignment, and student exam context before UI changes begin.

### P1 — Targeted workflow UI cleanup (after P0 contracts are stable)

7. **Canonical routes and navigation.** Consolidate alias routes, make session detail the operational workspace, add a filtered session link from exam detail, remove dead ends, and make supervisor student context reachable from session/review rather than a hidden parameter-only route.
8. **Exam and session workflow UI.** Remove duplicate publish actions, add one publish checklist/action, restrict scheduling options to eligible exams, and make session status actions and timestamps clear.
9. **Student preparation flow.** Implement the ordered stepper (details → camera check → notice → join/start → active monitoring → submit), plain-language status labels, time-window guidance, camera retry guidance, and completion confirmation. Hide worker/calibration internals.
10. **Supervisor review workspace.** Build a server-filtered review queue with event detail and review form together, latest decision plus review history, “next unreviewed” navigation if volume justifies it, and session-level review only if policy supports it.
11. **History and admin read-only review.** Add server-side filters/pagination to supervisor history with links to session/event; add admin review-history view under a clear read-only label; make student history rows link to permitted session detail; label capped lists accurately.
12. **Monitoring detail states.** Make Stop state-aware, clarify disconnected/failed/reconnecting states, and ensure report/recording/event/review loading, empty, error, and success states are consistent.
13. **Wording and accessibility pass.** Apply section 7.11 wording, ensure neutral observation/review language, keyboard/focus behavior for dialogs and tables, and status badges with text (not color alone).

Exit criteria: route/navigation consistency tests; frontend workflow tests for student stepper, review queue, and admin read-only review; backend tests for new rules; no duplicate action paths or dead-end states in audited workflows.

### P2 — Operational completeness (after P1)

14. **Retention and support/dispute surfaces.** Expose retention policy information appropriate to each role, add student support/dispute path as policy defines, and keep report/recording access audited.
15. **Operational hardening.** Evaluate automatic session cleanup and stale-worker handling, notification/alerting for failed monitoring, bulk participant assignment if needed, and data export scope. Avoid decorative charts or fake metrics.

### Sequencing note

P0 items 1–6 are product/backend decisions, not styling tasks. P1 items 7–13 should follow stable API contracts so the UI does not encode temporary workarounds.

## Final verdict

### READY WITH GAPS

**Evidence supporting readiness:**

- The core workflow exists and is enforced server-side: exam metadata CRUD, session scheduling, participant assignment, student join/submit, monitoring notice acknowledgement, monitoring session lifecycle with worker binding, frame/audio/screen capture, observation persistence, append-only supervisor reviews, reports, recordings, audit logging, and role scoping.
- Backend tests explicitly cover exam/session status transitions (`test_exam_status_transitions.py`), lifecycle cleanup (`test_exam_lifecycle_cleanup.py`), participant join/submit/access rules (`test_participants.py`), monitoring lifecycle and access (`test_monitoring_session_api_lifecycle.py`, `test_api_integration_monitoring.py`), duplicate reviews and cross-session integrity (`test_monitoring_duplicate_review_api.py`, `test_postgres_event_review_integrity.py`).
- Frontend tests cover role navigation and guards, dashboards, exam/session/participant actions, student notice gating, and event-review permission behavior.
- Automation observations are modeled as insert-only events and human decisions are neutral append-only reviews; no misconduct status or automatic cheating conclusion exists.

**Evidence supporting gaps (why not READY):**

- No exam content/delivery model exists; Join/Submit only change participant status and students cannot view exam title or instructions.
- No supervisor assignment model exists; administrator-created sessions cannot be supervised, and the “Assigned exam sessions” label is inaccurate.
- Publishing is not enforced, archived exams are not fully read-only, lifecycle timestamps are manual, and join/start-monitor/submit rules do not align with session status or each other.
- Student preparation flow omits Join from the step strip, exposes technical worker/calibration terms, and has no camera preflight; monitoring cannot restart after `failed`/`ended`; notice versioning and support/retention surfaces are missing.
- Admin review is read-only with no global review-history view; supervisor history is capped and browser-filtered; several dead-end/alias routes and duplicate actions remain.

**Recommended next implementation phase:** **UX-2 — Workflow Foundation and Access Alignment.** Resolve P0 decisions and backend contracts first (exam-delivery boundary, supervisor assignment, publish/access gating, time/status alignment, student exam context, monitoring recovery policy), then execute the targeted P1 UI cleanup. A broad visual redesign should wait until those rules are stable.

### Audit constraints confirmation

This document is based on read-only inspection of frontend routes/features, navigation, API client, backend routers/models/services, and workflow tests. No application source code, database migration, API change, detector setting, or UI redesign was implemented in this phase. No backend capability or status value was invented; recommendations are clearly marked as proposed.
