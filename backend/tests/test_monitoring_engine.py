import math
import threading
import unittest
import uuid
from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import cv2

from monitoring.head_pose_detector import (
    CalibrationState,
    HeadPoseDetector
)
from monitoring.event_record import SinkFailure, StructuredEventRecord
from monitoring.monitoring_engine import (
    DEFAULT_SINK_FAILURE_CAPACITY,
    MonitoringEngine,
)


class StubPoseDetector(HeadPoseDetector):
    """Real calibration logic, synthetic pose input."""

    def __init__(self):
        super().__init__()
        self.pose = None
        self.estimate_calls = 0
        self.error = None

    def estimate(self, frame):
        self.estimate_calls += 1

        if self.error is not None:
            raise self.error

        if self.pose is None:
            return None

        raw = {
            name: float(self.pose[name])
            for name in self.ANGLE_NAMES
        }

        output = {
            **raw,
            "raw_pitch": raw["pitch"],
            "raw_yaw": raw["yaw"],
            "raw_roll": raw["roll"],
            "calibrated": self.is_calibrated,
            "calibration_state": self.calibration_state.value
        }

        if self.baseline is not None:
            for name in self.ANGLE_NAMES:
                output[f"relative_{name}"] = self.angle_difference(
                    raw[name],
                    self.baseline[name]
                )

        return output

    def close(self):
        pass


class StubFaceDetector:

    def __init__(self):
        self.faces = []
        self.error = None

    def detect(self, frame):
        if self.error is not None:
            raise self.error

        return list(self.faces)

    def close(self):
        pass


class StubGazeDetector:

    def __init__(self):
        self.estimate_calls = 0
        self.result = None
        self.error = None

    def estimate(self, frame):
        self.estimate_calls += 1

        if self.error is not None:
            raise self.error

        return self.result

    def close(self):
        pass


class RecordingSink:
    """Stage 8.3-K sink: records every emitted structured record."""

    def __init__(self, order=None):
        self.records = []
        self.order = order

    def emit(self, record):
        self.records.append(record)
        if self.order is not None:
            self.order.append("sink")


class FailingSink:
    """Stage 8.3-K sink: accepts nothing, raises on every emit."""

    def __init__(self, error=None):
        self.error = error or RuntimeError("sink unavailable")
        self.attempts = []

    def emit(self, record):
        self.attempts.append(record)
        raise self.error


class StubEventLogger:

    def __init__(self):
        self.events = []

    def log_event(self, event_type, description,
                  confidence=None, face_count=None):
        self.events.append({
            "event_type": event_type,
            "description": description,
            "confidence": confidence,
            "face_count": face_count
        })

    def head_events(self):
        return [
            event for event in self.events
            if event["event_type"] == "HEAD_ORIENTATION_CHANGE"
        ]


class EngineTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        # Opens MediaPipe once, never a camera. estimate() is stubbed.
        cls.pose_detector = StubPoseDetector()

    @classmethod
    def tearDownClass(cls):
        HeadPoseDetector.close(cls.pose_detector)

    def setUp(self):
        self.pose_detector.pose = None
        self.pose_detector.estimate_calls = 0
        self.pose_detector.error = None

        self.faces = StubFaceDetector()
        self.faces.faces = [{"bbox": (0, 0, 10, 10), "confidence": 0.9}]

        self.gaze = StubGazeDetector()
        self.logger = StubEventLogger()

        self.engine = MonitoringEngine(
            face_detector=self.faces,
            head_pose_detector=self.pose_detector,
            gaze_detector=self.gaze,
            event_logger=self.logger,
            head_movement_threshold=25.0
        )

    def frame(self):
        return object()

    def set_pose(self, pitch=0.0, yaw=0.0, roll=0.0):
        self.pose_detector.pose = {
            "pitch": pitch,
            "yaw": yaw,
            "roll": roll
        }

    def collect(self, count, pitch=0.0, yaw=0.0, roll=0.0):
        self.set_pose(pitch, yaw, roll)
        observations = None

        for _ in range(count):
            observations = self.engine.process_frame(self.frame())

        return observations

    def calibrate(self, yaw=0.0):
        self.collect(30, yaw=yaw)
        self.assertTrue(self.engine.is_calibrated)


class EngineCalibrationTests(EngineTestCase):

    def test_engine_starts_in_calibration_mode(self):
        progress = self.engine.calibration_progress

        self.assertEqual(progress["state"], CalibrationState.COLLECTING)
        self.assertEqual(progress["samples"], 0)
        self.assertEqual(progress["required"], 30)
        self.assertFalse(progress["calibrated"])
        self.assertFalse(self.engine.is_calibrated)

    def test_process_frame_exposes_calibration_progress(self):
        observations = self.collect(5)

        calibration = observations["calibration"]

        self.assertEqual(calibration["state"], "COLLECTING")
        self.assertEqual(calibration["samples"], 5)
        self.assertEqual(calibration["required"], 30)
        self.assertEqual(calibration["remaining"], 25)
        self.assertFalse(calibration["calibrated"])

        # Existing keys are still present.
        self.assertEqual(observations["face_count"], 1)
        self.assertIn("head_pose", observations)
        self.assertIn("gaze", observations)

    def test_29_samples_do_not_enable_head_evaluation(self):
        self.collect(29, yaw=0.0)

        self.assertFalse(self.engine.is_calibrated)

        # Invalid for calibration, but 120 absolute is fully turned.
        self.set_pose(yaw=120.0)
        self.engine.process_frame(self.frame())

        self.assertFalse(self.engine.is_calibrated)
        self.assertEqual(
            self.engine.calibration_progress["samples"],
            29
        )
        self.assertEqual(self.logger.head_events(), [])

    def test_calibration_completes_at_30_samples(self):
        self.collect(29, yaw=20.0)

        self.assertFalse(self.engine.is_calibrated)

        observations = self.collect(1, yaw=20.0)

        self.assertTrue(self.engine.is_calibrated)
        self.assertEqual(
            observations["calibration"]["state"],
            "CALIBRATED"
        )
        self.assertTrue(observations["calibration"]["calibrated"])
        self.assertEqual(
            self.engine.calibration_progress["required"],
            30
        )

    def test_engine_does_not_expose_sample_list(self):
        observations = self.collect(3)

        self.assertNotIn(
            "calibration_samples",
            observations["calibration"]
        )
        self.assertNotIn(
            "calibration_samples",
            observations
        )


class HeadEvaluationTests(EngineTestCase):

    def test_absolute_yaw_is_not_used(self):
        # Neutral yaw is 75. Current yaw 80 is above 25 in absolute terms,
        # but only 5 from the baseline.
        self.calibrate(yaw=75.0)

        self.set_pose(yaw=80.0)
        self.engine.process_frame(self.frame())

        self.assertEqual(self.logger.head_events(), [])

    def test_relative_yaw_5_does_not_trigger(self):
        self.calibrate(yaw=20.0)

        self.set_pose(yaw=25.0)
        observations = self.engine.process_frame(self.frame())

        self.assertAlmostEqual(
            observations["head_pose"]["relative_yaw"],
            5.0
        )
        self.assertEqual(self.logger.head_events(), [])

    def test_relative_yaw_30_triggers_event(self):
        self.calibrate(yaw=20.0)

        self.set_pose(yaw=50.0)
        observations = self.engine.process_frame(self.frame())

        self.assertAlmostEqual(
            observations["head_pose"]["relative_yaw"],
            30.0
        )

        events = self.logger.head_events()

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["face_count"], 1)

    def test_no_head_event_before_calibration(self):
        self.set_pose(yaw=50.0)
        self.engine.process_frame(self.frame())

        self.assertEqual(self.logger.head_events(), [])

    def test_missing_relative_yaw_is_not_evaluated(self):
        self.calibrate()

        # No pose at all: nothing to evaluate.
        self.pose_detector.pose = None
        self.engine.process_frame(self.frame())

        self.assertEqual(self.logger.head_events(), [])

    def test_threshold_is_configurable(self):
        engine = MonitoringEngine(
            face_detector=self.faces,
            head_pose_detector=self.pose_detector,
            gaze_detector=self.gaze,
            event_logger=self.logger,
            head_movement_threshold=10.0
        )

        self.pose_detector.pose = {"pitch": 0.0, "yaw": 0.0, "roll": 0.0}
        for _ in range(30):
            engine.process_frame(self.frame())

        self.set_pose(yaw=15.0)
        engine.process_frame(self.frame())

        # 15 relative is over the configured 10 degrees.
        self.assertEqual(len(self.logger.head_events()), 1)

    def test_cooldown_still_limits_events(self):
        self.calibrate()

        with patch(
            "monitoring.monitoring_engine.time.monotonic"
        ) as clock:

            clock.return_value = 100.0
            self.set_pose(yaw=50.0)
            self.engine.process_frame(self.frame())

            clock.return_value = 101.0
            self.set_pose(yaw=0.0)
            self.engine.process_frame(self.frame())

            clock.return_value = 102.0
            self.set_pose(yaw=50.0)
            self.engine.process_frame(self.frame())

            clock.return_value = 104.0
            self.set_pose(yaw=0.0)
            self.engine.process_frame(self.frame())

            clock.return_value = 106.0
            self.set_pose(yaw=50.0)
            self.engine.process_frame(self.frame())

        self.assertEqual(len(self.logger.head_events()), 2)


