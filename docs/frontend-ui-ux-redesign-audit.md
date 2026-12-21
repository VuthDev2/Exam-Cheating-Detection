# Phase 1 — Frontend UI/UX Audit and Redesign Plan

Project: Exam Monitoring Platform
Repository: `/Users/macos/Desktop/Exam-Cheating-Detection`
Frontend: `frontend/`
Audit date: 2026-12-21
Scope: read-only inspection. No source, config, dependency or backend changes.

---

## 1. Existing frontend architecture

### 1.1 Stack (from `frontend/package.json`)

| Area | Current choice |
|---|---|
| Framework | Next.js `16.5.2`, App Router, React `19.3.1` |
| Language | TypeScript `5.9.3` |
| Styling | Tailwind CSS `3.4.19`, custom tokens in `tailwind.config.ts` |
| UI primitives | Radix UI (`dialog`, `dropdown-menu`, `select`, `tooltip`, `label`, `avatar`, `slot`), `class-variance-authority`, `tailwind-merge`, `clsx` |
| Icons | `lucide-react` (single icon family, outline style) |
| Font | Inter via `next/font/google` (`--font-inter`), already configured in `src/app/layout.tsx` |
| Server state | TanStack React Query v5, client `src/lib/api/client.ts` |
| Forms | `react-hook-form` + `zod` + `@hookform/resolvers` |
| Toasts | `sonner` (`richColors`, bottom-right) |
| Tables | TanStack Table v8 inside `src/components/data-table/data-table.tsx` |
| Tests | Vitest + Testing Library (19 test files), Playwright E2E (6 specs) |

### 1.2 Routing structure

There are no Next.js route groups. Routes are organised by role segment:

```
src/app/
  layout.tsx              root layout: Inter, Providers, metadata "KIT Exam"
  providers.tsx           QueryClient + AuthProvider + Sonner Toaster
  globals.css             base styles, focus ring, scrollbars, transitions
  page.tsx                redirect("/login")
  not-found.tsx           404 page
  unauthorized/page.tsx   role / no-access screen
  login/page.tsx          split-screen sign-in page
  forgot-password/page.tsx info-only password reset page
  admin/
    layout.tsx            RoleGuard[administrator] -> AdminLayout -> AppShell
    ...
  supervisor/
    layout.tsx            RoleGuard[supervisor] -> SupervisorLayout -> AppShell
    ...
  student/
    layout.tsx            RoleGuard[student] -> StudentLayout -> AppShell
    ...
```

Route protection: `src/features/auth/role-guard.tsx` is a client guard. It reads `useAuth()`, redirects unauthenticated users to `/login` (or `/login?reason=expired`) and wrong-role users to their own role home. While it resolves, it renders `LoadingState` without the app shell.

Navigation: one shared `AppShell` (`src/components/layout/app-shell.tsx`) with three thin role wrappers: `admin-layout.tsx`, `supervisor-layout.tsx`, `student-layout.tsx`.

### 1.3 Important finding: the target visual language is partially in place

`tailwind.config.ts` already defines the requested palette:

- `primary #2563EB`, `primary.hover #1D4ED8`, `background #F8FAFC`, `surface #FFFFFF`, `sidebar #101828`, `foreground #101828`, `secondary #667085`, `border #E4E7EC`, `success #16A34A`, `warning #D97706`, `danger #DC2626`.
- Radii are normalised (`sm 6`, `md 8`, `lg 10`, `xl 12`, `2xl 16`).
- Shadows are restrained (`subtle`, `card`, `pop`, `focus`).
- Inter is the app font; `globals.css` disables heavy decoration.

So the redesign is **not a greenfield restyle**. The main work is to:

1. Finish migrating raw Tailwind palette classes (`slate-*`, `blue-*`, `red-*`, `amber-*`, `green-*`, `white/10`) to semantic tokens.
2. Remove duplicated screens and ad-hoc markup.
3. Reduce visual noise (alerts, cards, micro-labels) and improve role-specific flows.

---

## 2. Complete route inventory

Discovered from `src/app/**/page.tsx`. Actual count:

- **32 `page.tsx` route files** + **1 `not-found.tsx`** = **33 routed pages/screens**.
- **4 layouts** (root + admin + supervisor + student).
- **5 supervisor alias routes** are pure redirects, no UI.
- **2 pages use query params as UI state**: `/admin/monitoring`, `/supervisor/monitoring`, `/admin/events`, `/supervisor/reviews`, `/supervisor/users/[userId]`.
- **No route groups** are used.

Legend for "Decision": Redesign = restructure visual hierarchy and layout while keeping logic; Refactor = mostly styling/token cleanup and shared-primitive extraction; Retain = keep layout, minor polish.

### 2.1 Public / auth / system pages

| # | Route | Role | Purpose | Current layout | Main components | Visual problems | Responsive problems | Missing / unclear interactions | Decision |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `/` (`page.tsx`) | Public | Redirect to `/login` | none | — | — | — | No session-aware redirect (always to login even if signed in) | Retain |
| 2 | `/login` | Public | Sign in | 2-column split: dark brand panel (`bg-sidebar`) + form card | `LoginForm`, `Input`, `Label`, `Button`, `FormError` | Brand panel uses raw `blue-300`/`slate-400`; left panel is marketing copy ("Separate workspaces…") that is decorative; manual indent/formatting in email input block; headings duplicated for mobile and desktop | Brand panel hidden below `lg`; form centred; generally good | "Forgot password?" leads to a dead-end info page; no session-expired banner query handling visible beyond auth status | Refactor |
| 3 | `/forgot-password` | Public | Explain password reset is unavailable | Centred card | card, `Link` | Uses `rounded-2xl` and decorative 48px icon tile; inconsistent with `rounded-lg` used elsewhere; `slate-*` raw classes | Fine | Dead end; only "Back to sign in" | Redesign (small) |
| 4 | `/not-found` (404) | Public | Unknown route | Centred card | `Link`, `FileQuestion` icon | Same `rounded-2xl` + large icon tile as #3; "Return to home" goes to `/` → `/login` even for signed-in users | Fine | No role-aware return link | Redesign (small) |
| 5 | `/unauthorized` | Public | Unsupported role / no access | Centred card | `Button`, `ShieldAlert` | Same `rounded-2xl` pattern; red icon tile | Fine | Only sign out | Redesign (small) |

### 2.2 Administrator pages (10)

