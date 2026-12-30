# KIT Exam — Online Exam Monitoring Platform

KIT Exam is a full-stack platform that helps institutions run online exams with supervised, camera-based monitoring. It records proctoring events during an exam session, lets supervisors review those events, and keeps an auditable trail of access and retention actions.

## Highlights

- **Live monitoring** — uses a webcam with MediaPipe and OpenCV to detect the face, gaze, mouth, and head pose of a participant.
- **Prohibited object detection** — detects cell phones, books, and other banned items in the camera frame.
- **Screen recording** — continuously captures the examinee's screen activity and stores it for review.
- **Audio detection** — monitors microphone input for voice or whispering.
- **Report generation** — creates HTML and PDF reports with violation summaries, timelines, and heatmaps.
- **Role-based access** — separate workspaces for students, supervisors, and administrators.
- **Event review** — supervisors review recorded events and add review decisions.
- **Audit and retention** — access to monitoring data is audited, and retention policies support dry-run evaluation.
- **Secure authentication** — JWT access tokens, Argon2 password hashing, and per-session revocation.
- **Typed frontend** — Next.js App Router, React, and TypeScript with automated unit and end-to-end tests.

## Architecture

| Layer | Technology |
| --- | --- |
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS, TanStack Query and Table, Radix UI |
| Backend API | Python 3.12, FastAPI, Uvicorn |
| Database | PostgreSQL via SQLAlchemy 2 and Alembic |
| Authentication | PyJWT, Argon2 |
| Computer vision | MediaPipe, OpenCV, NumPy |
| Tests | unittest (backend), Vitest and Playwright (frontend) |

```
.
├── backend/                 FastAPI API, models, services, monitoring engine, Alembic
│   ├── api/                 Routers, schemas, models, services, configuration
│   ├── monitoring/          Detection pipeline and event logging
│   ├── alembic/             Database migrations
│   ├── tests/               Backend tests
│   ├── bootstrap_admin.py   One-time administrator bootstrap tool
│   └── main.py              Local camera monitoring entry point
├── frontend/                Next.js application
│   ├── src/app/             Routes for student, supervisor, and admin areas
│   ├── src/features/        Feature modules and their tests
│   └── e2e/                 Playwright end-to-end tests
├── docs/                    Architecture, retention specifications, and staging guides
└── neon.ts                  Neon service configuration
```

## Requirements

- Python 3.12
- Node.js 22 or compatible, with npm 10 or compatible
- A PostgreSQL database (optional for unit tests, required for database-backed features)
- A webcam for local camera monitoring

## Backend setup

Create and activate a virtual environment, then install dependencies:

```bash
cd backend
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
```

Copy the example environment file and fill in the values:

```bash
cp .env.example .env
```