class CooldownEventLossTests(EngineTestCase):
    """Regression tests for Stage 6.3.1: cooldown must not lose events."""

    def face_events(self, event_type):
        return [
            event for event in self.logger.events
            if event["event_type"] == event_type
        ]

    def turned(self):
        self.set_pose(yaw=50.0)
        self.engine.process_frame(self.frame())

    def neutral(self):
        self.set_pose(yaw=0.0)
        self.engine.process_frame(self.frame())

    def test_deferred_event_is_logged_once_after_cooldown(self):
        self.calibrate()
        clock = patch(
            "monitoring.monitoring_engine.time.monotonic"
        ).start()
        self.addCleanup(patch.stopall)

        clock.return_value = 100.0
        self.turned()
        self.assertEqual(len(self.logger.head_events()), 1)

        clock.return_value = 101.0
        self.neutral()
        self.assertEqual(len(self.logger.head_events()), 1)

        clock.return_value = 102.0
        self.turned()
        self.assertEqual(len(self.logger.head_events()), 1)

        clock.return_value = 104.0
        self.turned()
        self.assertEqual(len(self.logger.head_events()), 1)

        clock.return_value = 105.0
        self.turned()
        self.assertEqual(len(self.logger.head_events()), 2)

        clock.return_value = 107.0
        self.turned()
        self.assertEqual(len(self.logger.head_events()), 2)

    def test_continuous_active_condition_logs_only_once(self):
        self.calibrate()
        clock = patch(
            "monitoring.monitoring_engine.time.monotonic"
        ).start()
        self.addCleanup(patch.stopall)

        for at in (100.0, 101.0, 102.0, 103.0, 104.0, 105.0, 106.0):
            clock.return_value = at
            self.turned()

        self.assertEqual(len(self.logger.head_events()), 1)

    def test_independent_cooldowns_per_event_type(self):
        clock = patch(
            "monitoring.monitoring_engine.time.monotonic"
        ).start()
        self.addCleanup(patch.stopall)

        clock.return_value = 100.0
        self.faces.faces = []
        self.engine.process_frame(self.frame())
        self.assertEqual(len(self.face_events("NO_FACE_DETECTED")), 1)

        clock.return_value = 101.0
        self.faces.faces = [
            {"bbox": (0, 0, 10, 10), "confidence": 0.9},
            {"bbox": (20, 0, 30, 10), "confidence": 0.8}
        ]
        self.engine.process_frame(self.frame())
        self.assertEqual(len(self.face_events("MULTIPLE_FACES")), 1)
        self.assertEqual(len(self.face_events("NO_FACE_DETECTED")), 1)

    def test_first_event_is_not_suppressed_by_start_time(self):
        clock = patch(
            "monitoring.monitoring_engine.time.monotonic"
        ).start()
        self.addCleanup(patch.stopall)

        clock.return_value = 0.5
        self.faces.faces = []
        self.engine.process_frame(self.frame())

        self.assertEqual(len(self.face_events("NO_FACE_DETECTED")), 1)

    def test_no_face_event_is_deferred_not_lost(self):
        clock = patch(
            "monitoring.monitoring_engine.time.monotonic"
        ).start()
        self.addCleanup(patch.stopall)

        clock.return_value = 100.0
        self.faces.faces = []
        self.engine.process_frame(self.frame())
        self.assertEqual(len(self.face_events("NO_FACE_DETECTED")), 1)

        clock.return_value = 101.0
        self.faces.faces = [{"bbox": (0, 0, 10, 10), "confidence": 0.9}]
        self.set_pose()
        self.engine.process_frame(self.frame())

        clock.return_value = 102.0
        self.faces.faces = []
        self.engine.process_frame(self.frame())
        self.assertEqual(len(self.face_events("NO_FACE_DETECTED")), 1)

        clock.return_value = 105.0
        self.faces.faces = []
        self.engine.process_frame(self.frame())
        self.assertEqual(len(self.face_events("NO_FACE_DETECTED")), 2)

    def test_logger_failure_does_not_mark_event_reported(self):
        self.calibrate()
        clock = patch(
            "monitoring.monitoring_engine.time.monotonic"
        ).start()
        self.addCleanup(patch.stopall)

        attempts = []

        def failing_logger(**kwargs):
            attempts.append(kwargs)
            raise RuntimeError("write failed")

        clock.return_value = 100.0
        self.set_pose(yaw=50.0)

        # Stage 7.1-A2: a recoverable head-event logging failure is
        # isolated. The frame returns a complete observation.
        with patch.object(
            self.logger, "log_event", side_effect=failing_logger
        ):
            observations = self.engine.process_frame(self.frame())

        self.assertEqual(len(attempts), 1)
        self.assertEqual(self.logger.head_events(), [])
        self.assertFalse(
            self.engine.previous_states.get("HEAD_ORIENTATION_CHANGE"))
        self.assertIsNotNone(observations["head_pose"])
        self.assertIn("gaze", observations)
        self.assertIn("calibration", observations)
        self.assertNotIn(
            "HEAD_ORIENTATION_CHANGE", self.engine.last_event_times)

        clock.return_value = 101.0
        self.engine.process_frame(self.frame())
        self.assertEqual(len(self.logger.head_events()), 1)


class HeadDropoutTests(EngineTestCase):
    """Regression tests for Stage 6.3.2: unknown is not neutral."""

    def turned(self):
        self.set_pose(yaw=50.0)
        self.engine.process_frame(self.frame())

    def neutral(self):
        self.set_pose(yaw=0.0)
        self.engine.process_frame(self.frame())

    def missing_pose(self):
        self.pose_detector.pose = None
        self.engine.process_frame(self.frame())

    def test_dropout_past_cooldown_does_not_duplicate(self):
        self.calibrate()
        clock = patch("monitoring.monitoring_engine.time.monotonic").start()
        self.addCleanup(patch.stopall)

        clock.return_value = 100.0
        self.turned()
        self.assertEqual(len(self.logger.head_events()), 1)

        clock.return_value = 101.0
        self.missing_pose()
        self.assertTrue(
            self.engine.previous_states.get("HEAD_ORIENTATION_CHANGE")
        )

        clock.return_value = 110.0
        self.turned()
        self.assertEqual(len(self.logger.head_events()), 1)

    def test_dropout_within_cooldown_does_not_duplicate(self):
        self.calibrate()
        clock = patch("monitoring.monitoring_engine.time.monotonic").start()
        self.addCleanup(patch.stopall)

        clock.return_value = 100.0
        self.turned()
        self.assertEqual(len(self.logger.head_events()), 1)

        clock.return_value = 101.0
        self.missing_pose()
        self.assertTrue(
            self.engine.previous_states.get("HEAD_ORIENTATION_CHANGE")
        )

        clock.return_value = 102.0
        self.turned()
        self.assertEqual(len(self.logger.head_events()), 1)

    def test_missing_pose_before_any_turn_creates_no_event(self):
        self.calibrate()
        clock = patch("monitoring.monitoring_engine.time.monotonic").start()
        self.addCleanup(patch.stopall)

        clock.return_value = 100.0
        self.missing_pose()
        self.assertEqual(self.logger.head_events(), [])

        clock.return_value = 200.0
        self.missing_pose()
        self.assertEqual(self.logger.head_events(), [])

    def test_missing_relative_yaw_is_unknown_not_neutral(self):
        original_estimate = self.pose_detector.estimate

        def estimate_without_yaw(frame):
            pose = original_estimate(frame)
            if pose is not None:
                pose = dict(pose)
                pose["relative_yaw"] = None
            return pose

        self.calibrate()
        clock = patch("monitoring.monitoring_engine.time.monotonic").start()
        self.addCleanup(patch.stopall)

        clock.return_value = 100.0
        self.turned()
        self.assertEqual(len(self.logger.head_events()), 1)

        self.pose_detector.estimate = estimate_without_yaw
        self.addCleanup(setattr, self.pose_detector, "estimate", original_estimate)

        clock.return_value = 101.0
        self.set_pose(yaw=50.0)
        self.engine.process_frame(self.frame())
        self.assertTrue(
            self.engine.previous_states.get("HEAD_ORIENTATION_CHANGE")
        )

        self.pose_detector.estimate = original_estimate
        clock.return_value = 110.0
        self.turned()
        self.assertEqual(len(self.logger.head_events()), 1)

    def test_measured_neutral_resets_and_new_turn_logs(self):
        self.calibrate()
        clock = patch("monitoring.monitoring_engine.time.monotonic").start()
        self.addCleanup(patch.stopall)

        clock.return_value = 100.0
        self.turned()
        self.assertEqual(len(self.logger.head_events()), 1)

        clock.return_value = 101.0
        self.neutral()
        self.assertFalse(
            self.engine.previous_states.get("HEAD_ORIENTATION_CHANGE")
        )

        clock.return_value = 106.0
        self.turned()
        self.assertEqual(len(self.logger.head_events()), 2)


class RecalibrationCooldownTests(EngineTestCase):
    """Regression tests for Stage 6.3.3: recalibration clears head cooldown."""

    def turned(self):
        self.set_pose(yaw=50.0)
        self.engine.process_frame(self.frame())

    def test_start_calibration_clears_head_cooldown(self):
        self.calibrate()
        clock = patch("monitoring.monitoring_engine.time.monotonic").start()
        self.addCleanup(patch.stopall)

        clock.return_value = 100.0
        self.turned()
        self.assertEqual(len(self.logger.head_events()), 1)

        clock.return_value = 101.0
        self.engine.start_calibration()
        self.assertNotIn("HEAD_ORIENTATION_CHANGE", self.engine.last_event_times)

        self.collect(30)
        self.assertTrue(self.engine.is_calibrated)

        clock.return_value = 102.0
        self.turned()
        self.assertEqual(len(self.logger.head_events()), 2)

    def test_restart_calibration_clears_head_cooldown(self):
        self.calibrate()
        clock = patch("monitoring.monitoring_engine.time.monotonic").start()
        self.addCleanup(patch.stopall)

        clock.return_value = 200.0
        self.turned()
        self.assertEqual(len(self.logger.head_events()), 1)

        clock.return_value = 201.0
        self.engine.restart_calibration()
        self.assertNotIn("HEAD_ORIENTATION_CHANGE", self.engine.last_event_times)

        self.collect(30)
        self.assertTrue(self.engine.is_calibrated)

        clock.return_value = 202.0
        self.turned()
        self.assertEqual(len(self.logger.head_events()), 2)

    def test_face_cooldowns_are_preserved_on_recalibration(self):
        self.calibrate()
        clock = patch("monitoring.monitoring_engine.time.monotonic").start()
        self.addCleanup(patch.stopall)

        clock.return_value = 300.0
        self.faces.faces = []
        self.engine.process_frame(self.frame())
        self.set_pose(yaw=50.0)
        self.faces.faces = [{"bbox": (0, 0, 10, 10), "confidence": 0.9}]
        self.engine.process_frame(self.frame())

        self.assertIn("NO_FACE_DETECTED", self.engine.last_event_times)
        self.assertIn("HEAD_ORIENTATION_CHANGE", self.engine.last_event_times)

        clock.return_value = 301.0
        self.engine.start_calibration()

        self.assertIn("NO_FACE_DETECTED", self.engine.last_event_times)
        self.assertEqual(self.engine.last_event_times["NO_FACE_DETECTED"], 300.0)
        self.assertNotIn("HEAD_ORIENTATION_CHANGE", self.engine.last_event_times)

    def test_head_event_still_deferred_without_recalibration(self):
        self.calibrate()
        clock = patch("monitoring.monitoring_engine.time.monotonic").start()
        self.addCleanup(patch.stopall)

        clock.return_value = 400.0
        self.turned()
        self.assertEqual(len(self.logger.head_events()), 1)

        self.set_pose(yaw=0.0)
        self.engine.process_frame(self.frame())

        clock.return_value = 402.0
        self.turned()
        self.assertEqual(len(self.logger.head_events()), 1)