| # | Route | Purpose | Current layout | Main components | Visual problems | Responsive problems | Missing / unclear interactions | Decision |
|---|---|---|---|---|---|---|---|---|
| 6 | `/admin/dashboard` | Overview: users, published/draft exams, sessions | `PageHeader` → 4 `MetricCard` → 4 "Quick actions" link cards → info `AlertMessage` → `RecentSessions` + `RecentExams` cards | `AdminDashboard`, `MetricCard`, `RecentExams`, `RecentSessions`, `AlertMessage` | 4 metric cards + 4 shortcut cards + 2 list cards = 10 card surfaces; shortcut cards duplicate sidebar nav; big info alert ("Operational totals are shown…") is implementation-note copy, not user value | Metrics 2-col, shortcuts 2-col, lists stack | Dashboard counts capped at 200 users; no clear link from metric to filtered list; redundant shortcuts | Redesign |
| 7 | `/admin/users` | List, filter, create users | `PageHeader` → `Card` with `TableToolbar` (role, status filters) → `DataTable` | `UsersManagement`, `DataTable`, `TableToolbar`, `FilterGroup`, `Select`, `UserFormDialog` | Two labelled `Select` fields above an otherwise empty toolbar; columns hide aggressively; no row count; role filter label + status filter label stack inconsistently | Columns hidden at `sm/xl/2xl`; email hidden below `xl`; `min-w-max` table causes horizontal scroll; pagination has no total | No search (API does not support it — do not fake); `pageCount` derived from `hasNext` so "Next" appears same as page+1; no "clear filters" control | Refactor |
| 8 | `/admin/users/[userId]` | User detail + edit/activate/deactivate/delete | Back button → `PageHeader` with 3 actions → 2-column cards + `ConfirmDialog`s | `UserDetail`, `DetailList`, `StatusBadge`, `AlertMessage`, `UserFormDialog`, `ConfirmDialog` | Back button is its own row above breadcrumbs/title; 3 header actions include destructive Delete at same weight as Edit; status card is mostly explanatory copy; action alert plus toast duplicates errors | Grid stacks at `xl`; actions wrap | No password reset (not supported); no unsaved-changes warning in dialog | Redesign |
| 9 | `/admin/exams` | List, filter, create exams | Same table pattern | `ExamsManagement`, `DataTable`, `ExamFormDialog` | Same single-filter toolbar pattern; table title link max-widths hard-coded in px; "Duration" raw minutes | Columns hidden at `lg/xl/2xl`; horizontal scroll | No search; no bulk actions | Refactor |
| 10 | `/admin/exams/[examId]` | Exam detail, lifecycle (publish/archive/delete), related sessions | Back → header with 4 actions → 2 cards → sessions list card → 3 dialogs | `ExamDetail`, `DetailList`, `AlertMessage`, `ExamFormDialog`, `ConfirmDialog` | 4 header buttons (Edit, Publish, Archive, Delete) all same secondary/danger weight; lifecycle guidance card repeats alert text; duplicate "archived" alert above grid; `AlertMessage` colors are raw Tailwind | Cards stack at `xl`; header actions wrap heavily | Publish/Archive/Delete confirmation copy is good; no link from status badge | Redesign |
| 11 | `/admin/exam-sessions` | List, filter, create sessions | Same table pattern | `SessionsManagement`, `DataTable`, `ExamSessionFormDialog` | Exam filter + status filter stacked as two labelled controls without a visible "filters" grouping; session link is mono short id | Columns hidden at `lg/xl/1440`; horizontal scroll | No search; pagination same as users/exams | Refactor |
| 12 | `/admin/exam-sessions/[sessionId]` | Session overview, lifecycle, participants, monitoring | Back → header with up to 5 actions → `SessionOverview` (2 cards) → `SessionParticipants` card → `SessionMonitoringRecords` card | `ExamSessionDetail`, `SessionOverview`, `SessionParticipants`, `SessionMonitoringRecords`, `ExamSessionFormDialog`, `ConfirmDialog` | Up to 5 same-weight header buttons; page contains 4+ cards; duplicate near-identical supervisor screen; `SessionOverview` uses `DetailList` while `SessionParticipants` uses table inside `CardContent px-0` | Header actions wrap; participants table collapses to two icon buttons; nested tables inside card content | Add participant search filters only loaded clientside (documented in dialog); no quick link to monitoring detail from overview | Redesign |
| 13 | `/admin/monitoring` (optional `?exam_session_id=`) | Pick exam session, list monitoring sessions | Header + Refresh → warning alert → `Card` with `FilterGroup` Select + `EmptyState` or `DataTable` | `MonitoringOverview`, `DataTable`, `AlertMessage`, `FilterGroup` | Top alert explains backend limitations ("no WebSocket") — technical copy dominates; table lives inside `CardContent` causing double padding and misaligned header; selected exam session echoed twice (in select and "Selected:" line); `worker` column packs badge + mono state | `DataTable` inside padded card + `min-w-max` scroll; filter full width | No search; selection not in URL (no shareable link); no deep link from session list except query param | Redesign |
| 14 | `/admin/monitoring/[monitoringSessionId]` | Monitoring session detail: lifecycle, worker state, events | Back → header (Refresh, Stop) → warning alert → 2 cards (raw `<dl>` fields) → event list card | `MonitoringDetail`, `StatusBadge`, `DetailList`-like raw markup, `ConfirmDialog`, `AlertMessage` | Raw `<dl>` markup duplicates `DetailList` with `text-sm` labels (vs `text-xs` in `DetailList`); alert says "no camera stream"; long technical wording; Stop session is a red button promoted in header | Cards stack at `xl` | No link to event review when `exam_session_id` missing? It builds fallback `/admin/events?monitoring_session_id=…`; no auto-refresh | Redesign |
| 15 | `/admin/events` (query params) | Event review list (read-only) | Header + Refresh → alert → filters in card (exam session, monitoring session, event type) → context card → event table → `EventDetailDialog` | `EventReview`, `DataTable`, `EventDetailDialog`, `StatusBadge`, `AlertMessage` | Two-step selection (exam session → monitoring session) without a combined context header; duplicate logic with supervisor review; event type shown as neutral badge (looks like status); "Not reviewed" badge styled like a status | Table hides most columns until `2xl`; only event type / observation / actions remain on small screens; horizontal scroll | No "next unreviewed event"; read-only by design; refresh only | Redesign |

### 2.3 Supervisor pages (13 files; 8 real screens, 5 redirect aliases)

