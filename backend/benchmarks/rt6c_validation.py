"""Phase RT-6C workload and resource validation harness.

Two independent modes, run with the backend virtualenv:

    # Detection correctness with approved-equivalent offline fixtures
    python benchmarks/rt6c_validation.py detection

    # Full-stack workload against PostgreSQL
    DATABASE_URL=postgresql+psycopg://... \
        python benchmarks/rt6c_validation.py workload \
        --sessions 2 --fps 1.0 --duration 900 --label steady_2s_1fps

No production data, no webcam, no frame persistence. Frames come only
from deterministic offline image fixtures under
``tests/fixtures/rt6c``. Results are written as JSON to
``benchmarks/results``.
"""

import argparse
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

FIXTURES = BACKEND_DIR / "tests" / "fixtures" / "rt6c"
RESULTS = BACKEND_DIR / "benchmarks" / "results"


def fixture(name):
    return FIXTURES / f"{name}.png"


def native(name):
    return FIXTURES / f"{name}.jpg"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round(fraction * (len(ordered) - 1))))
    return ordered[index]


def summary(values):
    values = [v for v in values if v is not None]
    if not values:
        return {"count": 0}
    return {
        "count": len(values),
        "min_ms": round(min(values), 3),
        "median_ms": round(statistics.median(values), 3),
        "mean_ms": round(statistics.fmean(values), 3),
        "p95_ms": round(percentile(values, 0.95), 3),
        "p99_ms": round(percentile(values, 0.99), 3),
        "max_ms": round(max(values), 3),
    }


# ---------------------------------------------------------------------------
# Detection correctness
# ---------------------------------------------------------------------------


def _new_engine(csv_dir, **kwargs):
    import tempfile

    from monitoring.event_logger import EventLogger
    from monitoring.monitoring_engine import MonitoringEngine

    logger = EventLogger(filename=str(Path(csv_dir) / "events.csv"))
    return MonitoringEngine(event_logger=logger, **kwargs)


def _run_frames(engine, frame, count):
    observations = []
    for _ in range(count):
        observations.append(engine.process_frame(frame))
    return observations