The backend does not load `.env` automatically. Export the variables in your shell or use your process manager. See [Environment variables](#environment-variables).

Apply database migrations:

```bash
.venv/bin/python -m alembic upgrade head
```

Start the API:

```bash
.venv/bin/python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Check that the API is running:

```bash
curl http://127.0.0.1:8000/api/v1/health
```

### Create the first administrator

There are no default credentials. Create the first administrator once during deployment:

```bash
cd backend
.venv/bin/python bootstrap_admin.py --email admin@example.com --full-name "Admin Name"
```

The tool asks for the password interactively. After this, create users through the authenticated API.

## Frontend setup

Install dependencies and run the checks:

```bash
cd frontend
npm install
npm run typecheck
npm run lint
npm run test
npm run build
```

Start the development server:

```bash
npm run dev
```

By default, the frontend sends requests to `/api/v1`. Set `NEXT_PUBLIC_API_BASE_URL` to point to another backend.

## Environment variables

### Backend

| Variable | Description |
| --- | --- |
| `APP_ENV` | Application environment: `development`, `test`, or `production`. |
| `APP_NAME` | Display name of the application. |
| `API_PREFIX` | Route prefix, default `/api/v1`. |
| `APP_DEBUG` | Enables debug mode. Use only for local development. |
| `DATABASE_URL` | PostgreSQL connection URL. Required for database-backed features. |
| `CORS_ALLOWED_ORIGINS` | Comma-separated list of allowed browser origins. |
| `JWT_SECRET` | Signing secret. Required in production and at least 32 characters. |
| `JWT_ALGORITHM` | Signing algorithm. Only `HS256` is supported. |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | Access token lifetime in minutes. |
| `SCREEN_RECORDING_DIR` | Directory for stored screen recordings. Optional. Defaults to `backend/recordings`. |
| `OBJECT_DETECTION_MODEL_PATH` | Path to the object detection model file. Optional. |

### Frontend

| Variable | Description |
| --- | --- |
| `NEXT_PUBLIC_API_BASE_URL` | Base URL of the backend API. Defaults to `/api/v1`. |
| `NEXT_PUBLIC_WEBRTC_ICE_SERVERS` | Optional JSON list of WebRTC ICE servers for the live camera stream. Defaults to a public STUN server. Add a TURN server for networks that block direct connections. |

Never commit secrets or real credentials to the repository.

## Roles

| Role | Main actions |
| --- | --- |
| Student | View assigned exams and sessions, view own history and profile. |
| Supervisor | Monitor sessions, review events, view participants and history. |
| Administrator | Manage users, exams, exam sessions, monitoring data, and retention policies. |

## API reference

The API is served under `/api/v1`. Main route groups:

| Group | Example paths | Purpose |
| --- | --- | --- |
| Health | `GET /health` | Service health check. |
| Auth | `POST /auth/login`, `GET /auth/me`, `POST /auth/logout`, `GET /auth/sessions` | Login, session management, and revocation. |
| Users | `GET /users`, `POST /users`, `PATCH /users/{user_id}` | User administration. |
| Exams | `GET /exams`, `POST /exams` | Exam management. |
| Exam sessions | `/exam-sessions` | Session scheduling and participants. |
| Monitoring | `/monitoring-sessions` | Monitoring sessions and events. |
| Retention | `/retention-policies` | Retention policy configuration and dry-run evaluation. |

Interactive API documentation is available from FastAPI at `/docs` while the API runs.

## Monitoring engine

The `backend/monitoring` package runs the detection pipeline. It uses these detectors:

- face detection
- multiple-face detection
- gaze detection
- mouth detection
- head pose calibration and detection
- object detection (prohibited items)
- audio detection (voice and whispering)

The engine processes frames from a webcam, logs structured events, and stores them for supervisor review. It also evaluates prohibited objects and audio levels. `backend/main.py` runs the pipeline locally.

## Testing

### Backend

```bash
cd backend
env -u DATABASE_URL .venv/bin/python -m unittest discover -s tests
```

Compile check:

```bash
.venv/bin/python -m compileall api monitoring alembic tests
```

### Frontend

```bash
cd frontend
npm run test          # unit tests with Vitest
npm run test:e2e      # end-to-end tests with Playwright
```

### PostgreSQL integration tests

PostgreSQL integration tests are optional and disabled by default. To run them:

- Set `POSTGRES_TEST_DATABASE_URL` to a disposable PostgreSQL database.
- The database name must contain `_test`.
- Set `ALLOW_DESTRUCTIVE_POSTGRES_TESTS=true`.

The test URL is validated before use and never falls back to `DATABASE_URL`.

> **Warning:** destructive PostgreSQL tests modify the configured test database. Use only a database that can be reset safely.

## Documentation

- [Exam Monitoring Workflow Architecture](docs/exam-monitoring-workflow-architecture.md)
- [Real-Time Frame Transport Architecture Decision](docs/realtime-detection-transport-architecture-decision.md)
- [Monitoring Data Retention Specification](docs/monitoring-retention-specification.md)
- [Controlled Retention Deletion Architecture](docs/controlled-retention-deletion-architecture.md)
- [Staging Human Acceptance Checklist](docs/staging-human-acceptance-checklist.md)
- [Staging Accessibility Manual Test](docs/staging-accessibility-manual-test.md)
- [Staging Reverse Proxy Example](docs/staging-reverse-proxy.example.conf)