| # | Route | Purpose | Current layout | Main components | Visual problems | Responsive problems | Missing / unclear interactions | Decision |
|---|---|---|---|---|---|---|---|---|
| 16 | `/supervisor/dashboard` | Overview of assigned sessions + quick access | Header + Refresh → 4 `MetricCard` → 2-column: recent sessions card + (quick access card + alert) | `SupervisorDashboard`, `MetricCard`, `Card`, `StatusBadge`, `AlertMessage` | 3 quick-access link cards duplicate sidebar; info alert about "Monitoring is grouped by exam session" is implementation wording; 4 metrics rely on client filtering of up to 100 sessions | 2-col at `xl` only; list rows wrap | No direct link to "reviews awaiting decision"; counts not scoped to assignments if API returns all | Redesign |
| 17 | `/supervisor/exams` (alias: `sessions`) | Assigned exam sessions list | Same `DataTable` pattern as admin sessions | `SupervisorSessions`, `DataTable` | Page title "Assigned exam sessions" vs nav label "Assigned exams" vs breadcrumb "Assigned exams"; no create action (correct) | Same column hiding / scroll | No search; same pagination limitation | Refactor |
| 18 | `/supervisor/exams/[sessionId]` (alias: `/supervisor/exam-sessions/[sessionId]`, `/supervisor/sessions/[sessionId]`) | Supervised session detail + lifecycle + participants + monitoring | Near-identical copy of admin session detail (276 lines) | `SupervisorExamSessionDetail`, `SessionOverview`, `SessionParticipants(context="supervisor")`, `SessionMonitoringRecords(reviewBasePath)` | Duplicate source of truth with admin screen; same 5-button header; breadcrumb for alias resolves to `/supervisor/exams/...` (good) | Same as #12 | Same as #12 | Refactor (share component) |
| 19 | `/supervisor/monitoring` | Monitoring overview scoped to supervisor | Copy of admin monitoring overview | `SupervisorMonitoringOverview` | Same as #13; duplicate source | Same as #13 | Same as #13 | Refactor (share component) |
| 20 | `/supervisor/monitoring/[monitoringSessionId]` | Monitoring detail scoped to supervisor | Copy of admin monitoring detail (529 lines) | `SupervisorMonitoringDetail` | Same as #14; duplicate; links to `/supervisor/reviews` | Same as #14 | Same as #14 | Refactor (share component) |
| 21 | `/supervisor/reviews` (alias: `events`) | Human review of events: view + submit decision (`no_issue`, `needs_attention`, `inconclusive`) + notes | Header → filters → context card → event table → detail dialog / review dialog / confirm dialog | `SupervisorEventReview` (868 lines), `EventDetailDialog`, `ConfirmDialog` | Largest file in the app; two-step selection; event type pill and "Not reviewed" badge use the same neutral style as statuses; review dialog mixes decision radio-ish hints + textarea + confirm dialog; event table only shows most columns at `2xl` | Table collapses to 3 columns on mobile; row action buttons stack vertically on `<lg` | No keyboard-first review flow; no indication of which events already reviewed in the selector; no filter by review state | Redesign |
| 22 | `/supervisor/history` | Review history (client-side aggregation) | Alert about scope → `Card` with `CardHeader` filter → `DataTable` | `SupervisorHistory`, `DataTable`, `AlertMessage` | Big scope warning alert; client-side N+1 fetch loop (100 sessions × monitoring × reviews) with no progress indicator; header filter spacing inconsistent with toolbar pattern | Columns hidden at `lg/xl/2xl` | No date filter; no per-event link; no loading progress beyond spinner | Redesign |
| 23 | `/supervisor/users/[userId]` (needs `?exam_session_id=`) | Session-scoped student detail for supervisor | Empty state if no session → header → info alert → 2 cards → monitoring list card | `SupervisorStudentDetail`, `DetailList`, `StatusBadge`, `AlertMessage`, `EmptyState` | Page is only meaningful with query param; info alert explains data scoping; "Student details" title even when empty state | Cards stack at `xl` | Without query param, dead end; no way to pick exam session on this page | Refactor |
| 24–28 | `/supervisor/exam-sessions`, `/supervisor/exam-sessions/[sessionId]`, `/supervisor/sessions`, `/supervisor/sessions/[sessionId]`, `/supervisor/events` | Redirect aliases to canonical supervisor routes, preserving query string | none (server `redirect()`) | — | — | — | Keep aliases during and after redesign | Retain |

### 2.4 Student pages (5)

| # | Route | Purpose | Current layout | Main components | Visual problems | Responsive problems | Missing / unclear interactions | Decision |
|---|---|---|---|---|---|---|---|---|
| 29 | `/student/dashboard` | Next step, session list, monitoring status, "Before you start" steps | Header + Refresh → "Your next step" card → 3 `MetricCard` → 2-column (my sessions list card + monitoring status card + Before you start card) | `StudentDashboard` (397 lines), `DateTile`, `MetricCard`, `StatusBadge`, `AlertMessage` | Very dense for a student: metrics ("Monitoring sessions"), raw backend terms ("Worker availability", "Worker state", "calibration", `worker_state` mono string), "Frames are processed by the monitoring worker… not a live video view"; next-step card competes with metrics; two session lists exist here and on `/student/exams` with different designs | Lists stack; DateTile fixed 44px; monitoring `dl` 2-col might squeeze on 320px | No direct "join" CTA distinction beyond "Open session"; no guidance when camera permission is denied until detail page | Redesign |
| 30 | `/student/exams` | My assigned exam sessions | Header → count line → vertical card list with DateTile | `StudentSessions` (139 lines), `DateTile`, `Card` | Count line uses "·" separator and casual copy; "View details" vs "Open session" labels differ from dashboard ("View"/"Open"); raw full session ID shown in mono under every card | Single column, good on mobile; card per row can be long | No sort/filter; no distinction of finished sessions beyond badge | Redesign |
| 31 | `/student/exams/[id]` | Session detail: schedule, join, submit, monitoring consent, camera capture, monitoring status | Back → header + status badge → alert if terminal → 2-col: details + monitoring card (dark video box, notice checkbox, start/stop, observations) + final action card | `StudentSessionDetail` (708 lines), raw `<dl>`, `StatusBadge`, `AlertMessage`, `ConfirmDialog` | Mixes `DetailList`-style and custom `<dl>` with different label sizes; dark video panel only element of its kind; exposes `worker_state`, "calibration" internals; consent checkbox + start/stop + submit packed in one scroll; long helper paragraphs; `lastObservations` dumped as raw object summary | Stacked columns on mobile; buttons wrap; video aspect box fine | No explicit step indicator for consent → start monitoring → submit; no camera permission troubleshooting text beyond error string; stop camera on unmount | Redesign |
| 32 | `/student/history` | Assigned sessions + saved monitoring records | Header → two cards in sequence, each list | `StudentHistory` (194 lines), `StatusBadge`, `EmptyState` | Duplicates dashboard lists; student sees calibration/worker availability/worker state jargon again; "Monitoring session" copy | List rows stack; `dl` flex gap may wrap poorly | No pagination UI for monitoring records (shows first page only + note) | Redesign |
| 33 | `/student/profile` | Read-only account info | Header → 2 cards (identity + access explanation) | `StudentProfile`, `DetailList`, `AlertMessage` | Alert explains what is not editable; fine overall; raw `slate` colors inherited | Grid stacks at `xl` | No edit (by design) | Retain |

Route totals: **33 screens** (32 pages + 404). Of these **5 are redirects**, **2 are read-only info/auth-adjacent** (`forgot-password`, `unauthorized`), and **26 are functional application screens**.

