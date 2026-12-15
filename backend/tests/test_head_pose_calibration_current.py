import unittest
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

from monitoring.head_pose_detector import (
    CalibrationState,
    HeadPoseDetector
)


def pose(pitch=0.0, yaw=0.0, roll=0.0, **extra):
    data = {
        "pitch": pitch,
        "yaw": yaw,
        "roll": roll,
        "calibrated": False
    }
    data.update(extra)
    return data


class CalibrationTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        # One detector for all tests. It opens MediaPipe, not a camera.
        cls.detector = HeadPoseDetector()

    @classmethod
    def tearDownClass(cls):
        cls.detector.close()

    def setUp(self):
        self.detector.reset_calibration()

    def add_samples(self, count, value=0.0, **extra):
        for _ in range(count):
            accepted = self.detector.add_calibration_sample(
                pose(value, value, value, **extra)
            )
            self.assertTrue(accepted)

    def finish_after(self, count, value=0.0):
        self.add_samples(count, value)
        return self.detector.finish_calibration()


class StateTransitionTests(CalibrationTestCase):

    def test_new_detector_is_idle(self):
        self.assertIs(
            self.detector.calibration_state,
            CalibrationState.IDLE
        )
        self.assertIsNone(self.detector.baseline)
        self.assertFalse(self.detector.is_calibrated)

    def test_start_calibration_moves_to_collecting(self):
        self.detector.start_calibration()

        self.assertIs(
            self.detector.calibration_state,
            CalibrationState.COLLECTING
        )
        self.assertIsNone(self.detector.baseline)

    def test_add_auto_starts_collecting(self):
        accepted = self.detector.add_calibration_sample(pose())

        self.assertTrue(accepted)
        self.assertIs(
            self.detector.calibration_state,
            CalibrationState.COLLECTING
        )

    def test_finish_moves_to_calibrated(self):
        self.finish_after(30, value=4.0)

        self.assertIs(
            self.detector.calibration_state,
            CalibrationState.CALIBRATED
        )
        self.assertTrue(self.detector.is_calibrated)
        self.assertIsNotNone(self.detector.baseline)

    def test_reset_moves_back_to_idle(self):
        self.finish_after(30)
        self.detector.reset_calibration()

        self.assertIs(
            self.detector.calibration_state,
            CalibrationState.IDLE
        )
        self.assertIsNone(self.detector.baseline)
        self.assertEqual(self.detector.calibration_samples, [])

    def test_progress_reports_state_without_internal_samples(self):
        progress = self.detector.calibration_progress()

        self.assertEqual(progress["state"], "IDLE")
        self.assertEqual(progress["samples"], 0)
        self.assertEqual(progress["required"], 30)
        self.assertEqual(progress["remaining"], 30)
        self.assertFalse(progress["calibrated"])

        self.detector.start_calibration()
        self.detector.add_calibration_sample(pose())

        progress = self.detector.calibration_progress()

        self.assertEqual(progress["state"], "COLLECTING")
        self.assertEqual(progress["samples"], 1)
        self.assertEqual(progress["remaining"], 29)


class ProgressTests(CalibrationTestCase):

    def test_progress_from_zero_to_thirty(self):
        self.detector.start_calibration()

        for count in range(1, 31):
            accepted = self.detector.add_calibration_sample(pose())

            self.assertTrue(accepted)
            self.assertEqual(
                self.detector.calibration_progress()["samples"],
                count
            )

        self.assertEqual(
            len(self.detector.calibration_samples),
            30
        )

    def test_29_samples_cannot_finish(self):
        self.add_samples(29)

        self.assertEqual(
            self.detector.calibration_progress()["samples"],
            29
        )

        with self.assertRaises(ValueError):
            self.detector.finish_calibration()

        self.assertIsNone(self.detector.baseline)
        self.assertIs(
            self.detector.calibration_state,
            CalibrationState.COLLECTING
        )

        # Collected samples survive a failed finish, so the user can retry.
        self.assertEqual(
            len(self.detector.calibration_samples),
            29
        )

    def test_30th_sample_allows_finish(self):
        self.add_samples(29)

        self.assertIsNone(self.detector.baseline)

        self.assertTrue(
            self.detector.add_calibration_sample(pose())
        )

        baseline = self.detector.finish_calibration()

        self.assertIsNotNone(baseline)
        self.assertTrue(self.detector.is_calibrated)

    def test_extra_sample_after_full_count_is_rejected(self):
        self.add_samples(30)

        accepted = self.detector.add_calibration_sample(pose())

        self.assertFalse(accepted)
        self.assertEqual(len(self.detector.calibration_samples), 30)

    def test_finish_without_samples_raises(self):
        with self.assertRaises(ValueError):
            self.detector.finish_calibration()

        self.assertIsNone(self.detector.baseline)
        self.assertIs(
            self.detector.calibration_state,
            CalibrationState.IDLE
        )


