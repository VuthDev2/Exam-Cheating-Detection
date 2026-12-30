# Staging Accessibility Manual Test

Date: 2026-12-27
Repository: `/Users/macos/Desktop/Exam-cheating-detection`
Purpose: human accessibility verification on the staging deployment after EX-8.

EX-8 ran automated axe checks and a scripted keyboard-only Chromium pass. EX-8
did not run a human keyboard pass or a screen-reader pass. This document covers
the human checks that remain. It does not claim those checks have passed.

Rule: record **Pass**, **Fail**, or **Not tested** only after performing the
step. Record the assistive technology and browser for every check. Do not mark
screen-reader checks from DOM inspection or axe results.

## 1. Test setup

Record these values before testing.

| Field | Value |
|---|---|
| Staging URL (HTTPS) | |
| Commit / build tested | |
| Operating system and version | |
| Browser and version | |
| Assistive technology and version (screen-reader tests) | |
| Keyboard layout | |
| Screen size / zoom (100%, 200%) | |
| Tester name | |
| Date | |

Recommended assistive technology and browser pairs (record which one is used):

- macOS: VoiceOver with Safari, and VoiceOver with Chrome.
- Windows: NVDA with Firefox or Chrome; JAWS with Chrome if available.
- Linux: Orca with Firefox if available.

Minimum test accounts: one administrator, one supervisor, two students. Use
synthetic staging accounts and data only.

## 2. Pages and states in scope

Check each page in its loaded state and, where relevant, its loading, empty,
error, and dialog states.

- Login page (`/login`)
- Administrator dashboard, users list, exams list, exam detail, question editor
  dialog, exam session detail, manual grading, result finalization
- Supervisor dashboard, sessions, monitoring, event review
- Student dashboard, exams list, session detail (monitoring notice, camera and
  monitoring controls, readiness states), exam attempt (questions, options,
  autosave status, expiry state, submitted state), progress/history, results
- Account menu and sign-out in student and staff shells

## 3. Automated evidence already available (not human acceptance)

Automated results recorded before this manual pass:

- Playwright axe suites: 11 tests passed, 0 serious/critical violations, with
  WCAG 2.0 A/AA, 2.1 A/AA, and 2.2 AA tags. All returned no violations.
- Scripted keyboard-only Chromium spec (`frontend/e2e/keyboard-accessibility.spec.ts`):
  5 tests passed, covering login, exam detail and question editor, student
  session and attempt, manual grading, and result finalization/publication.
- Frontend unit tests: 191 passed across 31 files, including accessibility
  regression tests for menu names, the attempt page heading, and landmark
  structure.

These automated results are supporting evidence only. They do not replace the
manual checks below.

## 4. Keyboard-only checks

Perform all of these with the mouse and touch input unused.

| ID | Area | Steps | Expected result | Result | Tester / date | AT / browser | Notes |
|---|---|---|---|---|---|---|---|
| K-01 | Login order | On `/login`, press Tab from the top. | Focus reaches email, password, show-password control, and Sign in in a logical order. | Not tested | | | |
| K-02 | Login error | Submit an empty or invalid login with Enter. | Error appears, is associated with the field, and focus/reading order makes sense. | Not tested | | | |
| K-03 | Skip link | From the top of an authenticated page, press Tab. | "Skip to main content" appears first. Enter moves focus to main content. | Not tested | | | |
| K-04 | Header and navigation | Tab through the header, navigation, profile/account menu, and page content. | Order is logical. The profile/account menu opens with Enter or Space and closes with Escape, returning focus to the trigger. | Not tested | | | |
| K-05 | Dashboard navigation | Use Tab and Enter to open each main navigation item. | Every destination is reachable. Current page is identifiable without color alone. | Not tested | | | |
| K-06 | Exam dialog | On exam detail, open Edit exam with Enter. Tab inside the dialog. | Focus enters the dialog. Tab stays inside while open. Escape closes it and returns focus to Edit. | Not tested | | | |
| K-07 | Question dialog | Open Add question. Use Tab, Space, Enter, and arrow keys on Question type. | All fields and controls are operable. Escape in a select closes only the list. Creating a question returns focus to Add question. | Not tested | | | |
| K-08 | Option editor | Edit an option inline with Enter. Save, then cancel on a second edit. | Focus moves to the edit input. Focus returns to the option's Edit button after Save or Cancel. | Not tested | | | |
| K-09 | Date/time inputs | Tab to Scheduled start in the Edit exam dialog. | A visible focus ring appears on the date/time input. | Not tested | | | |
| K-10 | Table controls | On a table page, Tab to filters, sorting controls, and rows. Activate with Enter or Space. | Controls are reachable and operable. Filter and sort state is present. | Not tested | | | |
| K-11 | Attempt answers | On the attempt page, use arrow keys in radio groups and Space in checkboxes. Type in text answers. Tab away. | Selection and text entry work. Autosave status is updated. | Not tested | | | |
| K-12 | Submit dialog | Activate Submit exam. Tab inside the confirmation dialog. Escape once; reopen and confirm with Enter. | Focus enters the dialog and stays inside. Escape cancels and restores focus. Enter confirms. Receipt is shown. | Not tested | | | |
| K-13 | Post-submit state | After submission, press Tab through the attempt page. | Disabled controls are skipped. Read-only state is clear. No focus lands on an unusable control. | Not tested | | | |
| K-14 | Grading form | On manual grading, activate filters with Space, select a question, enter invalid marks, then open the overwrite dialog. | Filter state is exposed. Error is shown. Dialog focus is contained; Escape returns focus to Save grade. | Not tested | | | |
| K-15 | Finalize/publish | On result finalization, select a pending result, finalize with Enter, and open/cancel the Publish dialog. | Actions work. Focus is contained in the dialog and returns to the trigger after close. | Not tested | | | |
| K-16 | Keyboard trap scan | Visit every page in section 2 and Tab through all controls. | No keyboard trap occurs on any page, dialog, drawer, menu, or monitoring panel. | Not tested | | | |
| K-17 | Focus visibility | Tab through login, dashboards, tables, dialogs, forms, and monitoring controls. | Every focused control shows a visible focus indicator. | Not tested | | | |
| K-18 | Zoom and reflow | Set browser zoom to 200% (or 320 CSS px width) on key pages. | Content remains readable and operable without loss of focus or controls. | Not tested | | | |