---

## 3. Component inventory

### 3.1 UI primitives (`src/components/ui/`) — all present

| Component | State | Notes |
|---|---|---|
| `button.tsx` | Variants: `primary`, `secondary`, `ghost`, `danger`, `link`; sizes `sm` 36px / `md` 40px / `lg` 44px / `icon` 40px | Some buttons use `sm` for page-header actions and icon+label; heights do not match 42px inputs |
| `input.tsx` | `h-[42px]`, tokens + raw `slate-50`, `muted/80` | Login overrides to `h-11` (44px) |
| `textarea.tsx` | `min-h-24`, same style base | Good |
| `select.tsx` | Radix select; trigger `h-[42px]` | One line in `SelectItem` has odd indentation but valid |
| `label.tsx` | `text-slate-700` raw, `RequiredMark` | Fine |
| `card.tsx` | `rounded-lg border bg-surface shadow-card`; header/footer borders | Used everywhere, including inside other cards (nested cards) |
| `badge.tsx` | Five variants: default/success/warning/danger/primary | Default is slate pill |
| `status-badge.tsx` | Maps tone → badge variant + dot; `rounded-md` override | Good primitive; role badges pass `dot={false}` and reuse generic tones |
| `page-header.tsx` | Title `text-2xl sm:text-[26px]`, optional description and actions | No back-button or breadcrumb slot |
| `detail-list.tsx` | `dl` 2-col `sm:grid-cols-2`, label `text-xs`, value `text-sm` + `mono` and `wide` | Not used in monitoring detail or student session detail |
| `pagination.tsx` | Previous/Next + "Page X of Y" | Hidden if `pageCount <= 1`; no total rows |
| `breadcrumbs.tsx` | Auto path-based, hides middle items on mobile | Labels come from heuristics in `AppShell` |
| `dialog.tsx` | Radix wrapper, focus return to trigger workaround, close X, `rounded-lg`, `shadow-pop` | Good |
| `dropdown-menu.tsx`, `tooltip.tsx`, `avatar.tsx`, `table.tsx` | Light wrappers | `Table` root wraps in `overflow-x-auto` and forces `min-w-max` |

### 3.2 Feedback and data components

| Component | State / issue |
|---|---|
| `feedback/alert-message.tsx` | Uses raw palette (`blue-200/50`, `amber-200/50`, `red-*`, `green-*`) instead of semantic `primary/warning/danger/success` tokens. Heavy use on most pages, often for backend limitations. |
| `feedback/confirm-dialog.tsx` | Good. No inline error slot; failures show only in toast/page alert. |
| `feedback/empty-state.tsx`, `error-state.tsx`, `loading-state.tsx` | Consistent. Loading is a centred spinner (metric card has its own skeleton pulse). |
| `data-table/data-table.tsx` | Single generic table with loading/error/empty/pagination; no sorting, no row selection, no sticky header, no density option. Always `min-w-max`. |
| `data-table/table-toolbar.tsx` | `TableToolbar` + `FilterGroup`; `FilterGroup` label is `text-xs`, Select height 42px. |

### 3.3 Layout components

| Component | Issue |
|---|---|
| `app-shell.tsx` (508 lines) | Combines sidebar, role identity block, workspace label, breadcrumb label heuristics, mobile drawer, header, profile dropdown, collapse, logout, skip link. Sidebar active state `pathname.startsWith(item.href)` — fine for detail pages. Mobile drawer lacks focus trap (Escape and autoFocus only). Collapse state not persisted. Uses many raw classes (`blue-400`, `blue-300`, `slate-400`, `slate-500`, `white/10`). |
| `admin-layout.tsx`, `supervisor-layout.tsx`, `student-layout.tsx` | Clean `navItems` arrays; role label mismatch: supervisor nav says **"Reviews"** while page title / breadcrumb say **"Event review"**; admin nav "Event review"; supervisor nav "Assigned exams" while page title says "Assigned exam sessions". |

### 3.4 Feature components (20+ modules)

| Feature | Files | Notes |
|---|---|---|
| Auth | `auth-context`, `login-form`, `role-guard` | Works; expired-session banner reads auth status. |
| Dashboard | `admin-dashboard`, `supervisor-dashboard`, `student-dashboard`, `metric-card`, `recent-exams`, `recent-sessions`, queries/format/errors | Three distinct layouts; `SESSION_TONE` map copy-pasted in 4 files (`student-dashboard`, `student-sessions`, `student-history`, `supervisor-dashboard`) plus `SESSION_TONE` const in `exam-detail`, `exam-session-detail`, etc. |
| Users | `users-management`, `user-detail`, `user-form-dialog`, schemas/constants/queries | Dialog has two separate `useForm` instances for create/edit; repeated raw form-error box markup. |
| Exams | `exams-management`, `exam-detail`, `exam-form-dialog`, constants/datetime/schemas/queries | Same pattern. |
| Exam sessions | `sessions-management`, `exam-session-detail`, `exam-session-form-dialog`, `supervisor-sessions`, `supervisor-exam-session-detail`, `student-sessions`, `student-session-detail`, `session-overview`, `session-monitoring-records` | `exam-session-detail` and `supervisor-exam-session-detail` are near-duplicates; `sessions-management` and `supervisor-sessions` are near-duplicates. |
| Participants | `session-participants`, `add-participant-dialog`, `participant-detail-dialog`, `supervisor-student-detail` | `SessionParticipants` already parameterised by `context` — good pattern to reuse elsewhere. |
| Monitoring | `monitoring-overview`, `supervisor-monitoring-overview`, `monitoring-detail`, `supervisor-monitoring-detail`, `event-review`, `supervisor-event-review`, `event-detail-dialog`, `use-participant-map`, constants/queries | Duplicate pairs; largest files (`supervisor-event-review` 868 lines). |
| Reviews/History/Profile | `supervisor-history`, `student-history`, `student-profile` | Supervisor history triggers sequential N+1 queries. |

### 3.5 Tests present

- 19 unit/component test files under `src/**/__tests__/` covering auth, navigation, dashboards, management tables, detail screens, monitoring, event review.
- 6 Playwright spec files in `frontend/e2e/`: `smoke`, `admin`, `supervisor`, `student`, `monitoring`, `environment`, plus auth fixture and global setup using backend `tests/e2e_server.py`.

---

## 4. Current UI/UX problems (cross-cutting)

### 4.1 Design consistency