class InvalidSampleTests(CalibrationTestCase):

    def assert_rejected(self, bad_pose):
        before = self.detector.calibration_progress()["samples"]

        accepted = self.detector.add_calibration_sample(bad_pose)

        self.assertFalse(accepted)
        self.assertEqual(
            self.detector.calibration_progress()["samples"],
            before
        )

    def test_none_is_rejected(self):
        self.assert_rejected(None)

    def test_not_a_dict_is_rejected(self):
        self.assert_rejected([0.0, 0.0, 0.0])
        self.assert_rejected("pose")

    def test_missing_keys_are_rejected(self):
        for missing in ("pitch", "yaw", "roll"):
            with self.subTest(missing=missing):
                bad = pose()
                del bad[missing]
                self.assert_rejected(bad)

    def test_nan_is_rejected(self):
        for name in ("pitch", "yaw", "roll"):
            with self.subTest(name=name):
                self.assert_rejected(pose(**{name: float("nan")}))

    def test_infinity_is_rejected(self):
        for name in ("pitch", "yaw", "roll"):
            with self.subTest(name=name):
                self.assert_rejected(
                    pose(**{name: float("inf")})
                )
                self.assert_rejected(
                    pose(**{name: float("-inf")})
                )

    def test_out_of_range_is_rejected(self):
        for name in ("pitch", "yaw", "roll"):
            with self.subTest(name=name):
                self.assert_rejected(pose(**{name: 90.1}))
                self.assert_rejected(pose(**{name: -90.1}))
                self.assert_rejected(pose(**{name: 180.0}))

    def test_non_numeric_is_rejected(self):
        for name in ("pitch", "yaw", "roll"):
            with self.subTest(name=name):
                self.assert_rejected(pose(**{name: "10"}))
                self.assert_rejected(pose(**{name: None}))
                self.assert_rejected(pose(**{name: True}))

    def test_boundary_values_are_accepted(self):
        self.assertTrue(
            self.detector.add_calibration_sample(pose(90.0, -90.0, 90.0))
        )
        self.assertTrue(
            self.detector.add_calibration_sample(pose(-90.0, 90.0, -90.0))
        )

    def test_invalid_samples_do_not_block_progress(self):
        for _ in range(29):
            self.detector.add_calibration_sample(pose())

        self.assertFalse(self.detector.add_calibration_sample(None))
        self.assertFalse(
            self.detector.add_calibration_sample(pose(yaw=float("nan")))
        )

        self.assertTrue(
            self.detector.add_calibration_sample(pose())
        )
        self.assertTrue(self.detector.finish_calibration())


class BaselineTests(CalibrationTestCase):

    def test_baseline_uses_circular_mean(self):
        # Values must be inside the -90..90 sanity range. The wrap case
        # itself is covered by the circular_mean unit tests.
        values = [80.0, -80.0, 0.0] * 10

        for value in values:
            self.detector.add_calibration_sample(
                pose(value, value, value)
            )

        expected = HeadPoseDetector.circular_mean(values)
        baseline = self.detector.finish_calibration()

        for name in ("pitch", "yaw", "roll"):
            self.assertAlmostEqual(
                baseline[name],
                expected,
                places=6
            )

    def test_baseline_prefers_raw_angles(self):
        for _ in range(30):
            self.detector.add_calibration_sample(pose(
                pitch=10.0,
                yaw=10.0,
                roll=10.0,
                raw_pitch=20.0,
                raw_yaw=-15.0,
                raw_roll=5.0
            ))

        baseline = self.detector.finish_calibration()

        self.assertAlmostEqual(baseline["pitch"], 20.0, places=6)
        self.assertAlmostEqual(baseline["yaw"], -15.0, places=6)
        self.assertAlmostEqual(baseline["roll"], 5.0, places=6)

    def test_invalid_raw_angle_is_rejected(self):
        accepted = self.detector.add_calibration_sample(pose(
            raw_yaw=float("nan")
        ))

        self.assertFalse(accepted)

    def test_start_calibration_discards_previous_baseline(self):
        self.finish_after(30, value=7.0)

        self.detector.start_calibration()

        self.assertIsNone(self.detector.baseline)
        self.assertFalse(self.detector.is_calibrated)
        self.assertEqual(
            self.detector.calibration_progress()["samples"],
            0
        )