## 5. Screen-reader checks

Use a real screen reader with speech output. Record the product and version.
Perform the main workflows end to end, not isolated page loads.

| ID | Area | Steps | Expected result | Result | Tester / date | AT / browser | Notes |
|---|---|---|---|---|---|---|---|
| SR-01 | Page titles | Navigate to login, dashboard, exam detail, attempt, grading, results. | Each page announces a useful title. | Not tested | | | |
| SR-02 | Login form | Move through the login form with the screen reader. Submit invalid input. | Labels, control roles, and error message are announced. Show-password control has a clear name. | Not tested | | | |
| SR-03 | Landmarks and headings | Browse the administrator and student dashboards by headings and landmarks. | Banner/navigation/main landmarks are announced. Page has one level-one heading. Heading order is sensible. | Not tested | | | |
| SR-04 | Profile and account menus | Open the profile menu (administrator) and account menu (student). | Button announces its name, role/email, and expanded state. Menu items are announced. Escape returns focus. | Not tested | | | |
| SR-05 | Dialogs | Open Edit exam, Add question, Submit exam, and Publish result dialogs. | Dialog name and role are announced. Background content is not reachable while open. Focus moves in and returns to the trigger on close. | Not tested | | | |
| SR-06 | Tables | Browse users, exams, sessions, results, and review tables. | Column headers and cells are associated and announced. Sort/filter state is announced. | Not tested | | | |
| SR-07 | Question editor | Add a question and set options and correct answers. | Question type, required state, option fields, and actions are announced with their state. | Not tested | | | |
| SR-08 | Monitoring notice | On student session detail, read the monitoring notice and tick the acknowledgement. | Notice heading/text and checkbox label are announced. Acknowledgement state change is perceivable. | Not tested | | | |
| SR-09 | Student monitoring status | Start monitoring and observe status changes (connecting, calibrating, monitoring, disconnected, failed, ended) and camera permission denial. | Status changes are announced without relying on color. Failure and recovery messages are announced. Announcements are not excessive. | Not tested | | | |
| SR-10 | Attempt questions | On the attempt page, move through question prompts, help text, options, and text fields. | Each question and its answer controls are announced together. Selected state is announced. | Not tested | | | |
| SR-11 | Autosave status | Change an answer and listen for the save status change ("Saved", "Not saved yet", "Save failed"). | Status change is announced through a live region. Failure includes the retry action. | Not tested | | | |
| SR-12 | Submission and expiry | Submit the attempt. In a short session, wait for expiry and try to save. | Receipt is announced. Expiry message is announced and the locked state is clear. | Not tested | | | |
| SR-13 | Grading errors | Enter invalid marks on manual grading. | Error is announced (alert) and the field is marked invalid. | Not tested | | | |
| SR-14 | Results | As a student, open the results list and result detail. | Published status, score, and feedback are announced. Unpublished results are absent. | Not tested | | | |
| SR-15 | Error/empty states | Open an empty list or a not-found page if reachable. | Message is announced clearly and does not rely on color alone. | Not tested | | | |

## 6. Other accessibility checks

| ID | Area | Steps | Expected result | Result | Tester / date | Notes |
|---|---|---|---|---|---|---|
| O-01 | Color independence | Review status badges, monitoring status, errors, and warnings. | Meaning is carried by text or icon, not color alone. | Not tested | | |
| O-02 | Contrast spot check | Check text and status badges in normal and error states. | Text meets WCAG AA contrast (4.5:1 for normal text). | Not tested | | |
| O-03 | Touch targets | On a touch device or narrow viewport, activate primary actions and table controls. | Targets are large enough and not overlapping. | Not tested | | |
| O-04 | Dark/light theme (if both exist) | Repeat focus visibility check in each theme. | Focus remains visible in every supported theme. | Not tested | | |
| O-05 | Real device | If mobile use is in scope, repeat the student workflow on a real phone. | Main workflow is usable. Record device and browser. | Not tested | | |

## 7. Defects and retest

| Defect ID | Related check | Severity (Blocker / Major / Minor) | Description | Owner | Status | Retest result |
|---|---|---|---|---|---|---|
| | | | | | | |

An accessibility defect that blocks a core workflow is a blocker for human
acceptance.

## 8. Sign-off

| Question | Answer |
|---|---|
| Were all mandatory keyboard checks performed by a human? | No / Yes |
| Was a real screen reader used with speech output? | No / Yes |
| Record assistive technology and browser versions | |
| Were any blocker or major accessibility defects left open? | |
| Accessibility accepted for staging trial? | |

| Name | Role | Signature or recorded approval reference | Date |
|---|---|---|---|
| | Accessibility tester | | |
| | Acceptance lead | | |