class CooldownConfigTests(EngineTestCase):
    """Regression tests for Stage 6.3.4: configurable cooldown."""

    def make_engine(self, cooldown_seconds=5.0):
        return MonitoringEngine(
            face_detector=self.faces,
            head_pose_detector=self.pose_detector,
            gaze_detector=self.gaze,
            event_logger=self.logger,
            head_movement_threshold=25.0,
            cooldown_seconds=cooldown_seconds
        )

    def turned(self, engine):
        self.set_pose(yaw=50.0)
        engine.process_frame(self.frame())

    def neutral(self, engine):
        self.set_pose(yaw=0.0)
        engine.process_frame(self.frame())

    def test_default_cooldown_is_five_seconds(self):
        self.assertEqual(self.engine.cooldown_seconds, 5.0)
        self.assertIsInstance(self.engine.cooldown_seconds, float)

    def test_custom_cooldown_is_stored(self):
        engine = self.make_engine(cooldown_seconds=2.5)
        self.assertEqual(engine.cooldown_seconds, 2.5)

    def test_zero_cooldown_allows_every_episode(self):
        self.pose_detector.start_calibration()
        self.set_pose()
        engine = self.make_engine(cooldown_seconds=0.0)
        for _ in range(30):
            engine.process_frame(self.frame())
        self.assertTrue(engine.is_calibrated)

        clock = patch("monitoring.monitoring_engine.time.monotonic").start()
        self.addCleanup(patch.stopall)

        for at in (100.0, 101.0, 102.0):
            clock.return_value = at
            self.turned(engine)
            clock.return_value = at + 0.5
            self.neutral(engine)

        self.assertEqual(len(self.logger.head_events()), 3)

    def test_custom_cooldown_blocks_then_defers_once(self):
        self.pose_detector.start_calibration()
        self.set_pose()
        engine = self.make_engine(cooldown_seconds=10.0)
        for _ in range(30):
            engine.process_frame(self.frame())
        self.assertTrue(engine.is_calibrated)

        clock = patch("monitoring.monitoring_engine.time.monotonic").start()
        self.addCleanup(patch.stopall)

        clock.return_value = 100.0
        self.turned(engine)
        self.assertEqual(len(self.logger.head_events()), 1)

        clock.return_value = 101.0
        self.neutral(engine)

        clock.return_value = 105.0
        self.turned(engine)
        self.assertEqual(len(self.logger.head_events()), 1)

        clock.return_value = 110.0
        self.turned(engine)
        self.assertEqual(len(self.logger.head_events()), 2)

        clock.return_value = 111.0
        self.turned(engine)
        self.assertEqual(len(self.logger.head_events()), 2)

    def test_invalid_cooldown_values_are_rejected(self):
        invalid = [
            -1.0,
            -0.1,
            True,
            False,
            "5",
            None,
            math.nan,
            math.inf,
            -math.inf,
        ]

        for value in invalid:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.make_engine(cooldown_seconds=value)

    def test_zero_cooldown_is_accepted(self):
        engine = self.make_engine(cooldown_seconds=0)
        self.assertEqual(engine.cooldown_seconds, 0.0)


class FaceHandlingTests(EngineTestCase):

    def test_no_samples_during_face_absence(self):
        self.faces.faces = []
        self.set_pose()

        for _ in range(10):
            observations = self.engine.process_frame(self.frame())

        self.assertEqual(
            self.engine.calibration_progress["samples"],
            0
        )
        self.assertFalse(observations["calibration"]["calibrated"])
        self.assertIsNone(observations["head_pose"])
        self.assertEqual(self.pose_detector.estimate_calls, 0)

    def test_no_samples_during_multiple_faces(self):
        self.faces.faces = [
            {"bbox": (0, 0, 10, 10), "confidence": 0.9},
            {"bbox": (20, 0, 30, 10), "confidence": 0.8}
        ]
        self.set_pose()

        for _ in range(10):
            observations = self.engine.process_frame(self.frame())

        self.assertEqual(
            self.engine.calibration_progress["samples"],
            0
        )
        self.assertIsNone(observations["head_pose"])
        self.assertIsNone(observations["gaze"])
        self.assertEqual(self.pose_detector.estimate_calls, 0)
        self.assertEqual(self.gaze.estimate_calls, 0)

    def test_face_counts_logged_as_before(self):
        self.faces.faces = []
        self.engine.process_frame(self.frame())

        event_types = [
            event["event_type"] for event in self.logger.events
        ]

        self.assertIn("NO_FACE_DETECTED", event_types)

        self.faces.faces = [
            {"bbox": (0, 0, 10, 10), "confidence": 0.9},
            {"bbox": (20, 0, 30, 10), "confidence": 0.8}
        ]
        self.engine.process_frame(self.frame())

        event_types = [
            event["event_type"] for event in self.logger.events
        ]

        self.assertIn("MULTIPLE_FACES", event_types)
        self.assertNotIn("HEAD_ORIENTATION_CHANGE", event_types)


class RestartCalibrationTests(EngineTestCase):
    def test_restart_disables_head_evaluation(self):
        self.calibrate(yaw=0.0)

        self.engine.restart_calibration()

        self.assertEqual(
            self.engine.calibration_progress["state"],
            "COLLECTING"
        )
        self.assertFalse(self.engine.is_calibrated)
        self.assertIsNone(self.pose_detector.baseline)

        self.set_pose(yaw=50.0)
        observations = self.engine.process_frame(self.frame())

        self.assertNotIn(
            "relative_yaw",
            observations["head_pose"]
        )
        self.assertEqual(self.logger.head_events(), [])

    def test_restart_then_calibrate_again(self):
        self.calibrate(yaw=0.0)

        self.engine.start_calibration()
        self.collect(30, yaw=-10.0)

        self.assertTrue(self.engine.is_calibrated)
        self.assertAlmostEqual(
            self.pose_detector.baseline["yaw"],
            -10.0
        )


class GazeIsolationTests(EngineTestCase):
    """Stage 6.4.2-D: a gaze failure must not stop the rest of a frame."""

    def test_value_error_does_not_stop_head_evaluation(self):
        self.calibrate(yaw=0.0)

        self.gaze.error = ValueError("bad gaze input")
        self.set_pose(yaw=50.0)
        observations = self.engine.process_frame(self.frame())

        self.assertIsNone(observations["gaze"])
        self.assertIsNotNone(observations["head_pose"])
        self.assertEqual(len(self.logger.head_events()), 1)

    def test_opencv_error_does_not_stop_calibration(self):
        self.gaze.error = cv2.error("gaze processing failed")
        observations = self.collect(5, yaw=0.0)

        self.assertIsNone(observations["gaze"])
        self.assertEqual(
            self.engine.calibration_progress["samples"], 5
        )

    def test_face_count_events_still_handled_when_gaze_fails(self):
        self.gaze.error = ValueError("bad gaze input")
        self.set_pose()

        self.faces.faces = []
        self.engine.process_frame(self.frame())

        self.faces.faces = [{"bbox": (0, 0, 10, 10), "confidence": 0.9}]
        observations = self.engine.process_frame(self.frame())

        self.assertIsNone(observations["gaze"])
        self.assertEqual(
            self.engine.calibration_progress["samples"], 1
        )

        self.faces.faces = [
            {"bbox": (0, 0, 10, 10), "confidence": 0.9},
            {"bbox": (20, 0, 30, 10), "confidence": 0.8}
        ]
        self.engine.process_frame(self.frame())

        event_types = [
            event["event_type"] for event in self.logger.events
        ]
        self.assertIn("NO_FACE_DETECTED", event_types)
        self.assertIn("MULTIPLE_FACES", event_types)

    def test_successful_gaze_result_is_unchanged(self):
        expected = {
            "left_eye": {"horizontal": 0.5, "vertical": 0.5},
            "right_eye": {"horizontal": 0.3, "vertical": 0.3},
            "average": {"horizontal": 0.4, "vertical": 0.4}
        }
        self.gaze.result = expected
        self.set_pose()

        observations = self.engine.process_frame(self.frame())

        self.assertEqual(observations["gaze"], expected)

    def test_unexpected_error_is_not_swallowed(self):
        self.gaze.error = AttributeError("programming bug")
        self.set_pose()

        with self.assertRaises(AttributeError):
            self.engine.process_frame(self.frame())


class HeadPoseIsolationTests(EngineTestCase):
    """Stage 6.4.3-A: a head-pose failure must not stop the frame."""

    def test_value_error_gives_none_pose_and_gaze_still_runs(self):
        self.calibrate(yaw=0.0)

        expected_gaze = {
            "left_eye": {"horizontal": 0.5, "vertical": 0.5},
            "right_eye": {"horizontal": 0.3, "vertical": 0.3},
            "average": {"horizontal": 0.4, "vertical": 0.4}
        }
        self.gaze.result = expected_gaze
        self.pose_detector.error = ValueError("bad head-pose input")
        self.set_pose(yaw=50.0)

        observations = self.engine.process_frame(self.frame())

        self.assertIsNone(observations["head_pose"])
        self.assertEqual(observations["gaze"], expected_gaze)
        self.assertEqual(self.logger.head_events(), [])
        self.assertFalse(
            self.engine.previous_states.get("HEAD_ORIENTATION_CHANGE")
        )

    def test_cv2_error_calibration_continues_with_good_samples(self):
        self.set_pose(yaw=0.0)

        self.collect(10)

        self.pose_detector.error = cv2.error("head pose failed")
        observations = self.engine.process_frame(self.frame())

        self.assertIsNone(observations["head_pose"])
        self.assertEqual(
            self.engine.calibration_progress["samples"], 10
        )

        self.pose_detector.error = None
        self.collect(20)

        self.assertTrue(self.engine.is_calibrated)
        self.assertEqual(
            self.engine.calibration_progress["samples"], 0
        )

    def test_failure_during_turned_episode_no_duplicate(self):
        self.calibrate(yaw=0.0)
        clock = patch("monitoring.monitoring_engine.time.monotonic").start()
        self.addCleanup(patch.stopall)

        clock.return_value = 100.0
        self.set_pose(yaw=50.0)
        self.engine.process_frame(self.frame())
        self.assertEqual(len(self.logger.head_events()), 1)

        self.pose_detector.error = ValueError("dropout")
        clock.return_value = 101.0
        observations = self.engine.process_frame(self.frame())

        self.assertIsNone(observations["head_pose"])
        self.assertTrue(
            self.engine.previous_states.get("HEAD_ORIENTATION_CHANGE")
        )

        self.pose_detector.error = None
        clock.return_value = 110.0
        self.engine.process_frame(self.frame())

        self.assertEqual(len(self.logger.head_events()), 1)

    def test_failure_then_turned_pose_logs_once(self):
        self.calibrate(yaw=0.0)

        self.pose_detector.error = ValueError("bad input")
        self.set_pose(yaw=50.0)
        observations = self.engine.process_frame(self.frame())

        self.assertIsNone(observations["head_pose"])
        self.assertEqual(self.logger.head_events(), [])

        self.pose_detector.error = None
        self.engine.process_frame(self.frame())

        self.assertEqual(len(self.logger.head_events()), 1)

    def test_face_count_events_still_work_during_failure(self):
        self.pose_detector.error = ValueError("bad input")
        self.set_pose()

        self.faces.faces = []
        self.engine.process_frame(self.frame())

        self.faces.faces = [{"bbox": (0, 0, 10, 10), "confidence": 0.9}]
        observations = self.engine.process_frame(self.frame())

        self.assertIsNone(observations["head_pose"])
        self.assertEqual(
            self.engine.calibration_progress["samples"], 0
        )

        self.faces.faces = [
            {"bbox": (0, 0, 10, 10), "confidence": 0.9},
            {"bbox": (20, 0, 30, 10), "confidence": 0.8}
        ]
        self.engine.process_frame(self.frame())

        event_types = [
            event["event_type"] for event in self.logger.events
        ]
        self.assertIn("NO_FACE_DETECTED", event_types)
        self.assertIn("MULTIPLE_FACES", event_types)

    def test_successful_pose_output_unchanged(self):
        self.calibrate(yaw=0.0)

        self.set_pose(yaw=50.0)
        observations = self.engine.process_frame(self.frame())

        self.assertIsNotNone(observations["head_pose"])
        self.assertAlmostEqual(
            observations["head_pose"]["relative_yaw"], 50.0
        )
        self.assertEqual(len(self.logger.head_events()), 1)

    def test_unexpected_attribute_error_still_escapes(self):
        self.pose_detector.error = AttributeError("programming bug")
        self.set_pose()

        with self.assertRaises(AttributeError):
            self.engine.process_frame(self.frame())