class RepeatedFinishTests(CalibrationTestCase):

    def test_repeated_finish_raises(self):
        baseline = self.finish_after(30, value=3.0)

        with self.assertRaises(ValueError):
            self.detector.finish_calibration()

        self.assertEqual(self.detector.baseline, baseline)

    def test_add_after_calibration_does_not_change_baseline(self):
        baseline = self.finish_after(30, value=3.0)

        accepted = self.detector.add_calibration_sample(
            pose(50.0, 50.0, 50.0)
        )

        self.assertFalse(accepted)
        self.assertEqual(self.detector.baseline, baseline)
        self.assertEqual(self.detector.calibration_samples, [])

    def test_restart_calibration_after_success(self):
        self.finish_after(30, value=3.0)

        self.detector.start_calibration()
        self.add_samples(30, value=-6.0)

        baseline = self.detector.finish_calibration()

        self.assertAlmostEqual(baseline["pitch"], -6.0, places=6)
        self.assertTrue(self.detector.is_calibrated)


class SmoothingResetTests(CalibrationTestCase):

    def fill_history(self):
        self.detector.smooth_angles({
            "pitch": 10.0,
            "yaw": 20.0,
            "roll": 30.0
        })

        for values in self.detector.history.values():
            self.assertEqual(len(values), 1)

    def test_start_calibration_clears_history(self):
        self.fill_history()

        self.detector.start_calibration()

        for values in self.detector.history.values():
            self.assertEqual(len(values), 0)

    def test_finish_calibration_clears_history(self):
        self.add_samples(30)
        self.fill_history()

        self.detector.finish_calibration()

        for values in self.detector.history.values():
            self.assertEqual(len(values), 0)

    def test_reset_calibration_clears_history(self):
        self.fill_history()

        self.detector.reset_calibration()

        for values in self.detector.history.values():
            self.assertEqual(len(values), 0)

    def test_face_loss_clears_history(self):
        self.fill_history()

        # A blank synthetic frame has no face. No camera is used.
        blank = np.zeros((480, 640, 3), dtype=np.uint8)

        self.assertIsNone(self.detector.estimate(blank))

        for values in self.detector.history.values():
            self.assertEqual(len(values), 0)

    # Stage 6.4.1-A: failures after landmarks must also clear history.

    def fake_face_mesh(self):
        landmarks = [
            SimpleNamespace(x=0.5, y=0.5) for _ in range(468)
        ]
        result = SimpleNamespace(
            multi_face_landmarks=[SimpleNamespace(landmark=landmarks)]
        )
        return SimpleNamespace(process=lambda frame: result)

    def assert_history_cleared(self):
        for values in self.detector.history.values():
            self.assertEqual(len(values), 0)

    def test_solvepnp_failure_clears_history(self):
        self.fill_history()
        blank = np.zeros((480, 640, 3), dtype=np.uint8)
        translation = np.zeros((3, 1), dtype=np.float64)

        with patch.object(self.detector, "face_mesh", self.fake_face_mesh()), \
                patch("monitoring.head_pose_detector.cv2.solvePnP",
                      return_value=(False, None, translation)):
            self.assertIsNone(self.detector.estimate(blank))

        self.assert_history_cleared()

    def test_solvepnp_cv2_error_clears_history_and_returns_none(self):
        self.fill_history()
        blank = np.zeros((480, 640, 3), dtype=np.uint8)

        with patch.object(self.detector, "face_mesh", self.fake_face_mesh()), \
                patch("monitoring.head_pose_detector.cv2.solvePnP",
                      side_effect=cv2.error("degenerate points")):
            self.assertIsNone(self.detector.estimate(blank))

        self.assert_history_cleared()

    def test_invalid_rotation_matrix_clears_history(self):
        self.fill_history()
        blank = np.zeros((480, 640, 3), dtype=np.uint8)
        translation = np.zeros((3, 1), dtype=np.float64)
        bad_matrix = np.full((3, 3), np.nan)
        euler = tuple([np.zeros(3)] * 6 + [np.zeros(3)])

        with patch.object(self.detector, "face_mesh", self.fake_face_mesh()), \
                patch("monitoring.head_pose_detector.cv2.solvePnP",
                      return_value=(True, np.zeros((3, 1)), translation)), \
                patch("monitoring.head_pose_detector.cv2.Rodrigues",
                      return_value=(bad_matrix, None)), \
                patch("monitoring.head_pose_detector.cv2.decomposeProjectionMatrix",
                      return_value=euler):
            self.assertIsNone(self.detector.estimate(blank))

        self.assert_history_cleared()

    def test_valid_pose_after_failure_has_no_stale_smoothing(self):
        for _ in range(5):
            self.detector.smooth_angles(
                {"pitch": 0.0, "yaw": 80.0, "roll": 0.0}
            )
        blank = np.zeros((480, 640, 3), dtype=np.uint8)
        translation = np.zeros((3, 1), dtype=np.float64)
        neutral = HeadPoseDetector.NEUTRAL_HEAD_ROTATION
        euler = tuple([np.zeros(3)] * 6 + [np.zeros(3)])

        with patch.object(self.detector, "face_mesh", self.fake_face_mesh()), \
                patch("monitoring.head_pose_detector.cv2.solvePnP",
                      return_value=(False, None, translation)):
            self.assertIsNone(self.detector.estimate(blank))

        self.assert_history_cleared()

        with patch.object(self.detector, "face_mesh", self.fake_face_mesh()), \
                patch("monitoring.head_pose_detector.cv2.solvePnP",
                      return_value=(True, np.zeros((3, 1)), translation)), \
                patch("monitoring.head_pose_detector.cv2.Rodrigues",
                      return_value=(neutral, None)), \
                patch("monitoring.head_pose_detector.cv2.decomposeProjectionMatrix",
                      return_value=euler):
            result = self.detector.estimate(blank)

        self.assertIsNotNone(result)
        self.assertLess(abs(result["yaw"]), 1.0)
        self.assertAlmostEqual(result["raw_yaw"], 0.0, places=6)

    # Stage 6.4.1-D: debug decomposition must not lose a valid pose.

    def test_debug_decomposition_success_keeps_existing_structure(self):
        blank = np.zeros((480, 640, 3), dtype=np.uint8)
        translation = np.zeros((3, 1), dtype=np.float64)
        neutral = HeadPoseDetector.NEUTRAL_HEAD_ROTATION
        euler = tuple([np.zeros(3)] * 6 + [np.array([10.0, 20.0, 30.0])])

        with patch.object(self.detector, "face_mesh", self.fake_face_mesh()), \
                patch("monitoring.head_pose_detector.cv2.solvePnP",
                      return_value=(True, np.zeros((3, 1)), translation)), \
                patch("monitoring.head_pose_detector.cv2.Rodrigues",
                      return_value=(neutral, None)), \
                patch("monitoring.head_pose_detector.cv2.decomposeProjectionMatrix",
                      return_value=euler):
            result = self.detector.estimate(blank)

        self.assertIsNotNone(result)
        self.assertAlmostEqual(result["opencv_euler_pitch"], 10.0, places=6)
        self.assertAlmostEqual(result["opencv_euler_yaw"], 20.0, places=6)
        self.assertAlmostEqual(result["opencv_euler_roll"], 30.0, places=6)
        self.assertAlmostEqual(result["raw_yaw"], 0.0, places=6)

    def test_debug_decomposition_failure_returns_valid_pose(self):
        blank = np.zeros((480, 640, 3), dtype=np.uint8)
        translation = np.zeros((3, 1), dtype=np.float64)
        neutral = HeadPoseDetector.NEUTRAL_HEAD_ROTATION

        with patch.object(self.detector, "face_mesh", self.fake_face_mesh()), \
                patch("monitoring.head_pose_detector.cv2.solvePnP",
                      return_value=(True, np.zeros((3, 1)), translation)), \
                patch("monitoring.head_pose_detector.cv2.Rodrigues",
                      return_value=(neutral, None)), \
                patch("monitoring.head_pose_detector.cv2.decomposeProjectionMatrix",
                      side_effect=RuntimeError("debug failed")):
            result = self.detector.estimate(blank)

        self.assertIsNotNone(result)
        self.assertIsNone(result["opencv_euler_pitch"])
        self.assertIsNone(result["opencv_euler_yaw"])
        self.assertIsNone(result["opencv_euler_roll"])
        self.assertAlmostEqual(result["raw_pitch"], 0.0, places=6)
        self.assertAlmostEqual(result["raw_yaw"], 0.0, places=6)
        self.assertAlmostEqual(result["raw_roll"], 0.0, places=6)

    # Stage 6.4.1-E: malformed frames and landmarks.

    def fake_face_mesh_with(self, landmarks):
        result = SimpleNamespace(
            multi_face_landmarks=[SimpleNamespace(landmark=landmarks)]
        )
        return SimpleNamespace(process=lambda frame: result)

    def landmark_list(self, bad_index=None, bad_value=None):
        landmarks = [SimpleNamespace(x=0.5, y=0.5) for _ in range(468)]
        if bad_index is not None:
            landmarks[bad_index] = SimpleNamespace(x=bad_value, y=0.5)
        return landmarks

    def test_short_landmark_list_returns_none_and_clears_history(self):
        self.fill_history()
        blank = np.zeros((480, 640, 3), dtype=np.uint8)
        short = [SimpleNamespace(x=0.5, y=0.5) for _ in range(10)]

        with patch.object(self.detector, "face_mesh", self.fake_face_mesh_with(short)):
            self.assertIsNone(self.detector.estimate(blank))

        self.assert_history_cleared()

    def test_nan_landmark_coordinate_is_rejected(self):
        self.fill_history()
        blank = np.zeros((480, 640, 3), dtype=np.uint8)
        landmarks = self.landmark_list(bad_index=1, bad_value=float("nan"))

        with patch.object(self.detector, "face_mesh", self.fake_face_mesh_with(landmarks)):
            self.assertIsNone(self.detector.estimate(blank))

        self.assert_history_cleared()

    def test_infinite_landmark_coordinate_is_rejected(self):
        self.fill_history()
        blank = np.zeros((480, 640, 3), dtype=np.uint8)
        landmarks = self.landmark_list(bad_index=152, bad_value=float("inf"))

        with patch.object(self.detector, "face_mesh", self.fake_face_mesh_with(landmarks)):
            self.assertIsNone(self.detector.estimate(blank))

        self.assert_history_cleared()

    def test_malformed_frames_raise_clear_value_error(self):
        cases = [
            None,
            object(),
            np.zeros((10,), dtype=np.uint8),
            np.zeros((10, 10), dtype=np.uint8),
            np.zeros((10, 10, 4), dtype=np.uint8),
            np.zeros((0, 10, 3), dtype=np.uint8),
            np.zeros((10, 0, 3), dtype=np.uint8),
        ]

        for bad_frame in cases:
            with self.subTest(frame=type(bad_frame).__name__):
                with self.assertRaises(ValueError):
                    self.detector.estimate(bad_frame)

    # Stage 6.4.1-F: malformed landmark objects and coordinates.

    def test_grayscale_frame_raises_clear_value_error(self):
        gray = np.zeros((480, 640), dtype=np.uint8)

        with self.assertRaises(ValueError) as caught:
            self.detector.estimate(gray)

        self.assertIn("three-dimensional BGR", str(caught.exception))

    def test_four_channel_frame_raises_clear_value_error(self):
        frame = np.zeros((480, 640, 4), dtype=np.uint8)

        with self.assertRaises(ValueError) as caught:
            self.detector.estimate(frame)

        self.assertIn("exactly three channels", str(caught.exception))

    def test_unsupported_frame_content_raises_clear_value_error(self):
        bad_frames = [
            np.zeros((10, 10, 3), dtype=object),
            SimpleNamespace(shape=(480, 640, 3)),
            SimpleNamespace(shape=(480.5, 640, 3)),
            SimpleNamespace(shape=3),
        ]

        for bad_frame in bad_frames:
            with self.subTest(frame=type(bad_frame).__name__):
                with self.assertRaises(ValueError):
                    self.detector.estimate(bad_frame)

    def test_landmark_missing_x_returns_none_and_clears_history(self):
        self.fill_history()
        blank = np.zeros((480, 640, 3), dtype=np.uint8)
        landmarks = self.landmark_list()
        landmarks[1] = SimpleNamespace(y=0.5)

        with patch.object(self.detector, "face_mesh", self.fake_face_mesh_with(landmarks)):
            self.assertIsNone(self.detector.estimate(blank))

        self.assert_history_cleared()

    def test_landmark_missing_y_returns_none_and_clears_history(self):
        self.fill_history()
        blank = np.zeros((480, 640, 3), dtype=np.uint8)
        landmarks = self.landmark_list()
        landmarks[152] = SimpleNamespace(x=0.5)

        with patch.object(self.detector, "face_mesh", self.fake_face_mesh_with(landmarks)):
            self.assertIsNone(self.detector.estimate(blank))

        self.assert_history_cleared()

    def test_non_numeric_landmark_coordinate_is_rejected_safely(self):
        self.fill_history()
        blank = np.zeros((480, 640, 3), dtype=np.uint8)
        landmarks = self.landmark_list()
        landmarks[33] = SimpleNamespace(x="0.5", y=0.5)

        with patch.object(self.detector, "face_mesh", self.fake_face_mesh_with(landmarks)):
            self.assertIsNone(self.detector.estimate(blank))

        self.assert_history_cleared()

    # Stage 6.4.3-B: a raised failure must clear history, then re-raise.

    def test_raised_failure_clears_history_and_reraises_unchanged(self):
        self.fill_history()
        blank = np.zeros((480, 640, 3), dtype=np.uint8)
        failure = ValueError("bad frame")

        with patch.object(self.detector, "face_mesh", self.fake_face_mesh()), \
                patch("monitoring.head_pose_detector.cv2.solvePnP",
                      side_effect=failure):
            # solvePnP cv2.error returns None above; use Rodrigues to raise.
            pass

        with patch.object(self.detector, "face_mesh", self.fake_face_mesh()), \
                patch("monitoring.head_pose_detector.cv2.solvePnP",
                      return_value=(True, np.zeros((3, 1)), np.zeros((3, 1)))), \
                patch("monitoring.head_pose_detector.cv2.Rodrigues",
                      side_effect=failure):
            with self.assertRaises(ValueError) as caught:
                self.detector.estimate(blank)

        self.assertIs(caught.exception, failure)
        self.assert_history_cleared()

    def test_attribute_error_clears_history_and_propagates(self):
        self.fill_history()
        blank = np.zeros((480, 640, 3), dtype=np.uint8)

        with patch.object(self.detector, "face_mesh", self.fake_face_mesh()), \
                patch("monitoring.head_pose_detector.cv2.solvePnP",
                      return_value=(True, np.zeros((3, 1)), np.zeros((3, 1)))), \
                patch("monitoring.head_pose_detector.cv2.Rodrigues",
                      side_effect=AttributeError("programming bug")):
            with self.assertRaises(AttributeError):
                self.detector.estimate(blank)

        self.assert_history_cleared()

    def test_bad_frame_raise_clears_history(self):
        self.fill_history()

        with self.assertRaises(ValueError):
            self.detector.estimate(None)

        self.assert_history_cleared()

    def test_success_then_failure_then_success_is_fresh(self):
        blank = np.zeros((480, 640, 3), dtype=np.uint8)
        translation = np.zeros((3, 1), dtype=np.float64)
        neutral = HeadPoseDetector.NEUTRAL_HEAD_ROTATION
        euler = tuple([np.zeros(3)] * 6 + [np.zeros(3)])

        def success():
            with patch.object(self.detector, "face_mesh", self.fake_face_mesh()), \
                    patch("monitoring.head_pose_detector.cv2.solvePnP",
                          return_value=(True, np.zeros((3, 1)), translation)), \
                    patch("monitoring.head_pose_detector.cv2.Rodrigues",
                          return_value=(neutral, None)), \
                    patch("monitoring.head_pose_detector.cv2.decomposeProjectionMatrix",
                          return_value=euler):
                return self.detector.estimate(blank)

        # A successful estimate adds samples to smoothing history.
        first = success()
        self.assertIsNotNone(first)
        for values in self.detector.history.values():
            self.assertEqual(len(values), 1)

        # Seed a distinctive yaw, then let a raised failure clear it.
        self.detector.smooth_angles({"pitch": 0.0, "yaw": 80.0, "roll": 0.0})

        with patch.object(self.detector, "face_mesh", self.fake_face_mesh()), \
                patch("monitoring.head_pose_detector.cv2.solvePnP",
                      return_value=(True, np.zeros((3, 1)), translation)), \
                patch("monitoring.head_pose_detector.cv2.Rodrigues",
                      side_effect=ValueError("failed")):
            with self.assertRaises(ValueError):
                self.detector.estimate(blank)

        self.assert_history_cleared()

        # The next success starts fresh: neutral yaw 0, not pulled to 80.
        second = success()
        self.assertIsNotNone(second)
        self.assertAlmostEqual(second["raw_yaw"], 0.0, places=6)
        self.assertLess(abs(second["yaw"]), 1.0)

    def test_none_return_still_clears_history(self):
        self.fill_history()
        blank = np.zeros((480, 640, 3), dtype=np.uint8)

        # Blank frame through the real mesh path: no face -> None.
        self.assertIsNone(self.detector.estimate(blank))

        self.assert_history_cleared()


if __name__ == "__main__":
    unittest.main()