def detection_mode():
    import cv2

    from monitoring.face_detector import FaceDetector
    from monitoring.gaze_detector import GazeDetector
    from monitoring.head_pose_detector import HeadPoseDetector
    from monitoring.monitoring_engine import MonitoringEngine
    from monitoring.head_pose_detector import CalibrationState

    from collections import deque

    results = {
        "generated_at": now_iso(),
        "fixture_root": str(FIXTURES.relative_to(BACKEND_DIR)),
        "fixture_notes": (
            "Fixtures are deterministic offline images. No approved "
            "student-webcam fixture set exists in this repository; these "
            "images were synthesized for this phase from generated "
            "portraits plus deterministic compositing. Detection results "
            "below are measured, not accuracy claims for real webcam input."
        ),
        "detectors": {},
        "engine_scenarios": {},
        "isolation": {},
        "failure_handling": {},
    }

    fixture_files = {
        "frontal_01": {"path": fixture("frontal_01"), "faces": 1},
        "two_faces_01": {"path": fixture("two_faces_01"), "faces": 2},
        "no_face_01": {"path": fixture("no_face_01"), "faces": 0},
        "head_turned_01": {"path": fixture("head_turned_01"), "faces": 1},
        "head_turned_20_01": {"path": fixture("head_turned_20_01"), "faces": 1},
        "gaze_away_01": {"path": fixture("gaze_away_01"), "faces": 1},
        "gaze_side_01": {"path": fixture("gaze_side_01"), "faces": 1},
        "gaze_side_native": {"path": native("gaze_side_01"), "faces": 1},
        "frontal_native": {"path": native("frontal_01"), "faces": 1},
    }

    # -- 1. Raw detector output per fixture (fresh detector, 10 frames) ----
    for name, meta in fixture_files.items():
        image = cv2.imread(str(meta["path"]))
        face_detector = FaceDetector()
        pose_detector = HeadPoseDetector()
        gaze_detector = GazeDetector()

        face_counts = []
        confidences = []
        pose = None
        gaze = None
        for _ in range(10):
            faces = face_detector.detect(image)
            face_counts.append(len(faces))
            confidences.extend(round(f["confidence"], 4) for f in faces)
            pose = pose_detector.estimate(image)
            gaze = gaze_detector.estimate(image)

        face_detector.close()
        pose_detector.close()
        gaze_detector.close()

        results["detectors"][name] = {
            "file": str(meta["path"].relative_to(BACKEND_DIR)),
            "size": {
                "width": int(image.shape[1]),
                "height": int(image.shape[0]),
            },
            "expected_faces_by_fixture_design": meta["faces"],
            "measured_face_counts": sorted(set(face_counts)),
            "face_counts_stable": len(set(face_counts)) == 1,
            "confidences": confidences,
            "head_pose_degrees": None if pose is None else {
                key: round(pose[key], 3)
                for key in ("pitch", "yaw", "roll")
            },
            "gaze_average": None if gaze is None else {
                "horizontal": round(gaze["average"]["horizontal"], 4),
                "vertical": round(gaze["average"]["vertical"], 4),
                "deviation_from_center": round(
                    abs(gaze["average"]["horizontal"] - 0.5), 4
                ),
            },
        }

    # -- 2. Engine scenarios with real detectors ---------------------------
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        # Calibration completes after 30 valid single-face frames.
        engine = _new_engine(tmp)
        frontal = cv2.imread(str(fixture("frontal_01")))
        obs = _run_frames(engine, frontal, 35)
        results["engine_scenarios"]["calibration_completion"] = {
            "frames_run": 35,
            "samples_after_frame_10": obs[9]["calibration"]["samples"],
            "samples_after_frame_29": obs[28]["calibration"]["samples"],
            "samples_after_frame_30": obs[29]["calibration"]["samples"],
            "calibrated_after_frame_30": obs[29]["calibration"]["calibrated"],
            "calibrated_at_end": engine.is_calibrated,
            "state_at_end": engine.calibration_progress["state"],
            "events": [e for o in obs for e in o["recorded_events"]],
        }
        engine.close()

        # No face: one event, then deduplication.
        engine = _new_engine(tmp)
        blank = cv2.imread(str(fixture("no_face_01")))
        obs = _run_frames(engine, blank, 10)
        results["engine_scenarios"]["no_face_dedup"] = {
            "frames_run": 10,
            "face_counts": sorted({o["face_count"] for o in obs}),
            "events_per_frame": [o["recorded_events"] for o in obs],
            "event_count": sum(len(o["recorded_events"]) for o in obs),
        }
        engine.close()

        # Multiple faces: one event, then deduplication.
        engine = _new_engine(tmp)
        two = cv2.imread(str(fixture("two_faces_01")))
        obs = _run_frames(engine, two, 10)
        results["engine_scenarios"]["multiple_faces_dedup"] = {
            "frames_run": 10,
            "face_counts": sorted({o["face_count"] for o in obs}),
            "event_count": sum(len(o["recorded_events"]) for o in obs),
            "samples_during_multiple_faces": obs[-1]["calibration"]["samples"],
        }
        engine.close()

        # Head orientation after calibration (640x480 frame).
        engine = _new_engine(tmp)
        obs = _run_frames(engine, frontal, 32)
        turned = cv2.imread(str(fixture("head_turned_01")))
        obs_turned = _run_frames(engine, turned, 15)
        relative_yaws = [
            None if o["head_pose"] is None else (
                round(o["head_pose"].get("relative_yaw", 0.0), 2)
            )
            for o in obs_turned
        ]
        results["engine_scenarios"]["head_turn_after_calibration"] = {
            "calibrated_before_turn": obs[-1]["calibration"]["calibrated"],
            "relative_yaw_per_frame": relative_yaws,
            "threshold_degrees": engine.head_movement_threshold,
            "events": [e for o in obs_turned for e in o["recorded_events"]],
            "event_count": sum(
                len(o["recorded_events"]) for o in obs_turned
            ),
        }
        engine.close()

        # Head turn before calibration must not raise an event.
        engine = _new_engine(tmp)
        obs = _run_frames(engine, turned, 15)
        results["engine_scenarios"]["head_turn_before_calibration"] = {
            "events": [e for o in obs for e in o["recorded_events"]],
            "calibrated": engine.is_calibrated,
            "samples": engine.calibration_progress["samples"],
        }
        engine.close()

        # Gaze: 8 frames of the native-resolution sidelong fixture.
        # Repeated three times, because the measured deviation sits
        # near the 0.15 threshold and the result must not be a single
        # lucky run.
        gaze_image = cv2.imread(str(native("gaze_side_01")))
        repeats = []
        for _ in range(3):
            engine = _new_engine(tmp)
            obs = _run_frames(engine, gaze_image, 8)
            repeats.append({
                "deviation_per_frame": [
                    None if o["gaze"] is None else round(
                        abs(o["gaze"]["average"]["horizontal"] - 0.5), 4
                    )
                    for o in obs
                ],
                "events": [
                    e for o in obs for e in o["recorded_events"]
                ],
            })
            engine.close()
        results["engine_scenarios"]["gaze_after_consecutive_frames"] = {
            "frame_size": {
                "width": int(gaze_image.shape[1]),
                "height": int(gaze_image.shape[0]),
            },
            "threshold": 0.15,
            "required_consecutive_frames": 5,
            "repeats": repeats,
            "runs_with_event": sum(
                1 for r in repeats if r["events"]
            ),
        }

        # Gaze at the production 640x480 frame size, for comparison.
        engine = _new_engine(tmp)
        small_gaze = cv2.imread(str(fixture("gaze_side_01")))
        obs = _run_frames(engine, small_gaze, 8)
        results["engine_scenarios"]["gaze_at_640x480"] = {
            "deviation_per_frame": [
                None if o["gaze"] is None else round(
                    abs(o["gaze"]["average"]["horizontal"] - 0.5), 4
                )
                for o in obs
            ],
            "events": [e for o in obs for e in o["recorded_events"]],
        }
        engine.close()

        # Deduplication across a reset and a real cooldown expiry (5 s).
        engine = _new_engine(tmp)
        first = engine.process_frame(blank)
        reset = engine.process_frame(frontal)
        inside = engine.process_frame(blank)
        time.sleep(engine.cooldown_seconds + 0.2)
        after = engine.process_frame(blank)
        results["engine_scenarios"]["dedup_cooldown"] = {
            "cooldown_seconds": engine.cooldown_seconds,
            "step_1_no_face_events": first["recorded_events"],
            "step_2_face_reset_events": reset["recorded_events"],
            "step_3_no_face_inside_cooldown": inside["recorded_events"],
            "step_4_no_face_after_cooldown": after["recorded_events"],
            "total_event_count": (
                len(first["recorded_events"])
                + len(reset["recorded_events"])
                + len(inside["recorded_events"])
                + len(after["recorded_events"])
            ),
        }
        engine.close()

    # -- 3. Calibration isolation between engines -------------------------
    with tempfile.TemporaryDirectory() as tmp:
        engine_a = _new_engine(tmp)
        engine_b = _new_engine(tmp)
        _run_frames(engine_a, frontal, 32)
        _run_frames(engine_b, cv2.imread(str(fixture("two_faces_01"))), 5)
        obs_b = engine_b.process_frame(turned)
        results["isolation"] = {
            "engine_a_calibrated": engine_a.is_calibrated,
            "engine_b_calibrated": engine_b.is_calibrated,
            "engine_b_samples": engine_b.calibration_progress["samples"],
            "engine_b_relative_yaw_after_turn": (
                None if obs_b["head_pose"] is None
                else round(obs_b["head_pose"].get("relative_yaw", 0.0), 2)
            ),
            "engine_b_events": obs_b["recorded_events"],
            "engine_a_baseline": engine_a.head_pose_detector.baseline,
            "engine_b_baseline": engine_b.head_pose_detector.baseline,
            "shared_detector_objects": (
                engine_a.head_pose_detector is engine_b.head_pose_detector
            ),
        }
        engine_a.close()
        engine_b.close()

    # -- 4. Failure handling ----------------------------------------------
    class RaisingPose(HeadPoseDetector):
        """Real calibration logic, failing pose estimation."""

        def __init__(self):
            self.history = {
                name: deque(maxlen=5)
                for name in self.ANGLE_NAMES
            }
            self.calibration_samples = []
            self.baseline = None
            self.calibration_state = CalibrationState.COLLECTING
            self.calls = 0

        def estimate(self, frame):
            self.calls += 1
            raise ValueError("synthetic pose failure")

        def close(self):
            pass

    class RaisingFace:
        def detect(self, frame):
            raise RuntimeError("synthetic face failure")

        def close(self):
            pass

    class RaisingGaze:
        def estimate(self, frame):
            raise cv2.error("synthetic gaze failure")

        def close(self):
            pass

    with tempfile.TemporaryDirectory() as tmp:
        from monitoring.event_logger import EventLogger

        logger = EventLogger(filename=str(Path(tmp) / "f.csv"))
        engine = MonitoringEngine(
            head_pose_detector=RaisingPose(), event_logger=logger
        )
        obs = engine.process_frame(frontal)
        obs_turned_fail = engine.process_frame(turned)
        results["failure_handling"]["pose_failure"] = {
            "returns_observation": isinstance(obs, dict),
            "face_count": obs["face_count"],
            "head_pose": obs["head_pose"],
            "gaze_present": obs["gaze"] is not None,
            "events": obs["recorded_events"],
            "events_on_turned_frame": obs_turned_fail["recorded_events"],
            "calibration": obs["calibration"],
        }
        engine.close()

        logger = EventLogger(filename=str(Path(tmp) / "g.csv"))
        engine = MonitoringEngine(
            face_detector=RaisingFace(), event_logger=logger
        )
        obs = engine.process_frame(frontal)
        results["failure_handling"]["face_failure"] = {
            "face_count": obs["face_count"],
            "head_pose": obs["head_pose"],
            "gaze": obs["gaze"],
            "events": obs["recorded_events"],
            "active_states": obs["active_states"],
        }
        engine.close()

        logger = EventLogger(filename=str(Path(tmp) / "h.csv"))
        engine = MonitoringEngine(
            gaze_detector=RaisingGaze(), event_logger=logger
        )
        obs = engine.process_frame(frontal)
        results["failure_handling"]["gaze_failure"] = {
            "face_count": obs["face_count"],
            "head_pose_present": obs["head_pose"] is not None,
            "gaze": obs["gaze"],
            "events": obs["recorded_events"],
        }
        engine.close()

    # -- 5. Calibration failure semantics ---------------------------------
    with tempfile.TemporaryDirectory() as tmp:
        engine = _new_engine(tmp)
        detector = engine.head_pose_detector
        detector.start_calibration()
        detector.add_calibration_sample(
            {"pitch": 1.0, "yaw": 2.0, "roll": 3.0}
        )
        raised = None
        try:
            detector.finish_calibration()
        except ValueError as error:
            raised = str(error)
        results["engine_scenarios"]["calibration_failure"] = {
            "insufficient_samples_error": raised,
            "state_after_failure": detector.calibration_progress(),
        }
        engine.close()

    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / "rt6c_detection.json"
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"wrote {out}")
    return 0


