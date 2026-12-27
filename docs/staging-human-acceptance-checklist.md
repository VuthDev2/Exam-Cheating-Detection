# Staging Human Acceptance Checklist

Date: 2026-12-27
Repository: `/Users/macos/Desktop/Exam-cheating-detection`
Purpose: controlled human acceptance of the staging deployment after STAGING-1.

This checklist is for a human reviewer. It does not claim that acceptance has
happened. Fill in every result field as **Pass**, **Fail**, or **Not tested**.
Do not mark an item Pass unless it was performed in the stated staging
environment. Attach screenshots, logs, or request IDs as evidence where useful.

Related documents:
- `docs/staging-1-readiness-report.md` — readiness verdict and prerequisites.
- `docs/staging-accessibility-manual-test.md` — detailed accessibility tests.
- `docs/ux-3j-staging-acceptance-gate.md` — earlier gate criteria (note: its
  migration revision and table/foreign-key counts are out of date; see the
  readiness report).

## 1. Environment under test

Record these values before testing. Do not write passwords, tokens, or
connection strings in this document.

| Field | Value |
|---|---|
| Staging URL (HTTPS origin) | |
| Staging branch and commit | |
| Backend process start command and timestamp | |
| Backend process count (must be 1) | |
| Database host / provider / PostgreSQL version | |
| Database name and Alembic revision | |
| Frontend build/commit and process | |
| Reverse proxy and version | |
| Supported browsers and versions | |
| Operating system of test devices | |
| Test date and time range | |

Preconditions that must be true before testing starts:

- [ ] Dedicated empty managed PostgreSQL staging database exists and contains
      no production data.
- [ ] `alembic current` reports `k1f2g3h4i5j6 (head)` on the staging database.
- [ ] One backend process runs with no `--workers`, no Gunicorn pool, and no
      replicas.
- [ ] HTTPS works through the reverse proxy. `/docs`, `/redoc`, and
      `/openapi.json` return 404.
- [ ] `GET https://<staging-origin>/api/v1/health` returns HTTP 200 and
      `{"status":"ok","application":"KIT Exam"}`.
- [ ] Synthetic staging accounts exist for one administrator, one supervisor,
      and at least two students. No real student data is present.
- [ ] The monitoring notice text and privacy terms are approved for staging
      use by the responsible authority.
- [ ] A staging backup exists before testing.

## 2. Roles and sign-off

| Role | Name | Decision (Pass / Fail / Not tested) | Date | Notes |
|---|---|---|---|---|
| Acceptance lead | | | | |
| Administrator workflow reviewer | | | | |
| Student workflow reviewer | | | | |
| Grading and results reviewer | | | | |
| Privacy / data-protection reviewer | | | | |
| Accessibility reviewer | | | | |
| Operations reviewer | | | | |

## 3. Acceptance scenarios

Use the synthetic accounts only. Record request IDs or screenshots in the
evidence column when a scenario produces a problem or needs proof.

### A. Authentication and access control

| ID | Scenario | Steps | Expected result | Result | Tester / date | Evidence / notes |
|---|---|---|---|---|---|---|
| AUTH-1 | Administrator sign-in | Open the login page, enter the synthetic administrator credentials, submit. | Redirected to the administrator dashboard. No error. | Not tested | | |
| AUTH-2 | Supervisor sign-in | Sign in with the synthetic supervisor account. | Supervisor dashboard opens. Administrator screens are not reachable. | Not tested | | |
| AUTH-3 | Student sign-in | Sign in with synthetic student A. | Student dashboard opens. Student cannot open administrator or supervisor pages. | Not tested | | |
| AUTH-4 | Wrong password | Enter a wrong password. | Controlled error message appears. No account details leak. Repeated failures are rate-limited (or return 503 if rate-limit storage is unavailable). | Not tested | | |
| AUTH-5 | Sign out | Use the account menu and sign out. | Session ends. Back navigation does not restore protected data. | Not tested | | |
| AUTH-6 | Unauthenticated access | Open a protected route while signed out. | Redirected to login. No protected data is shown. | Not tested | | |
| AUTH-7 | Disabled account (if a disabled synthetic account exists) | Try to sign in. | Sign-in is refused with a controlled error. | Not tested | | |
| AUTH-8 | Other-student data | While signed in as student A, request student B's result or attempt by direct URL. | Access is denied or the record is not found. No data leak. | Not tested | | |

### B. Administrator workflow