1. **Token leakage.** Semantic tokens exist but many files still hard-code Tailwind palette values: `slate-50/100/400/500/700`, `blue-200/300/400`, `amber-*`, `red-*`, `green-*`, `border-slate-200`, `bg-slate-950/60`. `AlertMessage` is entirely raw color. This prevents a single visual identity and makes contrast behavior inconsistent.
2. **Radius inconsistency.** Auth/system pages use `rounded-2xl` icon tiles and cards; the rest uses `rounded-lg` cards, `rounded-md` badges, `rounded-full` badges (base `Badge` is pill, `StatusBadge` overrides to `rounded-md`). Two badge shapes coexist.
3. **Typography scale drift.** Arbitrary sizes appear throughout: `text-[10px]`, `text-[11px]`, `text-[13px]`, `text-[15px]`, `sm:text-[26px]`, `leading-[…]`. Hierarchy is mostly clear (page title 24–26 → card title 15 → body 14 → meta 12), but the one-off values make spacing and rhythm hard to maintain.
4. **Inconsistent metadata markup.** `DetailList` uses `text-xs` labels; `monitoring-detail` and `student-session-detail` hand-roll `<dl>` with `text-xs`/`text-sm` labels and different gaps. `EventReview` tables use a different row density than admin tables due to column hiding.
5. **Button hierarchy noise.** Detail screens put 3–5 `size="sm"` buttons in the page header, all secondary except a red Delete. Destructive and constructive actions have equal visual weight. Primary action lives in the form dialog footer, not in the header.
6. **Control sizing mismatch.** Inputs/selects are 42px; buttons default 40px, `sm` 36px, login inputs 44px (`h-11`). Vertical alignment in toolbars and inline forms looks uneven.
7. **Excessive "explainer" surfaces.** Nearly every admin/supervisor/monitoring page starts with a large info `AlertMessage` describing backend limitations ("Live video and real-time updates are not connected", "The backend lists monitoring sessions for one exam session at a time", "Operational totals are shown where data is available"). These are implementation notes; they dominate the top of the page and push the actual task down. The same content often appears again in card descriptions and empty-state copy.
8. **Nested/duplicated containers.** `monitoring-overview` puts a `DataTable` inside a `CardContent` with padding, so the table header does not align with the card edge; dashboard pages stack cards within cards (`MetricCard` inside sections, shortcut cards styled as cards). Some pages have 6–10 card surfaces.
9. **Status semantics.** `EventReview` uses `StatusBadge tone="neutral"` for event type (a category, not status); "Not reviewed" is shown as a neutral badge same as lifecycle statuses. Role badges reuse `StatusBadge` without dots. There is no single status-tone map: the same exam session status is mapped separately in 5+ files.
10. **Jargon in user-facing copy.** "Persisted", "worker registry state", "calibration status", "worker availability", "worker state" appear on student screens (`StudentDashboard`, `StudentHistory`, `StudentSessionDetail`) and supervisor screens. Students in particular need plain language ("Camera check", "Monitoring is on/off", "Setup required").
11. **Navigation naming drift.** Sidebar "Reviews" vs page "Event review"; sidebar "Assigned exams" vs title "Assigned exam sessions"; student nav "My exams" vs page title "My exams" (ok) but dashboard card says "My exam sessions".
12. **Breadcrumb heuristics.** `AppShell` derives breadcrumbs from path segments with `isRecordId(segment, index) => index >= 2` and a hard-coded `NON_LINK_PATHS` set. Adding or renaming a route silently changes labels.
13. **Sidebar redundancy.** Role-identity card ("Administrator / Platform administration") inside the sidebar plus workspace label under the logo plus role pill in the top bar plus role under the avatar name — the role is shown three times.
14. **Mobile drawer accessibility.** No focus trap; initial focus is the close button; background is not made inert. Escape and scroll-lock are handled. Sidebar collapse hidden on mobile (`hidden lg:block`).
15. **Error/empty/loading polish.** Loading is one centred spinner (no skeletons except `MetricCard`), empty state is fine, error state is fine but duplicated by inline form-error boxes (`rounded-md border border-danger/20…`) in 4 dialogs and login. `Pagination` lacks a row total; some lists (`StudentHistory` monitoring) show a one-line "showing N of M" note with no pager.

### 4.2 Responsive problems

1. Tables rely on `min-w-max` + hiding columns at breakpoints. Below `sm`, admin tables show only name/status/actions; on mobile the user loses schedule and identifiers. Rows become wide and require horizontal swiping inside cards.
2. `DataTable` inside padded cards (`MonitoringOverview`) adds another horizontal scroll inside a padded container.
3. Page-header action clusters wrap into multiple rows on narrow screens (session detail has 5 buttons).
4. Student monitoring record `dl` blocks use flex rows with two label/value pairs; at 320px they wrap unpredictably.
5. Dialog width uses `calc(100%-2rem)` and scrolls vertically — good. Long confirmation text and 2xl event detail dialog are usable.
6. `Breadcrumbs` hides all but the last two items below `lg` — acceptable, but combined with long titles can truncate page context.

### 4.3 Interactions that are missing or unclear

- No search fields anywhere (API does not support server-side search — do not invent).
- Admin monitoring / event review require two sequential selects (exam session → monitoring session); no combined selector with readable labels, no URL sync after selection, so refresh loses the selected exam session unless it came from the query string.
- No "clear filters" on list pages.
- No sort affordance on tables.
- No inline field-level error for `scheduled_start`/`scheduled_end` on create session when conversion fails (global form error only).
- Student flow has no step indicator for: read notice → acknowledge → start monitoring → stay in session → submit.
- Supervisor review: no "review next unreviewed event" shortcut and no visible count of pending reviews.
- `unauthorized` and `not-found` both send users to `/` → `/login` regardless of auth state.
- Sidebar collapsed state resets on reload.
- `forgot-password` is a dead end by design — it should stay honest but can be styled like the other system pages.

### 4.4 Unnecessary visual elements

- Marketing copy on the login left panel ("Separate workspaces by role", "One place for exam operations", "Human review stays human") — decorative for an institutional tool; keep a compact brand panel only.
- Dashboard "Quick actions" shortcut cards duplicate the sidebar.
- Role badge pill in the top bar duplicates sidebar and avatar meta.
- Decorative icon tiles in `not-found`, `forgot-password`, `unauthorized` at 48px.
- Inline "Selected: …" echo in monitoring overview after the select already shows the value.
- Implementation-limit alerts on nearly every screen.
- Manager dashboards show "Refresh" secondary button prominently as the only header action.

---

## 5. Role-specific improvement requirements

### 5.1 Administrator

- **Goal:** fast management of records with readable tables, clear filters, obvious next actions.
- **Required:**
  - One consistent list-page skeleton: `PageHeader` (title, short description, primary CTA) → `Card` → toolbar (filters left, count right) → table → footer pagination with total.
  - Compact row height; identifier links in a consistent style (text link with medium weight, not monospace primary); keep mono only for full IDs in details.
  - Single status-tone mapping module used by every list and detail.
  - Detail pages: stable header (back link in breadcrumb area, title + status badge, primary action then secondary actions, destructive action in an overflow menu or separated), not 4–5 equal buttons.
  - Monitoring and event review: put exam-session context + monitoring-session chooser in one compact filter bar; keep state in the URL; wrap the backend-limitation note as a small inline note, not a page banner.
  - Remove shortcut cards from the dashboard; replace with direct links from metrics and recent lists.
  - Replace "Create user/exam/session" dialogs' global error box with one shared form-error component; match input and button heights.