class FaceDetectionIsolationTests(EngineTestCase):
    """Stage 6.4.4-B: a detection failure is unknown, not zero faces."""

    def assert_unknown_observation(self, observations):
        self.assertIsNone(observations["face_count"])
        self.assertIsNone(observations["head_pose"])
        self.assertIsNone(observations["gaze"])
        calibration = observations["calibration"]
        self.assertEqual(set(calibration), {
            "state", "samples", "required", "remaining", "calibrated"
        })

    def test_value_error_produces_unknown_face_count(self):
        self.faces.error = ValueError("bad frame")

        observations = self.engine.process_frame(self.frame())

        self.assert_unknown_observation(observations)

    def test_runtime_error_produces_unknown_face_count(self):
        self.faces.error = RuntimeError("detector failed")

        observations = self.engine.process_frame(self.frame())

        self.assert_unknown_observation(observations)

    def test_cv2_error_produces_unknown_face_count(self):
        self.faces.error = cv2.error("detector failed")

        observations = self.engine.process_frame(self.frame())

        self.assert_unknown_observation(observations)

    def test_failed_detection_logs_no_face_count_event(self):
        self.faces.error = ValueError("bad frame")
        self.engine.process_frame(self.frame())

        event_types = [e["event_type"] for e in self.logger.events]
        self.assertNotIn("NO_FACE_DETECTED", event_types)
        self.assertNotIn("MULTIPLE_FACES", event_types)

    def test_failed_detection_does_not_call_pose_or_gaze(self):
        self.faces.error = ValueError("bad frame")
        self.set_pose()

        self.engine.process_frame(self.frame())

        self.assertEqual(self.pose_detector.estimate_calls, 0)
        self.assertEqual(self.gaze.estimate_calls, 0)

    def test_failed_detection_updates_nothing(self):
        self.collect(10, yaw=0.0)
        self.assertEqual(
            self.engine.calibration_progress["samples"], 10)

        # Seed an active no-face episode and a head episode baseline state.
        self.faces.faces = []
        self.engine.process_frame(self.frame())
        self.assertTrue(
            self.engine.previous_states.get("NO_FACE_DETECTED"))

        states_before = dict(self.engine.previous_states)
        times_before = dict(self.engine.last_event_times)
        samples_before = self.engine.calibration_progress["samples"]
        events_before = len(self.logger.events)

        self.faces.error = RuntimeError("detector failed")
        self.set_pose(yaw=50.0)
        observations = self.engine.process_frame(self.frame())

        self.assert_unknown_observation(observations)
        self.assertEqual(self.engine.previous_states, states_before)
        self.assertEqual(self.engine.last_event_times, times_before)
        self.assertEqual(
            self.engine.calibration_progress["samples"],
            samples_before)
        self.assertEqual(len(self.logger.events), events_before)
        self.assertEqual(self.pose_detector.estimate_calls, 10)
        self.assertEqual(self.gaze.estimate_calls, 10)

    def test_zero_faces_still_logs_no_face_event(self):
        self.faces.faces = []

        observations = self.engine.process_frame(self.frame())

        self.assertEqual(observations["face_count"], 0)
        self.assertIsNone(observations["head_pose"])
        self.assertIsNone(observations["gaze"])
        event_types = [e["event_type"] for e in self.logger.events]
        self.assertEqual(event_types.count("NO_FACE_DETECTED"), 1)

    def test_one_face_preserves_normal_processing(self):
        self.set_pose(yaw=0.0)

        observations = self.engine.process_frame(self.frame())

        self.assertEqual(observations["face_count"], 1)
        self.assertIsNotNone(observations["head_pose"])
        self.assertEqual(self.pose_detector.estimate_calls, 1)
        self.assertEqual(self.gaze.estimate_calls, 1)
        self.assertEqual(
            self.engine.calibration_progress["samples"], 1)

    def test_multiple_faces_preserves_existing_behavior(self):
        self.faces.faces = [
            {"bbox": (0, 0, 10, 10), "confidence": 0.9},
            {"bbox": (20, 0, 30, 10), "confidence": 0.8}
        ]
        self.set_pose()

        observations = self.engine.process_frame(self.frame())

        self.assertEqual(observations["face_count"], 2)
        self.assertIsNone(observations["head_pose"])
        self.assertIsNone(observations["gaze"])
        self.assertEqual(self.pose_detector.estimate_calls, 0)
        self.assertEqual(self.gaze.estimate_calls, 0)
        event_types = [e["event_type"] for e in self.logger.events]
        self.assertIn("MULTIPLE_FACES", event_types)

    def test_attribute_error_still_propagates(self):
        self.faces.error = AttributeError("programming bug")

        with self.assertRaises(AttributeError):
            self.engine.process_frame(self.frame())


class FaceLoggingIsolationTests(EngineTestCase):
    """Stage 6.4.4-D: a face-count logging failure must not stop
    head-pose, gaze, or calibration processing for the frame."""

    def face_events(self, event_type):
        return [
            event for event in self.logger.events
            if event["event_type"] == event_type
        ]

    def test_oserror_no_face_logging_still_runs_pose_and_gaze(self):
        # setUp has one face, so NO_FACE and MULTIPLE are inactive and
        # make no write attempt. A failing logger proves nothing here.
        # Zero faces make NO_FACE active and attempt one write.
        self.faces.faces = []
        self.set_pose()
        attempts = []
        events_at_pose = []

        def failing_logger(**kwargs):
            attempts.append(kwargs)
            raise OSError("disk write failed")

        original_estimate = self.pose_detector.estimate

        def recording_estimate(frame):
            events_at_pose.append(len(self.logger.events))
            return original_estimate(frame)

        self.pose_detector.estimate = recording_estimate
        self.addCleanup(setattr, self.pose_detector, "estimate",
                        original_estimate)

        with patch.object(self.logger, "log_event",
                          side_effect=failing_logger):
            observations = self.engine.process_frame(self.frame())

        self.pose_detector.estimate = original_estimate

        self.assertEqual(len(attempts), 1)
        self.assertEqual(attempts[0]["event_type"], "NO_FACE_DETECTED")
        self.assertEqual(observations["face_count"], 0)
        # Pose/gaze run only in the one-face branch, so they cannot
        # run on a zero-face frame. The observation is complete and
        # the failed write did not mark the episode reported.
        self.assertIsNone(observations["head_pose"])
        self.assertIsNone(observations["gaze"])
        self.assertFalse(
            self.engine.previous_states.get("NO_FACE_DETECTED"))
        self.assertNotIn(
            "NO_FACE_DETECTED", self.engine.last_event_times)

    def test_oserror_one_face_frame_still_runs_pose_and_gaze(self):
        # One face: face-count calls are inactive (no live write).
        # With a logger that always fails, the frame must still run
        # head pose, gaze, and calibration sample collection. The
        # failing logger is attached to prove the frame survives;
        # the live write paths are covered by the NO_FACE and
        # MULTIPLE tests below.
        expected_gaze = {
            "left_eye": {"horizontal": 0.5, "vertical": 0.5},
            "right_eye": {"horizontal": 0.3, "vertical": 0.3},
            "average": {"horizontal": 0.4, "vertical": 0.4}
        }
        self.gaze.result = expected_gaze
        self.set_pose(yaw=0.0)

        def failing_logger(**kwargs):
            raise OSError("disk write failed")

        with patch.object(self.logger, "log_event",
                          side_effect=failing_logger):
            observations = self.engine.process_frame(self.frame())

        self.assertIsNotNone(observations["head_pose"])
        self.assertEqual(observations["gaze"], expected_gaze)
        self.assertEqual(
            self.engine.calibration_progress["samples"], 1)

    def test_value_error_face_logging_still_runs_pose_and_gaze_path(self):
        # Drive the live MULTIPLE write failure (two faces), then
        # a one-face frame with the same failing logger, to show
        # the pose/gaze path is independent of the logging failure.
        self.faces.faces = [
            {"bbox": (0, 0, 10, 10), "confidence": 0.9},
            {"bbox": (20, 0, 30, 10), "confidence": 0.8}
        ]
        self.set_pose()
        attempts = []

        def failing_logger(**kwargs):
            attempts.append(kwargs)
            raise ValueError("bad logger value")

        expected_gaze = {
            "left_eye": {"horizontal": 0.5, "vertical": 0.5},
            "right_eye": {"horizontal": 0.3, "vertical": 0.3},
            "average": {"horizontal": 0.4, "vertical": 0.4}
        }
        self.gaze.result = expected_gaze

        with patch.object(self.logger, "log_event",
                          side_effect=failing_logger):
            obs_multi = self.engine.process_frame(self.frame())

            self.faces.faces = [{"bbox": (0, 0, 10, 10),
                                  "confidence": 0.9}]
            self.set_pose(yaw=0.0)
            obs_one = self.engine.process_frame(self.frame())

        self.assertEqual(obs_multi["face_count"], 2)
        self.assertEqual(len(attempts), 1)
        self.assertEqual(attempts[0]["event_type"], "MULTIPLE_FACES")
        self.assertFalse(
            self.engine.previous_states.get("MULTIPLE_FACES"))
        self.assertNotIn(
            "MULTIPLE_FACES", self.engine.last_event_times)
        self.assertIsNotNone(obs_one["head_pose"])
        self.assertEqual(obs_one["gaze"], expected_gaze)
        self.assertEqual(
            self.engine.calibration_progress["samples"], 1)

    def test_failed_logging_does_not_mark_reported(self):
        self.faces.faces = []

        def failing_logger(**kwargs):
            raise OSError("disk write failed")

        with patch.object(self.logger, "log_event",
                          side_effect=failing_logger):
            self.engine.process_frame(self.frame())

        self.assertEqual(self.face_events("NO_FACE_DETECTED"), [])
        self.assertFalse(
            self.engine.previous_states.get("NO_FACE_DETECTED"))
        self.assertNotIn(
            "NO_FACE_DETECTED", self.engine.last_event_times)

    def test_failed_event_retried_and_logged_once(self):
        self.faces.faces = []

        def failing_logger(**kwargs):
            raise OSError("disk write failed")

        with patch.object(self.logger, "log_event",
                          side_effect=failing_logger):
            self.engine.process_frame(self.frame())

        self.assertEqual(self.face_events("NO_FACE_DETECTED"), [])

        # Logger healthy again: the still-active episode retries.
        self.engine.process_frame(self.frame())
        self.assertEqual(len(self.face_events("NO_FACE_DETECTED")), 1)
        self.assertTrue(
            self.engine.previous_states.get("NO_FACE_DETECTED"))

        # Still active: no duplicate.
        self.engine.process_frame(self.frame())
        self.assertEqual(len(self.face_events("NO_FACE_DETECTED")), 1)

    def test_cooldown_unchanged_after_failed_logging(self):
        clock = patch(
            "monitoring.monitoring_engine.time.monotonic"
        ).start()
        self.addCleanup(patch.stopall)

        def failing_logger(**kwargs):
            raise OSError("disk write failed")

        clock.return_value = 100.0
        self.faces.faces = []
        with patch.object(self.logger, "log_event",
                          side_effect=failing_logger):
            self.engine.process_frame(self.frame())

        self.assertEqual(self.face_events("NO_FACE_DETECTED"), [])
        self.assertNotIn(
            "NO_FACE_DETECTED", self.engine.last_event_times)

        # Successful retry starts the cooldown at this frame.
        clock.return_value = 101.0
        self.engine.process_frame(self.frame())
        self.assertEqual(len(self.face_events("NO_FACE_DETECTED")), 1)
        self.assertEqual(
            self.engine.last_event_times["NO_FACE_DETECTED"], 101.0)

        # Inactive frame resets the episode state.
        clock.return_value = 102.0
        self.faces.faces = [{"bbox": (0, 0, 10, 10),
                              "confidence": 0.9}]
        self.set_pose()
        self.engine.process_frame(self.frame())

        # Active again inside cooldown: deferred, not logged.
        clock.return_value = 103.0
        self.faces.faces = []
        self.engine.process_frame(self.frame())
        self.assertEqual(len(self.face_events("NO_FACE_DETECTED")), 1)

        # After cooldown: logged once more.
        clock.return_value = 106.0
        self.engine.process_frame(self.frame())
        self.assertEqual(len(self.face_events("NO_FACE_DETECTED")), 2)

    def test_unexpected_logger_exception_still_propagates(self):
        self.faces.faces = []

        def failing_logger(**kwargs):
            raise AttributeError("programming bug")

        with patch.object(self.logger, "log_event",
                          side_effect=failing_logger):
            with self.assertRaises(AttributeError):
                self.engine.process_frame(self.frame())

        self.assertFalse(
            self.engine.previous_states.get("NO_FACE_DETECTED"))

    def test_head_pose_event_logging_unchanged(self):
        # Stage 7.1-A2 supersedes Stage 6.4.4-D here: a recoverable
        # head-event logging failure is now isolated like face-count.
        # The write failure does not mark the episode reported.
        self.calibrate(yaw=0.0)
        self.set_pose(yaw=50.0)

        def failing_logger(**kwargs):
            raise OSError("disk write failed")

        with patch.object(self.logger, "log_event",
                          side_effect=failing_logger):
            observations = self.engine.process_frame(self.frame())
        self.assertIsNotNone(observations["head_pose"])
        self.assertFalse(
            self.engine.previous_states.get(
                "HEAD_ORIENTATION_CHANGE"))
        self.assertNotIn(
            "HEAD_ORIENTATION_CHANGE", self.engine.last_event_times)