| ID | Scenario | Steps | Expected result | Result | Tester / date | Evidence / notes |
|---|---|---|---|---|---|---|
| ADM-1 | User management | Open Users. Create a synthetic user. Edit a field. Deactivate or disable the user if supported. | Changes save and appear in the list. Validation errors are clear. | Not tested | | |
| ADM-2 | Create exam | Create a draft exam with title, description, and schedule fields. | Exam is created. Detail page shows the new exam. | Not tested | | |
| ADM-3 | Edit exam | Edit the exam title or instructions and save. | Saved values persist after refresh. | Not tested | | |
| ADM-4 | Question types | Add one question of each type: multiple choice, multiple select, true/false, short answer, long answer. | All five types can be added and displayed. | Not tested | | |
| ADM-5 | Options and answers | Add, edit, reorder, and delete options. Set correct answers for each type. | Changes persist. Input validation messages are shown for empty prompt, zero marks, and empty option text. | Not tested | | |
| ADM-6 | Publish exam | Publish the exam from the UI. | Confirmation appears. Exam becomes published. Add/Edit controls are no longer available. | Not tested | | |
| ADM-7 | Published exam lock | Try to edit the published exam through the UI and API. | Edits are rejected (conflict) and no change is saved. | Not tested | | |
| ADM-8 | Archive exam (if used) | Archive an exam and check its controls. | Edit/Add question/Publish/Archive controls are hidden. Edits are rejected. | Not tested | | |
| ADM-9 | Create session | Create an exam session for the published exam. | Session appears with the scheduled time and status. | Not tested | | |
| ADM-10 | Assign participants and supervisor | Assign two synthetic students and a supervisor to the session. | Assignments save and are visible in the session detail. | Not tested | | |
| ADM-11 | Start session | Start the session from the UI. | Status changes to running and success feedback appears. | Not tested | | |
| ADM-12 | Finish session | Finish the session when testing is done. | Session reaches the terminal state and students can no longer start or change answers. | Not tested | | |

### C. Student workflow

| ID | Scenario | Steps | Expected result | Result | Tester / date | Evidence / notes |
|---|---|---|---|---|---|---|
| STU-1 | Assigned session | Sign in as student A. Open the assigned exam and session details. | Session information, schedule, monitoring notice, and workflow steps are visible. | Not tested | | |
| STU-2 | Monitoring notice | Read the notice and tick the acknowledgement checkbox. | Monitoring cannot start before acknowledgement. After acknowledgement, the status shows acknowledged. The acknowledgement is recorded in the database. | Not tested | | |
| STU-3 | Join and start monitoring | Join the session and start monitoring. Allow camera permission when asked. | Monitoring starts and a ready status appears. Denying camera permission gives a clear, non-color-only message. | Not tested | | |
| STU-4 | Start attempt | Start the attempt from the session page. | Attempt page opens with all questions and options. The page has one visible exam title heading. | Not tested | | |
| STU-5 | Answer all types | Answer one question of each type. | Answers can be entered and changed before submission. | Not tested | | |
| STU-6 | Autosave and refresh | Answer a question, wait for save status, then refresh. | Status clearly shows saved or not saved. After refresh, saved answers are restored. | Not tested | | |
| STU-7 | Save failure and retry | Simulate a save failure (for example, disconnect briefly or use a test hook). | "Save failed" appears with a Retry action. Retry recovers to saved. No false "saved" state. | Not tested | | |
| STU-8 | Submit confirmation | Submit the attempt and confirm in the dialog. | Receipt shows submitted status, finalized state, and answered count. | Not tested | | |
| STU-9 | Post-submit lock | Refresh after submission and try to change an answer. | Answers are read-only. Direct API change is rejected (conflict). | Not tested | | |
| STU-10 | Deadline / expiry | With a short test session, wait until the session end and try to save or submit. | Server rejects the save after expiry. The UI shows "Time is up. This attempt has expired. Answers can no longer be changed." and controls are locked. Submitting records the expired terminal state that persists after refresh. | Not tested | | |
| STU-11 | Ineligible attempt | Without joining/acknowledging/monitoring, open the attempt page or call the start API. | Attempt cannot start. The page explains the required step and shows no questions. | Not tested | | |
| STU-12 | Second student isolation | Repeat the student workflow with student B in a separate browser profile. | Student B cannot see or change student A's attempt, monitoring data, or results. | Not tested | | |

### D. Supervisor workflow