### 5.2 Supervisor

- **Goal:** exam oversight, session navigation, monitoring observations, understandable human review.
- **Required:**
  - Keep the "observation ≠ misconduct" framing, but state it once per screen in plain language (inline note near the review action), not as repeated banners.
  - Review workflow: event table with a distinct "Needs review / Reviewed" state; primary action "Review" on unreviewed rows; decision dialog with radio-style options + the existing hint text; a "next unreviewed event" action after submit.
  - Event type shown as plain text or neutral tag, not as a status badge.
  - Monitoring detail: replace raw `<dl>` with `DetailList`; de-emphasise worker internals behind a compact "Technical details" block.
  - Session detail: single shared implementation with admin screen (role parameter), supervisor differences limited to links (`/supervisor/reviews`) and participant context.
  - History: keep the honest scope note but make it compact; show a loading progress message during aggregation; clarify filter counts.
  - Align nav labels and page titles: "Assigned exams" ↔ "Assigned exams" (or change both to "Exam sessions").

### 5.3 Student

- **Goal:** simplicity; clear instructions; schedules; monitoring notices; camera setup; straightforward participation.
- **Required:**
  - Plain-language status words on every student screen: replace "Calibration: …" → "Camera check: Ready / Not ready"; "Worker availability: Available" → "Monitoring service: Available / Unavailable"; "Worker state: running" → "Monitoring: Active / Inactive". Keep raw values only in supervisor/admin technical views. Do not invent new backend fields — map existing fields.
  - One primary path per screen: Dashboard → "Next step" card (what to do now, one CTA) → upcoming sessions list → short "Before you start" checklist. Remove the duplicate monitoring-status card from the dashboard or reduce it to one line.
  - Session detail: explicit step indicator (1 Notice → 2 Camera check → 3 Monitoring active → 4 Submit), with the consent checkbox and start-monitoring button grouped in one clear step; camera panel in a neutral bordered surface (dark box is acceptable for video only); error states next to camera with retry.
  - History: two simple sections, plain labels, no worker internals, link to session detail.
  - Remove backend-limit copy from student pages; keep one short note that frames are processed automatically and events are reviewed by a person.
  - Consistent CTA wording: "Open session" for running sessions, "View session" otherwise.

---

## 6. Design system proposal

Keep the existing token values in `tailwind.config.ts` (they match the requested palette). Formalise usage rules and remove raw palette usage from feature code.

### 6.1 Color usage rules

| Token | Use |
|---|---|
| `bg-background` | App canvas, grouped page background |
| `bg-surface` | Cards, dialogs, popovers, header |
| `bg-sidebar` | Sidebar, tooltip, login brand panel |
| `text-foreground` | Headings, primary values |
| `text-secondary` | Descriptions, metadata, table secondary cells |
| `border-border` | Default borders; `border-border-strong` for hover |
| `primary` / `primary-hover` | Primary buttons, links, active accent, focus ring |
| `primary-soft` | Selected row, subtle active background |
| `success`/`warning`/`danger` | Status only (badge, alert, destructive action) |
| `accent` (`#F2F4F7`) | Hover/neutral chip surface; replace ad-hoc `slate-50/100` |
| `neutral` | Muted icon/meta |

Migration rule: no `slate-*`, `blue-*`, `red-*`, `green-*`, `amber-*`, `white/[0.0x]` in feature components (only in `globals.css` scrollbars and opacity overlays if required). Sidebar internal colors become semantic sidebar tokens (add `sidebar-muted`, `sidebar-hover`, `sidebar-active` if needed).

### 6.2 Typography scale

Inter, already loaded. Use only these sizes:

- Page title: 24px / 32px semibold, tracking-tight.
- Section/card title: 15px / 20px semibold.
- Body/label: 14px / 20px.
- Table cell: 13–14px / 20px (pick one: 14px default, compact tables 13px).
- Meta/caption: 12px / 16px.
- Overline (rare): 11px uppercase, only for filter labels or table headers. Remove `text-[10px]` and `text-[13px]/[15px]/[26px]` one-offs.

### 6.3 Spacing, radius, shadow

- Page vertical rhythm: `space-y-6`; card internal padding 20px (`p-5`); header areas 16–20px; form field gap 16px.
- Radii: cards/dialogs/inputs/buttons `rounded-lg` (10px); badges/tags `rounded-md`; avatars/dots full. Auth/system cards change from `rounded-2xl` to `rounded-xl` or `rounded-lg` to match.
- Shadows: `shadow-card` on cards, `shadow-pop` on overlays only. No shadows on buttons/inputs except the existing `shadow-subtle` if kept (prefer none).

### 6.4 Control sizing

- Inputs, selects, textareas: 40px standard (change `h-[42px]` → `h-10`), compact 36px only in toolbars.
- Buttons: `sm` 32–36px, `md` 40px (match inputs), `lg` 44px for primary form submits. Align all sizes to the same scale.
- Table header height 40px, cell padding 12px × 16px.

### 6.5 Status system

Create one module (e.g. `src/lib/status.ts` or extend feature constants) exporting a single map from `(domain, status)` → `{ label, tone }` for: user status, user role, exam status, exam session status, participant status, monitoring status, calibration status, review decision, worker availability. `StatusBadge` stays the only renderer. Event type and "Not reviewed" use a new neutral `Tag` look or text, not `StatusBadge`. Remove all local `SESSION_TONE` maps.

### 6.6 Shared component refinements

- `AlertMessage`: switch to token classes; add `inline` variant (smaller padding, no icon tile) for contextual notes; cap main alerts to real warnings/errors.
- `Card`: add `Card` (bordered surface) only; avoid cards inside cards. Add optional `flush` content variant for tables.
- `PageHeader`: add `back` slot (back link rendered above title) and `eyebrow` slot for status badges; keep actions right-aligned and wrap gracefully.
- `Pagination`: add `total` and item range text; disable logic based on `page`/`pageCount`.
- `Table`: allow a `minWidth` prop; default `min-w-full` for small tables instead of `min-w-max`; provide a responsive "stacked row" pattern for narrow screens where hiding loses critical dates (schedule tables especially).
- `FormField`: wrapper that renders `Label`, `RequiredMark`, control, `FormError` with `aria-describedby`; replace repeated markup in `user-form-dialog`, `exam-form-dialog`, `exam-session-form-dialog`, `add-participant-dialog`, `login-form`.
- `FormErrorBox`: single replacement for the duplicated `rounded-md border border-danger/20…` blocks.
- `ConfirmDialog`: add optional `error` prop displayed above footer.
- `DialogContent`: standard widths `sm` (448), `md` (512), `lg` (672) via prop; forms use `md`, event detail uses `lg`.
- `Breadcrumbs`/`AppShell`: move breadcrumb label mapping into a per-role route config next to `navItems`; use exact route patterns, not string heuristics.