class HeadLoggingIsolationTests(EngineTestCase):
    """Stage 7.1-A2: a head-event logging failure must not stop
    the frame; the event retries and logs exactly once."""

    def test_failed_head_logging_returns_complete_observation(self):
        self.calibrate(yaw=0.0)
        expected_gaze = {"average": {"horizontal": 0.4,
                                      "vertical": 0.4}}
        self.gaze.result = expected_gaze
        self.set_pose(yaw=50.0)

        def failing_logger(**kwargs):
            raise OSError("disk write failed")

        with patch.object(self.logger, "log_event",
                          side_effect=failing_logger):
            observations = self.engine.process_frame(self.frame())

        self.assertEqual(observations["face_count"], 1)
        self.assertIsNotNone(observations["head_pose"])
        self.assertAlmostEqual(
            observations["head_pose"]["relative_yaw"], 50.0)
        self.assertEqual(observations["gaze"], expected_gaze)
        self.assertIn("calibration", observations)
        self.assertTrue(observations["calibration"]["calibrated"])

    def test_failed_head_event_retried_and_logged_once(self):
        self.calibrate(yaw=0.0)
        self.set_pose(yaw=50.0)

        def failing_logger(**kwargs):
            raise OSError("disk write failed")

        with patch.object(self.logger, "log_event",
                          side_effect=failing_logger):
            self.engine.process_frame(self.frame())

        self.assertEqual(self.logger.head_events(), [])
        self.assertFalse(
            self.engine.previous_states.get("HEAD_ORIENTATION_CHANGE"))

        # Logger healthy again: still-active episode retries once.
        self.engine.process_frame(self.frame())
        self.assertEqual(len(self.logger.head_events()), 1)
        self.assertTrue(
            self.engine.previous_states.get("HEAD_ORIENTATION_CHANGE"))

        # Still active: no duplicate.
        self.engine.process_frame(self.frame())
        self.assertEqual(len(self.logger.head_events()), 1)

    def test_cooldown_starts_at_successful_retry(self):
        self.calibrate(yaw=0.0)
        clock = patch(
            "monitoring.monitoring_engine.time.monotonic"
        ).start()
        self.addCleanup(patch.stopall)

        def failing_logger(**kwargs):
            raise OSError("disk write failed")

        clock.return_value = 100.0
        self.set_pose(yaw=50.0)
        with patch.object(self.logger, "log_event",
                          side_effect=failing_logger):
            self.engine.process_frame(self.frame())

        self.assertNotIn(
            "HEAD_ORIENTATION_CHANGE", self.engine.last_event_times)

        # Successful retry starts the cooldown at this frame.
        clock.return_value = 101.0
        self.engine.process_frame(self.frame())
        self.assertEqual(len(self.logger.head_events()), 1)
        self.assertEqual(
            self.engine.last_event_times["HEAD_ORIENTATION_CHANGE"],
            101.0)

        # Inactive frame resets the episode state.
        clock.return_value = 102.0
        self.set_pose(yaw=0.0)
        self.engine.process_frame(self.frame())

        # Active again inside cooldown: deferred, not logged.
        clock.return_value = 103.0
        self.set_pose(yaw=50.0)
        self.engine.process_frame(self.frame())
        self.assertEqual(len(self.logger.head_events()), 1)

        # After cooldown: logged once more.
        clock.return_value = 106.0
        self.engine.process_frame(self.frame())
        self.assertEqual(len(self.logger.head_events()), 2)

    def test_value_error_head_logging_is_isolated(self):
        self.calibrate(yaw=0.0)
        self.set_pose(yaw=50.0)

        def failing_logger(**kwargs):
            raise ValueError("bad logger value")

        with patch.object(self.logger, "log_event",
                          side_effect=failing_logger):
            observations = self.engine.process_frame(self.frame())

        self.assertIsNotNone(observations["head_pose"])
        self.assertFalse(
            self.engine.previous_states.get(
                "HEAD_ORIENTATION_CHANGE"))
        self.assertEqual(self.logger.head_events(), [])

        # Healthy logger: retry logs exactly once.
        self.engine.process_frame(self.frame())
        self.assertEqual(len(self.logger.head_events()), 1)

    def test_csv_schema_error_head_logging_is_isolated(self):
        from monitoring.event_logger import CSVSchemaError

        self.calibrate(yaw=0.0)
        self.set_pose(yaw=50.0)

        def failing_logger(**kwargs):
            raise CSVSchemaError("incompatible header")

        with patch.object(self.logger, "log_event",
                          side_effect=failing_logger):
            observations = self.engine.process_frame(self.frame())

        self.assertIsNotNone(observations["head_pose"])
        self.assertFalse(
            self.engine.previous_states.get(
                "HEAD_ORIENTATION_CHANGE"))

        self.engine.process_frame(self.frame())
        self.assertEqual(len(self.logger.head_events()), 1)

    def test_attribute_error_head_logging_still_propagates(self):
        self.calibrate(yaw=0.0)
        self.set_pose(yaw=50.0)

        def failing_logger(**kwargs):
            raise AttributeError("programming bug")

        with patch.object(self.logger, "log_event",
                          side_effect=failing_logger):
            with self.assertRaises(AttributeError):
                self.engine.process_frame(self.frame())

        self.assertFalse(
            self.engine.previous_states.get(
                "HEAD_ORIENTATION_CHANGE"))