# ---------------------------------------------------------------------------
# Workload mode
# ---------------------------------------------------------------------------


def _rss_mb(pid):
    try:
        output = subprocess.run(
            ["ps", "-o", "rss=", "-p", str(pid)],
            capture_output=True, text=True, check=False,
        ).stdout.strip()
        return int(output) / 1024.0
    except Exception:
        return None


def _thread_count_os(pid):
    try:
        output = subprocess.run(
            ["ps", "-M", "-p", str(pid)],
            capture_output=True, text=True, check=False,
        ).stdout
        return max(0, len(output.strip().splitlines()) - 1)
    except Exception:
        return None


class Sampler(threading.Thread):
    """Sample process CPU, RSS, threads, DB connections and queue depth."""

    def __init__(self, app, db_url, sample_seconds=1.0):
        super().__init__(daemon=True, name="rt6c-sampler")
        self.app = app
        self.db_url = db_url
        self.sample_seconds = sample_seconds
        self.samples = []
        self._stop_event = threading.Event()
        self._pid = os.getpid()
        self._last = None

    def stop(self):
        self._stop_event.set()

    def _read_durations(self):
        import resource

        usage = resource.getrusage(resource.RUSAGE_SELF)
        return usage.ru_utime + usage.ru_stime

    def run(self):
        import threading as _threading

        from sqlalchemy import create_engine, text

        engine = create_engine(self.db_url, pool_pre_ping=False)
        self._last = (self._read_durations(), time.monotonic())
        while not self._stop_event.wait(self.sample_seconds):
            cpu_now, wall_now = self._read_durations(), time.monotonic()
            last_cpu, last_wall = self._last
            span = wall_now - last_wall
            cpu_pct = (
                (cpu_now - last_cpu) / span * 100.0 if span > 0 else None
            )
            self._last = (cpu_now, wall_now)

            db_connections = None
            try:
                with engine.connect() as connection:
                    db_connections = connection.execute(
                        text(
                            "SELECT count(*) FROM pg_stat_activity "
                            "WHERE datname = current_database()"
                        )
                    ).scalar()
            except Exception:
                db_connections = None

            registry = self.app.state.worker_registry
            queue_depths = []
            workers = []
            try:
                for entry in registry.snapshot()["workers"]:
                    worker = registry.get(
                        entry["monitoring_session_id"]
                    )
                    if worker is None:
                        continue
                    workers.append(worker)
                    queue_depths.append(worker.queued_count())
            except Exception:
                pass

            self.samples.append({
                "t": round(wall_now - self._start_wall, 2)
                if hasattr(self, "_start_wall") else None,
                "cpu_pct_one_core": None if cpu_pct is None else round(cpu_pct, 2),
                "rss_mb": (
                    None if _rss_mb(self._pid) is None
                    else round(_rss_mb(self._pid), 1)
                ),
                "python_threads": _threading.active_count(),
                "os_threads": _thread_count_os(self._pid),
                "db_connections": db_connections,
                "active_workers": len(workers),
                "queue_depth_max": max(queue_depths) if queue_depths else 0,
            })
        engine.dispose()

    def start(self):
        self._start_wall = time.monotonic()
        super().start()