| ID | Scenario | Steps | Expected result | Result | Tester / date | Evidence / notes |
|---|---|---|---|---|---|---|
| SUP-1 | Assigned sessions | Sign in as the supervisor. Open the session list. | Only assigned or permitted sessions appear. | Not tested | | |
| SUP-2 | Monitoring view | Open the live monitoring view for the running session. | Session and participant state are visible. Worker status is clear, not color-only. | Not tested | | |
| SUP-3 | Event review | Open a recorded monitoring event and create a review decision. | Review saves and appears under the session. | Not tested | | |
| SUP-4 | Duplicate review guard | Submit the same review again or create a duplicate event review. | Duplicate review is prevented or handled without corrupting data. | Not tested | | |
| SUP-5 | Unauthorized supervisor action | Try to access a session not assigned to this supervisor, or an administrator-only action. | Access is denied. | Not tested | | |
| SUP-6 | History | Open the supervisor history or reviews list. | History is readable and matches reviewed events. | Not tested | | |

### E. Grading, results, and publication

| ID | Scenario | Steps | Expected result | Result | Tester / date | Evidence / notes |
|---|---|---|---|---|---|---|
| GRD-1 | Automatic grading | Submit student A's attempt (with one long answer) and open grading. | Objective questions are graded automatically. Partially graded status shows. Unanswered objective questions score 0. | Not tested | | |
| GRD-2 | Short-answer normalization | Answer a short-answer question with different case and extra spaces from the accepted answer. | Server normalizes and grades it correctly. | Not tested | | |
| GRD-3 | Manual grading | Assign marks and feedback to the long answer. | Grade saves. Total updates. | Not tested | | |
| GRD-4 | Invalid marks | Enter marks above the question maximum and save. | Error "Marks must be between 0 and 5" (or the question maximum) appears. The grade is not saved. | Not tested | | |
| GRD-5 | Grade correction | Change a completed grade and confirm the overwrite dialog. | New marks update the total. The audit log records previous and new marks, feedback, and grader. | Not tested | | |
| GRD-6 | Finalize guard | Try to finalize while grading is incomplete. | Finalization is refused with a clear message. | Not tested | | |
| RES-1 | Finalize and publish | As administrator, finalize and publish the result. | Success feedback appears. The result becomes published. | Not tested | | |
| RES-2 | Hidden before publication | Before publication, check student A's results page and direct result URL. | The unpublished result is not visible. | Not tested | | |
| RES-3 | Student sees own result | Publish, then sign in as student A. | Only student A's published result is visible. Student B cannot see it. | Not tested | | |
| RES-4 | Correction and republication | Correct a grade after publication, then re-finalize and republish. | Student A keeps seeing the old published result until republication, then sees the corrected total. | Not tested | | |
| RES-5 | Re-run automatic grading | Re-run automatic grading after manual grading. | The manual grade and feedback are preserved. Student result remains consistent. | Not tested | | |

### F. Privacy and monitoring notice

| ID | Scenario | Steps | Expected result | Result | Tester / date | Evidence / notes |
|---|---|---|---|---|---|---|
| PRV-1 | Notice content | Read the monitoring notice as a student. | The notice explains camera/monitoring use, data captured, retention/access, and the acknowledgement requirement. It is approved for staging by the responsible authority. | Not tested | | |
| PRV-2 | Notice acknowledgement evidence | Acknowledge the notice, then inspect the staging database record. | An acknowledgement row exists with the student, session, notice version, and timestamp. | Not tested | | |
| PRV-3 | Log review | After a full workflow, inspect backend and proxy logs. | No passwords, tokens, raw camera frames, or student answers appear in the logs. | Not tested | | |
| PRV-4 | Student-facing response | Inspect student attempt and result API responses. | Worker internals and other students' data are not exposed. | Not tested | | |
| PRV-5 | Camera/monitoring disclosure | Deny camera permission, then allow it. | The user is told why monitoring needs the camera and what happens next. | Not tested | | |
| PRV-6 | Synthetic data check | Inspect staging users, exams, and results. | Only synthetic accounts and data exist. No real student data. | Not tested | | |

### G. Operational acceptance