class RecordedEventsTests(EngineTestCase):
    """Stage 7.1-B2: recorded_events lists only successful writes."""

    def test_successful_head_write_is_recorded(self):
        self.calibrate(yaw=0.0)
        self.set_pose(yaw=50.0)
        observations = self.engine.process_frame(self.frame())
        self.assertEqual(
            observations["recorded_events"],
            ["HEAD_ORIENTATION_CHANGE"])
        self.assertEqual(len(self.logger.head_events()), 1)

    def test_failed_head_write_is_not_recorded(self):
        self.calibrate(yaw=0.0)
        self.set_pose(yaw=50.0)

        def failing_logger(**kwargs):
            raise OSError("disk write failed")

        with patch.object(self.logger, "log_event",
                          side_effect=failing_logger):
            observations = self.engine.process_frame(self.frame())
        self.assertEqual(observations["recorded_events"], [])
        self.assertIsNotNone(observations["head_pose"])
        self.assertEqual(self.logger.head_events(), [])

    def test_retry_reports_only_on_successful_frame(self):
        self.calibrate(yaw=0.0)
        self.set_pose(yaw=50.0)

        def failing_logger(**kwargs):
            raise ValueError("bad logger value")

        with patch.object(self.logger, "log_event",
                          side_effect=failing_logger):
            failed = self.engine.process_frame(self.frame())
        self.assertEqual(failed["recorded_events"], [])

        retried = self.engine.process_frame(self.frame())
        self.assertEqual(
            retried["recorded_events"],
            ["HEAD_ORIENTATION_CHANGE"])

        again = self.engine.process_frame(self.frame())
        self.assertEqual(again["recorded_events"], [])
        self.assertEqual(len(self.logger.head_events()), 1)

    def test_cooldown_suppression_is_not_recorded(self):
        self.calibrate(yaw=0.0)
        clock = patch(
            "monitoring.monitoring_engine.time.monotonic"
        ).start()
        self.addCleanup(patch.stopall)

        clock.return_value = 100.0
        self.set_pose(yaw=50.0)
        first = self.engine.process_frame(self.frame())
        self.assertEqual(
            first["recorded_events"],
            ["HEAD_ORIENTATION_CHANGE"])

        clock.return_value = 101.0
        self.set_pose(yaw=0.0)
        self.engine.process_frame(self.frame())

        clock.return_value = 102.0
        self.set_pose(yaw=50.0)
        deferred = self.engine.process_frame(self.frame())
        self.assertEqual(deferred["recorded_events"], [])
        self.assertEqual(len(self.logger.head_events()), 1)

        clock.return_value = 105.0
        retried = self.engine.process_frame(self.frame())
        self.assertEqual(
            retried["recorded_events"],
            ["HEAD_ORIENTATION_CHANGE"])
        self.assertEqual(len(self.logger.head_events()), 2)

    def test_face_count_success_and_failure(self):
        face = {"bbox": (0, 0, 10, 10), "confidence": 0.9}
        other = {"bbox": (20, 0, 30, 10), "confidence": 0.8}

        self.faces.faces = []
        no_face = self.engine.process_frame(self.frame())
        self.assertEqual(
            no_face["recorded_events"], ["NO_FACE_DETECTED"])

        self.faces.faces = [face, other]
        multiple = self.engine.process_frame(self.frame())
        self.assertEqual(
            multiple["recorded_events"], ["MULTIPLE_FACES"])

        def failing_logger(**kwargs):
            raise OSError("disk write failed")

        self.faces.faces = [face]
        self.set_pose(yaw=0.0)
        self.engine.process_frame(self.frame())

        with patch.object(self.logger, "log_event",
                          side_effect=failing_logger):
            self.faces.faces = []
            failed_no_face = self.engine.process_frame(self.frame())
        self.assertEqual(failed_no_face["recorded_events"], [])

        with patch.object(self.logger, "log_event",
                          side_effect=failing_logger):
            self.faces.faces = [face, other]
            failed_multiple = self.engine.process_frame(self.frame())
        self.assertEqual(failed_multiple["recorded_events"], [])

    def test_every_return_path_has_recorded_events(self):
        face = {"bbox": (0, 0, 10, 10), "confidence": 0.9}
        other = {"bbox": (20, 0, 30, 10), "confidence": 0.8}

        self.faces.error = ValueError("bad frame")
        unknown = self.engine.process_frame(self.frame())
        self.assertIn("recorded_events", unknown)
        self.assertEqual(unknown["recorded_events"], [])
        self.assertIsNone(unknown["face_count"])
        self.faces.error = None

        self.faces.faces = []
        zero = self.engine.process_frame(self.frame())
        self.assertEqual(zero["recorded_events"], ["NO_FACE_DETECTED"])

        self.faces.faces = [face, other]
        multiple = self.engine.process_frame(self.frame())
        self.assertEqual(
            multiple["recorded_events"], ["MULTIPLE_FACES"])

        self.faces.faces = [face]
        self.set_pose(yaw=0.0)
        normal = self.engine.process_frame(self.frame())
        self.assertIn("recorded_events", normal)
        self.assertEqual(normal["recorded_events"], [])

        self.calibrate(yaw=0.0)
        self.set_pose(yaw=50.0)
        turned = self.engine.process_frame(self.frame())
        self.assertEqual(
            turned["recorded_events"],
            ["HEAD_ORIENTATION_CHANGE"])

    def test_recorded_events_list_is_fresh_each_frame(self):
        self.set_pose(yaw=0.0)
        first = self.engine.process_frame(self.frame())
        second = self.engine.process_frame(self.frame())
        self.assertIsNot(
            first["recorded_events"], second["recorded_events"])

    def test_attribute_error_still_propagates(self):
        self.calibrate(yaw=0.0)
        self.set_pose(yaw=50.0)

        def failing_logger(**kwargs):
            raise AttributeError("programming bug")

        with patch.object(self.logger, "log_event",
                          side_effect=failing_logger):
            with self.assertRaises(AttributeError):
                self.engine.process_frame(self.frame())
        self.assertFalse(
            self.engine.previous_states.get(
                "HEAD_ORIENTATION_CHANGE"))


class CleanupStub:
    """Detector stand-in that records close calls in a shared log."""

    def __init__(self, name, log, error=None):
        self.name = name
        self.log = log
        self.error = error
        self.close_calls = 0

    def close(self):
        self.close_calls += 1
        self.log.append(self.name)
        if self.error is not None:
            raise self.error

    # Engine construction calls these on the head-pose detector.
    def start_calibration(self):
        pass


class EngineCleanupTests(EngineTestCase):
    """Stage 7.1-C2: close() isolates per-detector failures."""

    def make_cleanup_engine(self, face_error=None, head_error=None,
                            gaze_error=None):
        log = []
        face = CleanupStub("face", log, face_error)
        head = CleanupStub("head", log, head_error)
        gaze = CleanupStub("gaze", log, gaze_error)
        engine = MonitoringEngine(
            face_detector=face,
            head_pose_detector=head,
            gaze_detector=gaze,
            event_logger=self.logger,
            head_movement_threshold=25.0
        )
        return engine, face, head, gaze, log

    def test_all_detectors_close_in_order(self):
        engine, face, head, gaze, log = self.make_cleanup_engine()
        self.assertFalse(engine._closed)
        engine.close()
        self.assertEqual(log, ["face", "head", "gaze"])
        self.assertEqual(face.close_calls, 1)
        self.assertEqual(head.close_calls, 1)
        self.assertEqual(gaze.close_calls, 1)
        self.assertTrue(engine._closed)

    def test_face_failure_still_closes_head_and_gaze(self):
        engine, face, head, gaze, log = self.make_cleanup_engine(
            face_error=RuntimeError("face close failed"))
        engine.close()
        self.assertEqual(log, ["face", "head", "gaze"])
        self.assertEqual(head.close_calls, 1)
        self.assertEqual(gaze.close_calls, 1)

    def test_head_failure_still_closes_gaze(self):
        engine, face, head, gaze, log = self.make_cleanup_engine(
            head_error=OSError("head close failed"))
        engine.close()
        self.assertEqual(log, ["face", "head", "gaze"])
        self.assertEqual(gaze.close_calls, 1)

    def test_gaze_failure_does_not_escape(self):
        engine, face, head, gaze, log = self.make_cleanup_engine(
            gaze_error=ValueError("gaze close failed"))
        engine.close()
        self.assertEqual(log, ["face", "head", "gaze"])
        self.assertEqual(face.close_calls, 1)
        self.assertEqual(head.close_calls, 1)

    def test_second_close_does_nothing(self):
        engine, face, head, gaze, log = self.make_cleanup_engine()
        engine.close()
        engine.close()
        self.assertEqual(log, ["face", "head", "gaze"])
        self.assertEqual(face.close_calls, 1)
        self.assertEqual(head.close_calls, 1)
        self.assertEqual(gaze.close_calls, 1)

    def test_repeated_close_attempts_each_detector_exactly_once(self):
        engine, face, head, gaze, log = self.make_cleanup_engine(
            face_error=RuntimeError("face close failed"))
        engine.close()
        engine.close()
        engine.close()
        self.assertEqual(face.close_calls, 1)
        self.assertEqual(head.close_calls, 1)
        self.assertEqual(gaze.close_calls, 1)

    def test_attribute_error_is_isolated(self):
        engine, face, head, gaze, log = self.make_cleanup_engine(
            head_error=AttributeError("programming bug"))
        engine.close()
        self.assertEqual(log, ["face", "head", "gaze"])
        self.assertEqual(gaze.close_calls, 1)

    def test_keyboard_interrupt_is_not_swallowed(self):
        engine, face, head, gaze, log = self.make_cleanup_engine(
            face_error=KeyboardInterrupt())
        with self.assertRaises(KeyboardInterrupt):
            engine.close()
        # The interrupt stops cleanup at the failing detector.
        # The engine is already marked closed, so a retry is a no-op
        # and cannot leave confusing half-closed state behind.
        self.assertEqual(log, ["face"])
        self.assertTrue(engine._closed)
        engine.close()
        self.assertEqual(log, ["face"])
        self.assertEqual(head.close_calls, 0)
        self.assertEqual(gaze.close_calls, 0)


class FailingConstructorStub:
    """Stand-in whose constructor always fails."""

    def __init__(self):
        raise RuntimeError("constructor failed")


class PartialConstructionCleanupTests(EngineTestCase):
    """Stage 8.3-C: a failed detector constructor closes earlier ones."""

    def make_close_stub(self, log, name, error=None):
        stub = CleanupStub(name, log, error)
        return stub

    def test_first_constructor_failure_closes_nothing(self):
        log = []
        head = self.make_close_stub(log, "head")
        gaze = self.make_close_stub(log, "gaze")
        with patch(
            "monitoring.monitoring_engine.FaceDetector",
            FailingConstructorStub,
        ):
            with self.assertRaises(RuntimeError) as caught:
                MonitoringEngine(
                    head_pose_detector=head,
                    gaze_detector=gaze,
                    event_logger=self.logger,
                )
        self.assertEqual(str(caught.exception), "constructor failed")
        self.assertEqual(log, [])
        self.assertEqual(head.close_calls, 0)
        self.assertEqual(gaze.close_calls, 0)

    def test_second_constructor_failure_closes_first_detector(self):
        log = []
        face = self.make_close_stub(log, "face")
        gaze = self.make_close_stub(log, "gaze")
        with patch(
            "monitoring.monitoring_engine.HeadPoseDetector",
            FailingConstructorStub,
        ):
            with self.assertRaises(RuntimeError) as caught:
                # Engine calls start_calibration() only after all
                # detectors exist, so a failing head constructor
                # never reaches the stub's missing methods.
                MonitoringEngine(
                    face_detector=face,
                    gaze_detector=gaze,
                    event_logger=self.logger,
                )
        self.assertEqual(str(caught.exception), "constructor failed")
        self.assertEqual(log, ["face"])
        self.assertEqual(face.close_calls, 1)
        self.assertEqual(gaze.close_calls, 0)

    def test_third_constructor_failure_closes_both_earlier_detectors(self):
        log = []
        face = self.make_close_stub(log, "face")
        head = self.make_close_stub(log, "head")
        with patch(
            "monitoring.monitoring_engine.GazeDetector",
            FailingConstructorStub,
        ):
            with self.assertRaises(RuntimeError) as caught:
                MonitoringEngine(
                    face_detector=face,
                    head_pose_detector=head,
                    event_logger=self.logger,
                )
        self.assertEqual(str(caught.exception), "constructor failed")
        self.assertEqual(log, ["face", "head"])
        self.assertEqual(face.close_calls, 1)
        self.assertEqual(head.close_calls, 1)

    def test_cleanup_failure_still_closes_rest_and_reraises_original(self):
        log = []
        face = self.make_close_stub(
            log, "face", RuntimeError("face close failed"))
        head = self.make_close_stub(log, "head")
        with patch(
            "monitoring.monitoring_engine.GazeDetector",
            FailingConstructorStub,
        ):
            with self.assertRaises(RuntimeError) as caught:
                MonitoringEngine(
                    face_detector=face,
                    head_pose_detector=head,
                    event_logger=self.logger,
                )
        # The original constructor error wins, not the cleanup error.
        self.assertEqual(str(caught.exception), "constructor failed")
        self.assertEqual(log, ["face", "head"])
        self.assertEqual(head.close_calls, 1)

    def test_successful_construction_builds_all_detectors(self):
        log = []
        face = self.make_close_stub(log, "face")
        head = self.make_close_stub(log, "head")
        gaze = self.make_close_stub(log, "gaze")
        engine = MonitoringEngine(
            face_detector=face,
            head_pose_detector=head,
            gaze_detector=gaze,
            event_logger=self.logger,
        )
        self.assertIs(engine.face_detector, face)
        self.assertIs(engine.head_pose_detector, head)
        self.assertIs(engine.gaze_detector, gaze)
        self.assertIs(engine.event_logger, self.logger)
        self.assertFalse(engine._closed)
        agents_order = engine.previous_states
        self.assertIn("HEAD_ORIENTATION_CHANGE", agents_order)
        self.assertEqual(log, [])