---

## 7. Shared component refactoring plan

Ordered by leverage and risk:

1. **Status map consolidation** — one mapping module; update all tables, detail pages, badges. Low risk, removes 5+ duplicate maps.
2. **Alert/error tokens + inline alert variant** — token classes in `alert-message.tsx`; add `FormErrorBox`; replace raw form errors in dialogs and login.
3. **Form field primitives** — `FormField` + consistent labels/heights; refactor five dialogs and login form.
4. **PageHeader + detail header pattern** — back slot, status slot, action hierarchy (primary/secondary/overflow). Apply to user/exam/session/monitoring/event detail pages.
5. **Deduplicate admin/supervisor screens** — merge `exam-session-detail` and `supervisor-exam-session-detail`; merge `monitoring-overview`/`supervisor-monitoring-overview`; merge `monitoring-detail`/`supervisor-monitoring-detail`; merge `event-review`/`supervisor-event-review` with a `canReview`/`basePath` prop (follow the existing `SessionParticipants` `context` pattern).
6. **Data table & pagination** — total row count, consistent column density, card flush layout, responsive rules. Update `MonitoringOverview` so the table is not nested in padded `CardContent`.
7. **AppShell cleanup** — remove duplicate role indicators, align nav/page labels, add focus trap and inert background to mobile drawer, persist collapse in `localStorage`, move breadcrumb config to shared route metadata, tokenize sidebar colors.
8. **Dashboard simplification** — remove shortcut cards, reduce alerts, unify session tone usage, trim student dashboard monitoring card.
9. **Student session/detail rework** — plain-language mapping, step indicator, camera panel styling, dedicated notice step.
10. **System pages** — unify `not-found`, `unauthorized`, `forgot-password` with the same system-card pattern (radius, icon size, link).

Do not touch: API client contracts, query keys/hooks logic, auth flow, role guard behavior, form schemas, route paths and redirect aliases, backend.

---

## 8. Page-by-page redesign roadmap

Phases follow the requested sequence, adjusted to the actual repository (design tokens already exist).

### Phase 2 — Design tokens and shared UI primitives
- Add sidebar semantic tokens and any missing `accent`/neutral helpers in `tailwind.config.ts`.
- Update `AlertMessage` to tokens + `inline` variant; add `FormErrorBox`.
- Normalize `Input`/`Select` height to 40px; align `Button` sizes; unify badge radius.
- Add `FormField`; refactor `login-form`, `user-form-dialog`, `exam-form-dialog`, `exam-session-form-dialog`, `add-participant-dialog`.
- Add status map module; update `StatusBadge` consumers.
- Fix `not-found`, `unauthorized`, `forgot-password` card style.
- Check: unit tests for auth/login/dialogs.

### Phase 3 — Application shell, sidebar, header, responsive navigation
- `app-shell.tsx`: remove duplicate role indicator in header or sidebar; tokenize colors; route metadata for breadcrumbs; drawer focus trap + inert; persist collapsed state; consistent 40px header controls.
- Align `navItems` labels with page titles (Reviews/Event review, Assigned exams/Assigned exam sessions).
- Check: navigation tests (admin/supervisor/student), e2e nav smoke.

### Phase 4 — Administrator interface
- `admin-dashboard`: remove shortcut cards, consolidate alerts, link metrics to lists.
- Users list/detail: consistent list skeleton, header action hierarchy, clear filters, pagination total; detail page layout.
- Exams list/detail: same skeleton; move lifecycle guidance into compact inline notes; action grouping.
- Exam sessions list/detail: same; session-overview grid polish; participants card flush table; monitoring records list.
- Monitoring overview + detail: combined context bar, URL-synced selection, flush table, `DetailList`, "Technical details" grouping, remove repeated limitation banners (keep one short note).
- Event review (admin, read-only): single context bar, event-type tag, review column as plain status, compact scope note.
- Check: users/exams/sessions/monitoring unit tests, admin e2e.

### Phase 5 — Supervisor interface
- Merge admin/supervisor duplicates into shared components with `basePath`/`context`/`reviewBasePath` props.
- `supervisor-dashboard`: remove quick-access duplication, link to review queue.
- Reviews: unreviewed-first framing, review dialog polish, decision hints, confirm step, next-unreviewed action, post-submit state.
- History: compact scope note, progress text, consistent toolbar.
- Student detail: keep session-scoped view; make missing-param state clear.
- Check: supervisor navigation + monitoring/event review tests, supervisor e2e.

### Phase 6 — Student interface
- `student-dashboard`: single "next step" focus, plain-language monitoring summary, remove worker internals, mobile-first list.
- `student/exams`: unify date tile/list with dashboard, consistent CTA labels.
- `student/exams/[id]`: step-based flow (notice → camera check → monitoring → submit), replace raw `<dl>` with `DetailList`, neutral camera panel, plain error states.
- `student/history`: plain labels, link to sessions, no worker internals.
- `student/profile`: token cleanup only.
- Check: student dashboard/session detail tests, student e2e.

### Phase 7 — Responsive refinement, accessibility, interaction polish
- Verify 360px, 768px, 1024px, 1440px for all 26 functional screens.
- Table responsive rules; focus order in dialogs and drawer; aria-live for async results; keyboard flow for review dialog; contrast check for tokens; reduced-motion respect for the three animations.
- Verify every error/empty/loading state renders.

### Phase 8 — Full frontend regression testing and final UI audit
- `npm run typecheck`, `npm run lint`, `npm run test`, `npm run test:e2e`.
- Manual visual pass per role; compare against this document's requirements; record remaining gaps.
- Update this audit with final status.

---

## 9. Technical risks