def _jpeg(path, quality=70):
    import cv2

    image = cv2.imread(str(path))
    height, width = image.shape[:2]
    if (width, height) != (640, 480):
        image = cv2.resize(image, (640, 480), interpolation=cv2.INTER_AREA)
    ok, buffer = cv2.imencode(
        ".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), quality]
    )
    if not ok:
        raise RuntimeError(f"could not encode {path}")
    return buffer.tobytes()


def _frame_plan():
    """Deterministic 75-tick frame plan used by every session.

    The plan keeps event generation non-trivial without changing any
    threshold: calibration, gaze, no-face, multiple faces, and a head
    turn. Gaze stays under the 0.15 deviation threshold at 640x480, so
    it produces no event here (measured separately).
    """
    plan = []
    plan += ["frontal_01"] * 35
    plan += ["gaze_side_01"] * 10
    plan += ["no_face_01"] * 10
    plan += ["two_faces_01"] * 10
    plan += ["head_turned_01"] * 10
    return plan


def workload_mode(args):
    os.environ["DATABASE_URL"] = args.database_url
    os.environ.setdefault("JWT_SECRET", "rt6c-benchmark-secret-32-chars-min")
    os.environ["APP_ENV"] = "development"
    os.environ["WORKER_WATCHDOG_INTERVAL_SECONDS"] = "3600"

    import uuid

    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, select, text
    from sqlalchemy.orm import sessionmaker

    from api.config import Settings
    from api.main import create_app
    from api.models.base import Base
    from api.models.monitoring_event import MonitoringEvent
    from api.models.user import User
    from api.security import hash_password

    db_url = args.database_url
    engine = create_engine(db_url, pool_pre_ping=True)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    app_settings = Settings(
        app_name="RT-6C Benchmark",
        environment="development",
        api_prefix="/api/v1",
        debug=False,
        database_url=db_url,
        jwt_secret="rt6c-benchmark-secret-32-chars-min",
        jwt_algorithm="HS256",
        jwt_access_token_expire_minutes=60,
        worker_watchdog_interval_seconds=3600,
        monitoring_frame_max_bytes=2 * 1024 * 1024,
    )
    app = create_app(app_settings)
    run_id = uuid.uuid4().hex[:8]

    # -- seed users and one exam / exam session ---------------------------
    session = session_factory()
    students = []
    for index in range(args.sessions):
        student = User(
            id=str(uuid.uuid4()),
            email=f"rt6c-{run_id}-student{index}@example.com",
            full_name=f"RT6C Student {index}",
            password_hash=hash_password("password123"),
            role="student",
            status="active",
        )
        session.add(student)
        session.commit()
        session.refresh(student)
        students.append(student)
    supervisor = User(
        id=str(uuid.uuid4()),
        email=f"rt6c-{run_id}-supervisor@example.com",
        full_name="RT6C Supervisor",
        password_hash=hash_password("password123"),
        role="supervisor",
        status="active",
    )
    session.add(supervisor)
    session.commit()
    session.close()

    clients = {}
    with TestClient(app) as supervisor_client:
        login = supervisor_client.post(
            "/api/v1/auth/login",
            json={
                "email": supervisor.email,
                "password": "password123",
            },
        )
        login.raise_for_status()
        supervisor_client.headers.update({
            "Authorization": f"Bearer {login.json()['access_token']}"
        })
        exam = supervisor_client.post(
            "/api/v1/exams",
            json={
                "title": f"RT6C {run_id}",
                "description": None,
                "scheduled_start": None,
                "scheduled_end": None,
                "duration_minutes": 120,
                "status": "published",
            },
        )
        exam.raise_for_status()
        exam_id = exam.json()["id"]
        exam_session = supervisor_client.post(
            "/api/v1/exam-sessions",
            json={
                "exam_id": exam_id,
                "scheduled_start": "2025-01-01T00:00:00Z",
                "scheduled_end": "2027-12-31T23:59:59Z",
                "status": "running",
            },
        )
        exam_session.raise_for_status()
        exam_session_id = exam_session.json()["id"]
        for student in students:
            response = supervisor_client.post(
                f"/api/v1/exam-sessions/{exam_session_id}/participants",
                json={"student_id": student.id},
            )
            response.raise_for_status()

        # One dedicated client per student session.
        monitoring_ids = []
        worker_start_ms = []
        for student in students:
            client = TestClient(app)
            client.__enter__()
            login = client.post(
                "/api/v1/auth/login",
                json={
                    "email": student.email,
                    "password": "password123",
                },
            )
            login.raise_for_status()
            client.headers.update({
                "Authorization": f"Bearer {login.json()['access_token']}"
            })
            response = client.post(
                f"/api/v1/exam-sessions/{exam_session_id}/join"
            )
            response.raise_for_status()
            response = client.post(
                f"/api/v1/exam-sessions/{exam_session_id}"
                "/monitoring-notice-acknowledgement",
                json={"notice_version": "1"},
            )
            response.raise_for_status()
            started = time.perf_counter()
            response = client.post(
                f"/api/v1/exam-sessions/{exam_session_id}/monitoring-session"
            )
            worker_start_ms.append(
                (time.perf_counter() - started) * 1000.0
            )
            response.raise_for_status()
            monitoring_ids.append(
                response.json()["monitoring_session"]["id"]
            )
            clients[student.id] = client

        # -- prepare frames and baseline ---------------------------------
        plan = _frame_plan()
        encoded = {}
        for name in sorted(set(plan)):
            encoded[name] = _jpeg(fixture(name))
        frame_bytes = {k: len(v) for k, v in encoded.items()}

        registry = app.state.worker_registry
        sampler = Sampler(app, db_url, sample_seconds=1.0)
        baseline_rss = _rss_mb(os.getpid())
        sampler.start()

        started_at = time.monotonic()
        next_tick = {sid: started_at for sid in monitoring_ids}
        interval = 1.0 / args.fps
        latencies = []
        statuses = {}
        per_session_events = {sid: {} for sid in monitoring_ids}
        per_session_frames = {sid: 0 for sid in monitoring_ids}
        recorded_events_total = {sid: 0 for sid in monitoring_ids}
        lock = threading.Lock()
        stop_flag = threading.Event()

        def frame_loop(student_id, monitoring_id):
            client = clients[student_id]
            index = 0
            while not stop_flag.is_set():
                deadline = next_tick[monitoring_id]
                now = time.monotonic()
                if now < deadline:
                    if stop_flag.wait(deadline - now):
                        return
                name = plan[index % len(plan)]
                index += 1
                started = time.perf_counter()
                try:
                    response = client.post(
                        f"/api/v1/monitoring-sessions/{monitoring_id}/frame",
                        files={
                            "frame": (
                                "frame.jpg", encoded[name], "image/jpeg"
                            )
                        },
                    )
                    elapsed = (time.perf_counter() - started) * 1000.0
                    with lock:
                        latencies.append(elapsed)
                        statuses[response.status_code] = (
                            statuses.get(response.status_code, 0) + 1
                        )
                        per_session_frames[monitoring_id] += 1
                        if response.status_code == 200:
                            events = response.json().get(
                                "recorded_events", []
                            )
                            for event in events:
                                per_session_events[monitoring_id][event] = (
                                    per_session_events[monitoring_id]
                                    .get(event, 0) + 1
                                )
                            recorded_events_total[monitoring_id] += (
                                len(events)
                            )
                except Exception as error:
                    with lock:
                        statuses["exception"] = (
                            statuses.get("exception", 0) + 1
                        )
                        latencies.append(
                            (time.perf_counter() - started) * 1000.0
                        )
                    print(f"[RT6C] frame error: {type(error).__name__}: {error}")
                next_tick[monitoring_id] = deadline + interval

        threads = []
        for student in students:
            index = students.index(student)
            thread = threading.Thread(
                target=frame_loop,
                args=(student.id, monitoring_ids[index]),
                daemon=True,
                name=f"rt6c-session-{index}",
            )
            thread.start()
            threads.append(thread)

        # Duration loop with periodic progress output.
        while True:
            elapsed = time.monotonic() - started_at
            if elapsed >= args.duration:
                break
            time.sleep(min(30.0, args.duration - elapsed))
            elapsed = time.monotonic() - started_at
            print(
                f"[RT6C] {args.label} elapsed={elapsed:.0f}s "
                f"frames={sum(per_session_frames.values())} "
                f"events={sum(recorded_events_total.values())} "
                f"rss={_rss_mb(os.getpid()):.0f}MB",
                flush=True,
            )
            if elapsed >= args.duration:
                break

        stop_flag.set()
        for thread in threads:
            thread.join(timeout=30)
        sampler.stop()
        sampler.join(timeout=10)

        ended_at = time.monotonic()
        # -- stop sessions through the API --------------------------------
        stop_results = {}
        for student in students:
            index = students.index(student)
            client = clients[student.id]
            response = client.post(
                f"/api/v1/monitoring-sessions/{monitoring_ids[index]}/stop"
            )
            stop_results[monitoring_ids[index]] = {
                "status_code": response.status_code,
                "body": response.json(),
            }

        time.sleep(2.0)

        # -- cleanup and reconciliation checks ---------------------------
        leftover_workers = []
        try:
            snapshot = registry.snapshot()
            leftover_workers = [
                entry["monitoring_session_id"]
                for entry in snapshot["workers"]
                if entry["thread_alive"] or entry["has_worker"]
            ]
            leftover_worker_count = snapshot["worker_count"]
        except Exception:
            leftover_worker_count = None

        db_counts = {}
        with engine.connect() as connection:
            for monitoring_id in monitoring_ids:
                rows = connection.execute(
                    text(
                        "SELECT event_type, count(*) FROM monitoring_events "
                        "WHERE monitoring_session_id = :sid "
                        "GROUP BY event_type"
                    ),
                    {"sid": monitoring_id},
                ).all()
                db_counts[monitoring_id] = {
                    row[0]: row[1] for row in rows
                }
            connections_after = connection.execute(
                text(
                    "SELECT count(*) FROM pg_stat_activity "
                    "WHERE datname = current_database()"
                )
            ).scalar()

        metrics_snapshot = None
        try:
            from monitoring.performance_metrics import frame_metrics

            metrics_snapshot = frame_metrics.snapshot()
        except Exception:
            pass

        samples = sampler.samples
        warmup_seconds = min(args.warmup, args.duration / 2.0)
        steady = [s for s in samples if (s["t"] or 0) >= warmup_seconds]
        warm = [s for s in samples if (s["t"] or 0) < warmup_seconds]

        def resource_block(block):
            rss = [s["rss_mb"] for s in block if s["rss_mb"]]
            cpu = [
                s["cpu_pct_one_core"] for s in block
                if s["cpu_pct_one_core"] is not None
            ]
            threads = [
                s["os_threads"] for s in block if s["os_threads"] is not None
            ]
            db = [
                s["db_connections"] for s in block
                if s["db_connections"] is not None
            ]
            return {
                "samples": len(block),
                "rss_mb_start": rss[0] if rss else None,
                "rss_mb_end": rss[-1] if rss else None,
                "rss_mb_min": min(rss) if rss else None,
                "rss_mb_max": max(rss) if rss else None,
                "rss_mb_mean": round(statistics.fmean(rss), 1) if rss else None,
                "cpu_pct_one_core_mean": (
                    round(statistics.fmean(cpu), 1) if cpu else None
                ),
                "cpu_pct_one_core_peak": round(max(cpu), 1) if cpu else None,
                "os_threads_start": threads[0] if threads else None,
                "os_threads_end": threads[-1] if threads else None,
                "os_threads_peak": max(threads) if threads else None,
                "db_connections_max": max(db) if db else None,
                "queue_depth_max": (
                    max(s["queue_depth_max"] for s in block) if block else None
                ),
                "active_workers_max": (
                    max(s["active_workers"] for s in block) if block else None
                ),
            }

        # Reconciliation: generated events (from HTTP observations) are
        # compared with persisted rows. Engine deduplication means each
        # recorded event is emitted once, so the counts must match.
        reconciliation = {}
        for monitoring_id in monitoring_ids:
            generated = per_session_events[monitoring_id]
            persisted = db_counts.get(monitoring_id, {})
            reconciliation[monitoring_id] = {
                "generated_by_type": generated,
                "persisted_by_type": persisted,
                "generated_total": sum(generated.values()),
                "persisted_total": sum(persisted.values()),
                "counts_match": generated == persisted,
            }

        failure_metrics = {}
        if metrics_snapshot:
            counts = metrics_snapshot.get("counts", {})
            failure_metrics = {
                "frames_processed": counts.get("frames_processed"),
                "http_frames_accepted": counts.get("http_frames_accepted"),
                "frame_failures": counts.get("frame_failures", 0),
                "events_queued": counts.get("events_queued"),
                "persistence_retries": counts.get("persistence_retries", 0),
                "persistence_failures": counts.get("persistence_failures", 0),
                "durations": metrics_snapshot.get("durations", {}),
                "gauges": metrics_snapshot.get("gauges", {}),
            }

        result = {
            "label": args.label,
            "generated_at": now_iso(),
            "started_at": now_iso(),
            "configuration": {
                "sessions": args.sessions,
                "frames_per_second": args.fps,
                "duration_seconds": args.duration,
                "warmup_seconds": warmup_seconds,
                "frame_plan_ticks": len(plan),
                "frame_size_bytes": frame_bytes,
                "queue_capacity": 256,
                "max_batch_size": 16,
                "max_attempts": 3,
                "database": "PostgreSQL (local, isolated benchmark database)",
                "client": "FastAPI TestClient",
                "logical_cpus": os.cpu_count(),
                "pid": os.getpid(),
            },
            "run": {
                "elapsed_seconds": round(ended_at - started_at, 1),
                "frames_submitted": sum(per_session_frames.values()),
                "frames_per_session": per_session_frames,
                "throughput_frames_per_second": round(
                    sum(per_session_frames.values())
                    / max(ended_at - started_at, 1e-9),
                    2,
                ),
                "http_statuses": statuses,
                "latency": summary(latencies),
                "worker_start_ms": [round(v, 1) for v in worker_start_ms],
                "target_interval_ms": round(interval * 1000.0, 1),
            },
            "resources": {
                "baseline_rss_mb": (
                    None if baseline_rss is None else round(baseline_rss, 1)
                ),
                "warmup": resource_block(warm),
                "steady_state": resource_block(steady),
                "samples": samples,
            },
            "persistence": {
                "reconciliation": reconciliation,
                "metrics": failure_metrics,
            },
            "cleanup": {
                "stop_results": stop_results,
                "leftover_workers": leftover_workers,
                "leftover_worker_count": leftover_worker_count,
                "db_connections_after": connections_after,
                "python_threads_after": threading.active_count(),
                "os_threads_after": _thread_count_os(os.getpid()),
                "delivery_threads_alive": [
                    thread.name
                    for thread in threading.enumerate()
                    if thread.name.startswith("session-event-worker")
                ],
            },
        }

        for client in clients.values():
            client.__exit__(None, None, None)

    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"rt6c_{args.label}.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"wrote {out}")
    engine.dispose()
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["detection", "workload"])
    parser.add_argument("--sessions", type=int, default=1)
    parser.add_argument("--fps", type=float, default=1.0)
    parser.add_argument("--duration", type=float, default=60.0)
    parser.add_argument("--warmup", type=float, default=60.0)
    parser.add_argument("--label", default="run")
    parser.add_argument(
        "--database-url",
        default=os.getenv("DATABASE_URL", ""),
    )
    args = parser.parse_args()

    if args.mode == "detection":
        return detection_mode()
    if not args.database_url:
        print("DATABASE_URL or --database-url is required", file=sys.stderr)
        return 2
    return workload_mode(args)


if __name__ == "__main__":
    sys.exit(main())