class StructuredEventRecordSinkTests(EngineTestCase):
    """Stage 8.3-K: structured record handoff after a CSV write."""

    TWO_FACES = [
        {"bbox": (0, 0, 10, 10), "confidence": 0.9},
        {"bbox": (20, 0, 30, 10), "confidence": 0.8},
    ]

    def make_engine_with_sink(self, sink):
        return MonitoringEngine(
            face_detector=self.faces,
            head_pose_detector=self.pose_detector,
            gaze_detector=self.gaze,
            event_logger=self.logger,
            event_sink=sink,
            head_movement_threshold=25.0,
        )

    def assert_record_shape(self, record):
        self.assertIsInstance(record, StructuredEventRecord)
        self.assertIsInstance(record.id, str)
        self.assertEqual(str(uuid.UUID(record.id)), record.id)
        self.assertIsNotNone(record.occurred_at.tzinfo)
        self.assertEqual(record.occurred_at.utcoffset(), timedelta(0))
        self.assertEqual(record.occurred_at.tzinfo, timezone.utc)

    def test_no_sink_engine_behaves_as_before(self):
        self.assertIsNone(self.engine.event_sink)
        self.assertEqual(self.engine.snapshot_sink_failures(), [])
        self.assertEqual(self.engine.sink_failure_total_count, 0)
        self.assertEqual(self.engine.sink_failure_dropped_count, 0)
        self.assertEqual(self.engine.retained_sink_failure_count, 0)
        self.faces.faces = []
        observations = self.engine.process_frame(self.frame())
        self.assertEqual(observations["recorded_events"], ["NO_FACE_DETECTED"])
        self.assertEqual(len(self.logger.events), 1)
        self.assertEqual(self.engine.snapshot_sink_failures(), [])

    def test_no_face_record_matches_csv_event(self):
        sink = RecordingSink()
        engine = self.make_engine_with_sink(sink)
        self.faces.faces = []
        engine.process_frame(self.frame())
        self.assertEqual(len(sink.records), 1)
        record = sink.records[0]
        self.assert_record_shape(record)
        self.assertEqual(record.event_type, "NO_FACE_DETECTED")
        self.assertEqual(record.description, "No face detected in the camera frame.")
        self.assertIsNone(record.confidence)
        self.assertEqual(record.face_count, 0)
        csv_event = self.logger.events[0]
        self.assertEqual(record.event_type, csv_event["event_type"])
        self.assertEqual(record.description, csv_event["description"])
        self.assertEqual(record.confidence, csv_event["confidence"])
        self.assertEqual(record.face_count, csv_event["face_count"])

    def test_multiple_faces_record(self):
        sink = RecordingSink()
        engine = self.make_engine_with_sink(sink)
        self.faces.faces = list(self.TWO_FACES)
        engine.process_frame(self.frame())
        self.assertEqual(len(sink.records), 1)
        record = sink.records[0]
        self.assert_record_shape(record)
        self.assertEqual(record.event_type, "MULTIPLE_FACES")
        self.assertEqual(record.description, "Multiple faces detected in the camera frame.")
        self.assertIsNone(record.confidence)
        self.assertEqual(record.face_count, 2)

    def test_head_orientation_record(self):
        sink = RecordingSink()
        engine = self.make_engine_with_sink(sink)
        # Calibrate with this engine, then turn.
        self.set_pose(yaw=0.0)
        for _ in range(30):
            engine.process_frame(self.frame())
        self.assertTrue(engine.is_calibrated)
        sink.records.clear()
        self.logger.events.clear()
        self.set_pose(yaw=50.0)
        observations = engine.process_frame(self.frame())
        self.assertEqual(observations["recorded_events"], ["HEAD_ORIENTATION_CHANGE"])
        self.assertEqual(len(sink.records), 1)
        record = sink.records[0]
        self.assert_record_shape(record)
        self.assertEqual(record.event_type, "HEAD_ORIENTATION_CHANGE")
        self.assertEqual(record.description, "Head orientation is outside the configured range.")
        self.assertIsNone(record.confidence)
        self.assertEqual(record.face_count, 1)

    def test_distinct_events_have_unique_ids(self):
        sink = RecordingSink()
        engine = self.make_engine_with_sink(sink)
        self.faces.faces = []
        engine.process_frame(self.frame())
        self.faces.faces = list(self.TWO_FACES)
        engine.process_frame(self.frame())
        self.assertEqual(len(sink.records), 2)
        self.assertNotEqual(sink.records[0].id, sink.records[1].id)
        for record in sink.records:
            self.assert_record_shape(record)

    def test_csv_write_precedes_sink_delivery(self):
        order = []
        original_log = self.logger.log_event

        def recording_log(*args, **kwargs):
            result = original_log(*args, **kwargs)
            order.append("csv")
            return result

        sink = RecordingSink(order=order)
        engine = self.make_engine_with_sink(sink)
        self.logger.log_event = recording_log
        self.faces.faces = []
        engine.process_frame(self.frame())
        self.assertEqual(order, ["csv", "sink"])

    def test_csv_failure_emits_no_record_and_no_failure_entry(self):
        sink = RecordingSink()
        engine = self.make_engine_with_sink(sink)

        def failing_logger(**kwargs):
            raise OSError("disk write failed")

        self.faces.faces = []
        with patch.object(self.logger, "log_event", side_effect=failing_logger):
            observations = engine.process_frame(self.frame())
        self.assertEqual(sink.records, [])
        self.assertEqual(engine.snapshot_sink_failures(), [])
        self.assertEqual(engine.sink_failure_total_count, 0)
        self.assertEqual(engine.retained_sink_failure_count, 0)
        self.assertEqual(observations["recorded_events"], [])
        self.assertNotIn("NO_FACE_DETECTED", engine.last_event_times)
        # Retry on a later eligible frame emits exactly one record.
        engine.process_frame(self.frame())
        self.assertEqual(len(sink.records), 1)
        self.assertEqual(sink.records[0].event_type, "NO_FACE_DETECTED")

    def test_sink_failure_is_observable_and_csv_still_recorded(self):
        error = RuntimeError("sink unavailable")
        sink = FailingSink(error)
        engine = self.make_engine_with_sink(sink)
        self.faces.faces = []
        with patch("builtins.print") as printer:
            observations = engine.process_frame(self.frame())
        # CSV succeeded and is not retroactively described as failed.
        self.assertEqual(len(self.logger.events), 1)
        self.assertEqual(observations["recorded_events"], ["NO_FACE_DETECTED"])
        self.assertTrue(engine.previous_states.get("NO_FACE_DETECTED"))
        self.assertIn("NO_FACE_DETECTED", engine.last_event_times)
        # Failure is observable, paired with the exact record.
        # Stage 8.3-K2: only compact error text is retained.
        failures = engine.snapshot_sink_failures()
        self.assertEqual(len(failures), 1)
        record = failures[0].record
        self.assertEqual(
            failures[0].error_description, "RuntimeError: sink unavailable")
        self.assert_record_shape(record)
        self.assertEqual(record.event_type, "NO_FACE_DETECTED")
        self.assertEqual(sink.attempts, [record])
        printed = " ".join(str(c) for c in printer.call_args_list)
        self.assertIn("Structured event handoff failed", printed)
        self.assertIn("NO_FACE_DETECTED", printed)
        # No database persistence is claimed by the record itself.
        self.assertEqual(set(record.to_dict()), {"id", "event_type", "description", "confidence", "face_count", "occurred_at"})

    def test_sink_failure_not_retried_as_new_record(self):
        sink = FailingSink()
        engine = self.make_engine_with_sink(sink)
        self.faces.faces = []
        with patch("builtins.print"):
            engine.process_frame(self.frame())
            # Episode already reported for CSV: no duplicate emit.
            engine.process_frame(self.frame())
        self.assertEqual(len(sink.attempts), 1)
        self.assertEqual(len(engine.snapshot_sink_failures()), 1)
        self.assertEqual(engine.sink_failure_total_count, 1)
        self.assertEqual(len(self.logger.events), 1)

    def test_record_is_frozen_and_retry_keeps_identity(self):
        occurred = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)
        record = StructuredEventRecord(
            id=str(uuid.uuid4()), event_type="NO_FACE_DETECTED",
            description="No face detected in the camera frame.",
            confidence=None, face_count=0, occurred_at=occurred,
        )
        with self.assertRaises(FrozenInstanceError):
            record.event_type = "MULTIPLE_FACES"
        retry_dict = record.to_dict()
        self.assertEqual(retry_dict["id"], record.id)
        self.assertEqual(retry_dict["occurred_at"], occurred)

    def test_record_rejects_noncanonical_id_and_naive_time(self):
        occurred = datetime.now(timezone.utc)
        with self.assertRaises(ValueError):
            StructuredEventRecord(
                id=str(uuid.uuid4()).upper(), event_type="NO_FACE_DETECTED",
                description="d", confidence=None, face_count=0,
                occurred_at=occurred,
            )
        with self.assertRaises(ValueError):
            StructuredEventRecord(
                id=str(uuid.uuid4()), event_type="NO_FACE_DETECTED",
                description="d", confidence=None, face_count=0,
                occurred_at=datetime(2026, 12, 15, 10, 0),
            )

    def test_cooldown_still_suppresses_duplicate_records(self):
        sink = RecordingSink()
        engine = self.make_engine_with_sink(sink)
        clock = patch("monitoring.monitoring_engine.time.monotonic").start()
        self.addCleanup(patch.stopall)
        clock.return_value = 100.0
        self.faces.faces = []
        engine.process_frame(self.frame())
        self.assertEqual(len(sink.records), 1)
        clock.return_value = 101.0
        self.faces.faces = [{"bbox": (0, 0, 10, 10), "confidence": 0.9}]
        self.set_pose()
        engine.process_frame(self.frame())
        clock.return_value = 102.0
        self.faces.faces = []
        engine.process_frame(self.frame())
        self.assertEqual(len(sink.records), 1)
        self.assertEqual(len(self.logger.events), 1)
        clock.return_value = 105.0
        engine.process_frame(self.frame())
        self.assertEqual(len(sink.records), 2)
        self.assertEqual(len(self.logger.events), 2)
        self.assertNotEqual(sink.records[0].id, sink.records[1].id)