1. **Duplicated screens drift.** Admin/supervisor monitoring, event review, monitoring detail, and session detail share logic by copy. Styling one side without the other creates inconsistency. Merge with props; preserve role-specific links and permissions.
2. **Tests depend on copy and roles.** 19 unit files + 6 e2e specs query headings, labels, and button names. Copy changes (e.g. "Reviews" → "Event review", student jargon replacement) can break tests; update tests together with the change, never weaken assertions.
3. **No server-side search or totals.** API supports filters and pagination only. Do not add search inputs that filter partial data unless clearly labelled (as `AddParticipantDialog` already does). Pagination total on users is derived from `hasNext` — keep honest behaviour.
4. **Status label source.** Labels must continue to come from backend enum values; only presentation (tone/tag) changes. Do not invent states.
5. **Breadcrumb/route heuristics.** Moving labels into a route config must cover dynamic IDs and alias redirects.
6. **Client-side heavy work.** `SupervisorHistory` performs sequential N+1 requests; `SupervisorDashboard` counts from a 100-item page; monitoring lists load per exam session. Redesign must not imply global completeness. Keep disclaimers honest but compact.
7. **Camera and media APIs.** `StudentSessionDetail` captures frames every 2 seconds via `getUserMedia`; browser permission and cleanup behavior must survive UI refactor unchanged (refs, intervals, unmount cleanup).
8. **Auth guard flash.** `RoleGuard` shows a bare `LoadingState` before the shell. Any shell redesign must keep the guard and redirect logic intact.
9. **Tailwind content globs.** Config scans `src/app`, `components`, `features`; new components must live there. Class names must remain static strings (no dynamic construction) for Tailwind to generate them.
10. **Focus-return workaround in `Dialog`.** The custom context restores focus to the previously focused element; changing dialog composition must not remove `DialogReturnFocusContext`.
11. **No visual baseline.** There are no screenshot tests. Phase 7–8 need a manual visual checklist per role/screen. Avoid introducing unverified screenshots as evidence.
12. **Dependency constraints.** No new design-system packages. Work with existing Radix + CVA + Tailwind.

---

## 10. Testing strategy

- **Unit/component (Vitest):** keep all 19 suites green. After each phase run the suites for touched features (e.g. `src/features/users/__tests__`, `src/features/exams/__tests__`, `src/features/exam-sessions/__tests__`, `src/features/monitoring/__tests__`, `src/components/layout/__tests__`, `src/features/auth/__tests__`). Add assertions only for changed behaviour (e.g. status label text, dialog fields), not for CSS classes.
- **Typecheck and lint:** `npm run typecheck` and `npm run lint` after each phase; treat as phase exit gates.
- **E2E (Playwright):** run role specs after Phases 4–6: `smoke`, `admin`, `supervisor`, `student`, `monitoring`, `environment`. These cover login, navigation, tables, dialogs, and role views against the backend test server.
- **Accessibility checks (manual, no new packages):** keyboard tab order in shell/dialogs/tables; focus trap in mobile drawer; visible focus ring; labels and `aria-describedby` on all fields; status not conveyed by color alone (dot + text); screen-reader text for icon-only buttons; contrast of secondary text and sidebar text.
- **Responsive checks (manual):** 360 / 768 / 1024 / 1440 widths for every functional screen; tables must remain readable or intentionally stack; dialog scroll within viewport; header actions wrap without overlap.
- **State checks:** for each data screen verify loading, empty, error, partial/limited data, and success toast paths.
- **Regression guardrails:** no changes to `src/lib/api/*`, `src/features/auth/auth-context.tsx`, `role-guard.tsx`, `src/lib/permissions/*`, or route files except adding metadata/aliases (aliases stay). Verify auth redirects and role isolation after shell changes.

---

## 11. Final report

### Files inspected
- Config: `frontend/package.json`, `tailwind.config.ts`, `vitest.config.mts`, `playwright.config.ts`, `next.config.ts`, `AGENTS.md`.
- App shell: `src/app/layout.tsx`, `providers.tsx`, `globals.css`, `page.tsx`, `not-found.tsx`, `unauthorized/page.tsx`, `login/page.tsx`, `forgot-password/page.tsx`, all 4 role layouts, all 32 `page.tsx` files.
- Layout: `app-shell.tsx`, `admin-layout.tsx`, `supervisor-layout.tsx`, `student-layout.tsx`.
- UI primitives: all 17 files in `src/components/ui/`.
- Feedback/data: all 5 `feedback/` files, `data-table.tsx`, `table-toolbar.tsx`.
- Features: auth, dashboard, users, exams, exam-sessions, participants, monitoring, reviews, history, profile (main files; large monitoring/review files partially read through key sections and patterns).
- Tests: list of 19 unit test files and 6 e2e specs; test configuration.

### Actual page and route count
- **32 `page.tsx` routes + 1 `not-found` = 33 screens.**
- Administrator: 10. Supervisor: 13 files (8 real screens + 5 redirect aliases). Student: 5. Public/system: 5.
- Layouts: 4.

### Main problems discovered
1. Semantic design tokens exist, but many components still use raw Tailwind colors and inconsistent radii/typography values.
2. Large copy-paste duplication between admin and supervisor screens (session detail, monitoring overview/detail, event review) and repeated status-tone maps.
3. Page noise: technical/backend-limit alerts and card surfaces dominate many screens; dashboard shortcut cards duplicate navigation.
4. Detail-page headers give equal weight to 3–5 actions, including destructive ones.
5. Student and supervisor screens expose backend jargon ("worker state", "calibration", "persisted") that conflicts with the student simplicity goal.
6. Tables lose critical columns on small screens and rely on horizontal scrolling inside cards; pagination has no totals.
7. Inconsistent form-error markup and control heights; dialogs duplicate form-field code.
8. Navigation label drift ("Reviews" vs "Event review", "Assigned exams" vs "Assigned exam sessions"); breadcrumb labels come from fragile path heuristics; mobile drawer lacks a focus trap.
9. Duplicated student session lists in dashboard and "My exams" with different layouts and CTA wording.

### Highest-priority redesign areas
1. Shared primitives: status map, alert/form-error tokens, form field wrapper, control sizing.
2. App shell: remove duplicate role indicators, align nav labels, breadcrumb route config, mobile drawer accessibility.
3. Deduplicate admin/supervisor screens before restyling them.
4. Admin monitoring/event review context bars (remove nested table and limitation banners).
5. Student session flow: plain language, step-based notice → camera → monitoring → submit.
6. Supervisor review workflow: unreviewed-first, plain observation framing, next-unreviewed action.

### Proposed implementation order
Phase 2 (tokens/primitives) → Phase 3 (shell/nav) → Phase 4 (admin) → Phase 5 (supervisor) → Phase 6 (student) → Phase 7 (responsive/a11y/polish) → Phase 8 (regression + final audit). Details in section 8.

### Architectural limitations
- No server-side search or global monitoring-session listing; UI must stay honest about per-exam-session scoping.
- Supervisor history is aggregated client-side via sequential requests and may be incomplete.
- No real-time video/WebSocket; monitoring screens show saved state only.
- Auth/role guard is client-side and renders a bare loading state before the shell.
- No visual-regression tooling is installed; verification is manual plus existing tests.
- 5 supervisor alias routes must keep redirecting to canonical paths.

### Final verdict
**READY FOR UI REDESIGN.**

The architecture is coherent, the target palette and Inter font are already wired into Tailwind and the root layout, and the existing test suites give enough coverage to refactor safely. The work is a disciplined consolidation and polish pass: remove duplication, finish the token migration, simplify noisy screens, and fix role-specific flows without touching backend contracts or auth behavior.