| ID | Scenario | Steps | Expected result | Result | Tester / date | Evidence / notes |
|---|---|---|---|---|---|---|
| OPS-1 | Single process | Check the running backend process list and environment. | Exactly one backend process. No `--workers`, no Gunicorn pool, no replicas. One watchdog and one auto-finish loop. | Not tested | | |
| OPS-2 | Health endpoint | Request `GET /api/v1/health` through the proxy. | HTTP 200 with `{"status":"ok","application":"KIT Exam"}`. Note: this endpoint does not check the database. | Not tested | | |
| OPS-3 | TLS and proxy hardening | Request `/docs`, `/redoc`, `/openapi.json`, an oversized frame upload, and a normal API request through HTTPS. | Docs return 404. Oversized upload returns 413 (`payload_too_large` from backend when below proxy limit). Normal requests work. HTTP redirects to HTTPS or is disabled. | Not tested | | |
| OPS-4 | Restart recovery | Start a session/monitoring session, restart the backend, then check the session state. | Stale monitoring sessions move to `disconnected`. No duplicate workers. Service recovers. | Not tested | | |
| OPS-5 | Clean shutdown | Stop the backend normally. | Worker shutdown succeeds. No confirmed failures on a normal stop. | Not tested | | |
| OPS-6 | Backup and restore | Run a staging backup. Restore it into a separate staging restore database. | Restore completes. `alembic current` reports `k1f2g3h4i5j6 (head)`. Essential record counts match. Foreign-key violations are 0. The app connects and reads the restored database. | Not tested | | |
| OPS-7 | Log destination and recovery | Check where backend, frontend, and proxy logs go and who can access them. | Logs are retained and readable by the operations owner. Recovery steps are documented and known. | Not tested | | |
| OPS-8 | Automatic session finish | Confirm `AUTO_FINISH_EXPIRED_SESSIONS` setting and observe an expired session. | Behaviour matches the agreed staging setting. No unexpected session state change occurs during manual acceptance. | Not tested | | |

### H. Accessibility summary

Run the detailed checks in `docs/staging-accessibility-manual-test.md`. Record
the summary here.

| Area | Result | Tester / date | Notes |
|---|---|---|---|
| Keyboard-only navigation | Not tested | | |
| Focus management (dialogs, drawers, focus ring) | Not tested | | |
| Screen-reader workflow (record AT and browser) | Not tested | | |
| Form error announcements | Not tested | | |
| Monitoring status announcements | Not tested | | |
| Tables and controls | Not tested | | |

### I. Bulk question import

| ID | Scenario | Steps | Expected result | Result | Tester / date | Evidence / notes |
|---|---|---|---|---|---|---|
| IMP-1 | Upload valid CSV | As administrator, open a draft exam's questions, choose Upload questions, select a valid CSV file, and import. | All rows are imported in order. Success message shows the count. Questions and options appear. | Not tested | | |
| IMP-2 | Upload valid JSON | Select a valid JSON file (list or object with `questions`) and import. | All questions are imported with correct types, marks, options, and answers. | Not tested | | |
| IMP-3 | Import pasted text | Paste CSV or JSON into the textarea and import. | Import succeeds and questions appear. | Not tested | | |
| IMP-4 | Invalid row error | Import a file with one invalid row (for example, a correct option number out of range). | A useful error message names the row and the problem. No questions are added. | Not tested | | |
| IMP-5 | Failed import atomicity | After a failed import, open the question list. | No partial questions were created. | Not tested | | |
| IMP-6 | Answer keys correct | Open the correct-answer view for an imported question of each type. | Correct options, accepted text answers, and manual-grading flag match the file. | Not tested | | |
| IMP-7 | Edit and reorder | Edit an imported question's prompt/marks and reorder questions. | Changes persist after refresh. | Not tested | | |
| IMP-8 | Student privacy | Sign in as a student and open the attempt. Inspect the question API response. | Correct answers are not present in the student-facing response. | Not tested | | |
| IMP-9 | Published exam rejects import | Publish the exam, then try to import. | Import is rejected with a conflict. No questions are added. | Not tested | | |

## 4. Evidence index

List evidence files, links, or storage locations. Do not store passwords,
tokens, or full connection strings.

| Evidence ID | Scenario ID | Description | Location | Date |
|---|---|---|---|---|
| | | | | |

## 5. Defects found during acceptance

| Defect ID | Scenario ID | Severity (Blocker / Major / Minor) | Description | Owner | Status | Retest result |
|---|---|---|---|---|---|---|
| | | | | | | |

Any unresolved Blocker or Major defect in security, privacy, data integrity, or
a core workflow blocks acceptance.

## 6. Final human acceptance sign-off

This section is signed only by the human acceptance lead after reviewing all
scenarios and evidence.

| Question | Answer |
|---|---|
| Were all mandatory scenarios tested? | No / Yes |
| Were any Blocker or Major defects left open? | |
| Is the staging environment accepted for a controlled human trial? | |
| Any conditions or restrictions? | |

| Name | Role | Signature or recorded approval reference | Date |
|---|---|---|---|
| | Acceptance lead | | |

No section of this document is proof of acceptance until a human fills it in.