class BoundedSinkFailureStoreTests(EngineTestCase):
    """Stage 8.3-K2: bounded, thread-safe failure storage."""

    def make_engine(self, sink, capacity=256):
        return MonitoringEngine(
            face_detector=self.faces,
            head_pose_detector=self.pose_detector,
            gaze_detector=self.gaze,
            event_logger=self.logger,
            event_sink=sink,
            sink_failure_capacity=capacity,
            head_movement_threshold=25.0,
            cooldown_seconds=0.0,
        )

    def make_records(self, count):
        return [
            StructuredEventRecord(
                id=str(uuid.uuid4()),
                event_type="NO_FACE_DETECTED",
                description="No face detected in the camera frame.",
                confidence=None, face_count=0,
                occurred_at=datetime.now(timezone.utc),
            )
            for _ in range(count)
        ]

    def retain(self, engine, records, message="sink down"):
        for record in records:
            engine._retain_sink_failure(record, RuntimeError(message))

    def test_failure_retained_with_original_record(self):
        engine = self.make_engine(FailingSink(), capacity=4)
        records = self.make_records(1)
        with patch("builtins.print"):
            self.retain(engine, records)
        failures = engine.snapshot_sink_failures()
        self.assertEqual(len(failures), 1)
        self.assertIs(failures[0].record, records[0])
        self.assertEqual(failures[0].record.id, records[0].id)
        self.assertEqual(failures[0].error_description, "RuntimeError: sink down")
        self.assertIsInstance(failures[0], SinkFailure)

    def test_snapshot_returns_copy_and_does_not_remove(self):
        engine = self.make_engine(FailingSink(), capacity=4)
        records = self.make_records(2)
        with patch("builtins.print"):
            self.retain(engine, records)
        first = engine.snapshot_sink_failures()
        second = engine.snapshot_sink_failures()
        self.assertEqual(first, second)
        self.assertEqual(len(engine.snapshot_sink_failures()), 2)
        self.assertEqual(engine.retained_sink_failure_count, 2)
        # Mutating the returned copy cannot reach the store.
        first.clear()
        first.append("junk")
        self.assertEqual(len(engine.snapshot_sink_failures()), 2)

    def test_acknowledge_removes_only_matching_ids(self):
        engine = self.make_engine(FailingSink(), capacity=4)
        records = self.make_records(3)
        with patch("builtins.print"):
            self.retain(engine, records)
        removed = engine.acknowledge_sink_failures([records[1]])
        self.assertEqual(removed, 1)
        remaining = [f.record.id for f in engine.snapshot_sink_failures()]
        self.assertEqual(remaining, [records[0].id, records[2].id])

    def test_repeated_acknowledgement_is_safe(self):
        engine = self.make_engine(FailingSink(), capacity=4)
        records = self.make_records(2)
        with patch("builtins.print"):
            self.retain(engine, records)
        self.assertEqual(engine.acknowledge_sink_failures(records[:1]), 1)
        self.assertEqual(engine.acknowledge_sink_failures(records[:1]), 0)
        self.assertEqual(engine.acknowledge_sink_failures([]), 0)
        self.assertEqual(engine.retained_sink_failure_count, 1)

    def test_unknown_ids_remove_nothing(self):
        engine = self.make_engine(FailingSink(), capacity=4)
        records = self.make_records(2)
        unknown = self.make_records(1)
        with patch("builtins.print"):
            self.retain(engine, records)
        self.assertEqual(engine.acknowledge_sink_failures(unknown), 0)
        remaining = [f.record.id for f in engine.snapshot_sink_failures()]
        self.assertEqual(remaining, [r.id for r in records])

    def test_storage_never_exceeds_capacity_and_never_drops_oldest(self):
        engine = self.make_engine(FailingSink(), capacity=3)
        records = self.make_records(5)
        with patch("builtins.print"):
            self.retain(engine, records)
        retained = [f.record.id for f in engine.snapshot_sink_failures()]
        self.assertEqual(retained, [r.id for r in records[:3]])
        self.assertEqual(engine.retained_sink_failure_count, 3)

    def test_overflow_increments_dropped_and_total_counters(self):
        engine = self.make_engine(FailingSink(), capacity=2)
        records = self.make_records(4)
        with patch("builtins.print"):
            self.retain(engine, records)
        # Total includes dropped records.
        self.assertEqual(engine.sink_failure_total_count, 4)
        self.assertEqual(engine.sink_failure_dropped_count, 2)
        self.assertEqual(engine.retained_sink_failure_count, 2)

    def test_overflow_emits_visible_warning_with_dropped_id(self):
        engine = self.make_engine(FailingSink(), capacity=1)
        records = self.make_records(2)
        with patch("builtins.print") as printer:
            self.retain(engine, records)
        printed = " ".join(str(c) for c in printer.call_args_list)
        self.assertIn("could not be retained", printed)
        self.assertIn(records[1].id, printed)
        self.assertIn("dropped_total=1", printed)

    def test_zero_capacity_retains_nothing_but_counts(self):
        engine = self.make_engine(FailingSink(), capacity=0)
        records = self.make_records(2)
        with patch("builtins.print") as printer:
            self.retain(engine, records)
        self.assertEqual(engine.snapshot_sink_failures(), [])
        self.assertEqual(engine.sink_failure_total_count, 2)
        self.assertEqual(engine.sink_failure_dropped_count, 2)
        printed = " ".join(str(c) for c in printer.call_args_list)
        self.assertIn("could not be retained", printed)

    def test_exception_objects_and_tracebacks_are_not_retained(self):
        engine = self.make_engine(FailingSink(), capacity=4)
        records = self.make_records(1)

        def raise_and_catch():
            try:
                raise RuntimeError("boom")
            except RuntimeError as error:
                engine._retain_sink_failure(records[0], error)

        with patch("builtins.print"):
            raise_and_catch()
        failure = engine.snapshot_sink_failures()[0]
        self.assertIsInstance(failure.error_description, str)
        self.assertEqual(failure.error_description, "RuntimeError: boom")
        self.assertNotIsInstance(failure.error_description, BaseException)
        self.assertFalse(hasattr(failure.error_description, "__traceback__"))
        self.assertIs(failure.record, records[0])

    def test_invalid_capacity_is_rejected(self):
        for bad in (-1, 1.5, True, "10", None):
            with self.subTest(capacity=bad):
                with self.assertRaises(ValueError):
                    self.make_engine(FailingSink(), capacity=bad)

    def test_default_capacity_is_documented_and_bounded(self):
        self.assertEqual(DEFAULT_SINK_FAILURE_CAPACITY, 256)
        self.assertEqual(self.engine.sink_failure_capacity, 256)

    def test_concurrent_append_snapshot_acknowledge_is_consistent(self):
        # Deterministic: barriers release all threads together, and
        # joins wait for completion. No sleeps, no timing races.
        capacity = 40
        engine = self.make_engine(FailingSink(), capacity=capacity)
        total_a, total_b = 25, 25
        records_a = self.make_records(total_a)
        records_b = self.make_records(total_b)
        start = threading.Barrier(3)
        errors = []

        def appender(records):
            try:
                start.wait(timeout=10)
                for record in records:
                    engine._retain_sink_failure(
                        record, RuntimeError("sink down"))
            except Exception as error:  # pragma: no cover
                errors.append(error)

        def reader():
            try:
                start.wait(timeout=10)
                for _ in range(50):
                    snap = engine.snapshot_sink_failures()
                    ids = [f.record.id for f in snap]
                    if len(ids) != len(set(ids)):
                        errors.append(AssertionError("duplicate ids"))
                    if len(ids) > capacity:
                        errors.append(AssertionError("over capacity"))
                    if snap:
                        engine.acknowledge_sink_failures(
                            [snap[0].record])
            except Exception as error:  # pragma: no cover
                errors.append(error)

        threads = [
            threading.Thread(target=appender, args=(records_a,)),
            threading.Thread(target=appender, args=(records_b,)),
            threading.Thread(target=reader),
        ]
        with patch("builtins.print"):
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=30)
        self.assertEqual(errors, [])
        for thread in threads:
            self.assertFalse(thread.is_alive())
        retained = engine.retained_sink_failure_count
        dropped = engine.sink_failure_dropped_count
        total = engine.sink_failure_total_count
        self.assertEqual(total, total_a + total_b)
        self.assertGreaterEqual(retained, 0)
        self.assertLessEqual(retained, capacity)
        # Every failure is either retained/acknowledged or dropped.
        # Acknowledged entries are gone, so retained + dropped
        # must be <= total, and dropped matches the counter rule:
        # retained never exceeded capacity at any append.
        self.assertLessEqual(retained + dropped, total)
        snap_ids = [f.record.id for f in engine.snapshot_sink_failures()]
        self.assertEqual(len(snap_ids), retained)
        self.assertEqual(len(set(snap_ids)), retained)

    def test_process_frame_failures_use_bounded_store(self):
        # End to end through process_frame with zero cooldown.
        sink = FailingSink()
        engine = self.make_engine(sink, capacity=2)
        self.faces.faces = []
        with patch("builtins.print"):
            for _ in range(3):
                engine.process_frame(self.frame())
                self.faces.faces = [{"bbox": (0, 0, 10, 10), "confidence": 0.9}]
                engine.process_frame(self.frame())
                self.faces.faces = []
        # 3 failed handoffs. Capacity 2 keeps the first two.
        self.assertEqual(engine.sink_failure_total_count, 3)
        self.assertEqual(engine.sink_failure_dropped_count, 1)
        self.assertEqual(engine.retained_sink_failure_count, 2)
        self.assertEqual(len(self.logger.events), 3)


class GazeAwayDetectionTests(EngineTestCase):
    """Sideways eye glances at the browser frame size must be flagged."""

    def set_gaze(self, horizontal, vertical=0.42):
        self.gaze.result = {
            "left_eye": {"horizontal": horizontal, "vertical": vertical},
            "right_eye": {"horizontal": horizontal, "vertical": vertical},
            "average": {"horizontal": horizontal, "vertical": vertical},
        }

    def test_sideways_glance_creates_eye_movement_event(self):
        # 0.6339 is the measured iris position for a sideways glance
        # at 640x480, with the default 0.10 threshold.
        self.set_gaze(0.6339)
        observations = None
        for _ in range(self.engine.gaze_consecutive_frames):
            observations = self.engine.process_frame(self.frame())
        self.assertIn("EYE_MOVEMENT", observations["recorded_events"])
        self.assertEqual(
            self.logger.events[-1]["event_type"], "EYE_MOVEMENT"
        )

    def test_gaze_on_screen_does_not_create_event(self):
        # 0.5018 is the measured frontal iris position at 640x480.
        self.set_gaze(0.5018)
        for _ in range(self.engine.gaze_consecutive_frames + 2):
            observations = self.engine.process_frame(self.frame())
        self.assertEqual(observations["recorded_events"], [])
        self.assertEqual(self.logger.events, [])


if __name__ == "__main__":
    unittest.main()
