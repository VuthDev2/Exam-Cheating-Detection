import math
import unittest

import numpy as np

from monitoring.head_pose_detector import (
    CalibrationState,
    HeadPoseDetector
)


S = HeadPoseDetector.NEUTRAL_HEAD_ROTATION


def rot_x(degrees):
    angle = math.radians(degrees)
    cosine, sine = math.cos(angle), math.sin(angle)
    return np.array([
        [1.0, 0.0, 0.0],
        [0.0, cosine, -sine],
        [0.0, sine, cosine]
    ], dtype=np.float64)


def rot_y(degrees):
    angle = math.radians(degrees)
    cosine, sine = math.cos(angle), math.sin(angle)
    return np.array([
        [cosine, 0.0, sine],
        [0.0, 1.0, 0.0],
        [-sine, 0.0, cosine]
    ], dtype=np.float64)


def rot_z(degrees):
    angle = math.radians(degrees)
    cosine, sine = math.cos(angle), math.sin(angle)
    return np.array([
        [cosine, -sine, 0.0],
        [sine, cosine, 0.0],
        [0.0, 0.0, 1.0]
    ], dtype=np.float64)


def head_matrix(yaw=0.0, pitch=0.0, roll=0.0):
    """Camera-frame rotation of the head for known head angles."""
    return S @ rot_y(yaw) @ rot_x(pitch) @ rot_z(roll)


def pose_from_matrix(matrix):
    """Pose dict shaped like HeadPoseDetector.estimate() output."""
    angles = HeadPoseDetector.rotation_matrix_to_angles(matrix)

    data = dict(angles)
    data.update({
        f"raw_{name}": angles[name]
        for name in ("pitch", "yaw", "roll")
    })
    data["calibrated"] = False

    return data


class AngleConversionTests(unittest.TestCase):

    def test_neutral_frontal_pose_is_zero(self):
        angles = HeadPoseDetector.rotation_matrix_to_angles(S)

        self.assertAlmostEqual(angles["pitch"], 0.0, places=9)
        self.assertAlmostEqual(angles["yaw"], 0.0, places=9)
        self.assertAlmostEqual(angles["roll"], 0.0, places=9)

    def test_small_pitch_both_signs(self):
        for value in (0.5, 5.0, 10.0, -5.0, -10.0):
            with self.subTest(value=value):
                angles = HeadPoseDetector.rotation_matrix_to_angles(
                    head_matrix(pitch=value)
                )

                self.assertAlmostEqual(angles["pitch"], value, places=9)
                self.assertAlmostEqual(angles["yaw"], 0.0, places=9)
                self.assertAlmostEqual(angles["roll"], 0.0, places=9)

    def test_small_yaw_both_signs(self):
        for value in (0.5, 20.0, 45.0, -20.0, -45.0):
            with self.subTest(value=value):
                angles = HeadPoseDetector.rotation_matrix_to_angles(
                    head_matrix(yaw=value)
                )

                self.assertAlmostEqual(angles["yaw"], value, places=9)
                self.assertAlmostEqual(angles["pitch"], 0.0, places=9)
                self.assertAlmostEqual(angles["roll"], 0.0, places=9)

    def test_small_roll_both_signs(self):
        for value in (0.5, 15.0, 30.0, -15.0, -30.0):
            with self.subTest(value=value):
                angles = HeadPoseDetector.rotation_matrix_to_angles(
                    head_matrix(roll=value)
                )

                self.assertAlmostEqual(angles["roll"], value, places=9)
                self.assertAlmostEqual(angles["pitch"], 0.0, places=9)
                self.assertAlmostEqual(angles["yaw"], 0.0, places=9)

    def test_combined_pose_round_trip(self):
        for yaw, pitch, roll in (
            (20.0, 10.0, 0.0),
            (-25.0, 12.0, 7.0),
            (60.0, -15.0, -20.0),
            (0.0, 0.0, 0.0)
        ):
            with self.subTest(yaw=yaw, pitch=pitch, roll=roll):
                angles = HeadPoseDetector.rotation_matrix_to_angles(
                    head_matrix(yaw, pitch, roll)
                )

                self.assertAlmostEqual(angles["yaw"], yaw, places=9)
                self.assertAlmostEqual(angles["pitch"], pitch, places=9)
                self.assertAlmostEqual(angles["roll"], roll, places=9)

    def test_pitch_stays_within_plus_minus_90(self):
        for value in (85.0, -85.0, 89.9, -89.9):
            with self.subTest(value=value):
                angles = HeadPoseDetector.rotation_matrix_to_angles(
                    head_matrix(pitch=value)
                )

                self.assertAlmostEqual(angles["pitch"], value, places=6)

        # Pitch past 90 degrees folds back with yaw and roll flipped.
        # The matrix itself is valid and far from the lock, so the
        # conversion returns the folded result (pitch 80, yaw/roll 180).
        angles = HeadPoseDetector.rotation_matrix_to_angles(
            head_matrix(pitch=100.0)
        )
        self.assertAlmostEqual(angles["pitch"], 80.0, places=6)
        self.assertAlmostEqual(abs(angles["yaw"]), 180.0, places=6)
        self.assertAlmostEqual(abs(angles["roll"]), 180.0, places=6)
        # Pitch past 90 degrees folds back with yaw and roll flipped.
        # The matrix itself is valid and far from the lock, so the
        # conversion returns the folded result (pitch 80, yaw/roll 180).
        angles = HeadPoseDetector.rotation_matrix_to_angles(
            head_matrix(pitch=100.0)
        )
        self.assertAlmostEqual(angles["pitch"], 80.0, places=6)
        self.assertAlmostEqual(abs(angles["yaw"]), 180.0, places=6)
        self.assertAlmostEqual(abs(angles["roll"]), 180.0, places=6)

    def test_exact_gimbal_lock_returns_none(self):
        for value in (90.0, -90.0):
            with self.subTest(pitch=value):
                self.assertIsNone(
                    HeadPoseDetector.rotation_matrix_to_angles(
                        head_matrix(pitch=value)
                    )
                )

class AngleWrappingTests(unittest.TestCase):

    def test_yaw_near_positive_wrap(self):
        angles = HeadPoseDetector.rotation_matrix_to_angles(
            head_matrix(yaw=179.0)
        )

        self.assertAlmostEqual(angles["yaw"], 179.0, places=9)

    def test_yaw_near_negative_wrap(self):
        angles = HeadPoseDetector.rotation_matrix_to_angles(
            head_matrix(yaw=-179.0)
        )

        self.assertAlmostEqual(angles["yaw"], -179.0, places=9)

    def test_yaw_half_turn_has_magnitude_180(self):
        angles = HeadPoseDetector.rotation_matrix_to_angles(
            head_matrix(yaw=180.0)
        )

        self.assertAlmostEqual(abs(angles["yaw"]), 180.0, places=9)

    def test_relative_yaw_across_wrap_is_short(self):
        first = HeadPoseDetector.rotation_matrix_to_angles(
            head_matrix(yaw=179.0)
        )
        second = HeadPoseDetector.rotation_matrix_to_angles(
            head_matrix(yaw=-179.0)
        )

        difference = HeadPoseDetector.angle_difference(
            second["yaw"],
            first["yaw"]
        )

        self.assertAlmostEqual(difference, 2.0, places=6)

    def test_turned_head_keeps_its_yaw(self):
        # Out of calibration range, but the angle itself must stay clear.
        angles = HeadPoseDetector.rotation_matrix_to_angles(
            head_matrix(yaw=120.0)
        )

        self.assertAlmostEqual(angles["yaw"], 120.0, places=9)


class InvalidMatrixTests(unittest.TestCase):

    def test_none(self):
        self.assertIsNone(
            HeadPoseDetector.rotation_matrix_to_angles(None)
        )

    def test_wrong_shape(self):
        for bad in (
            np.eye(2),
            np.zeros((3, 4)),
            [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]
        ):
            with self.subTest(shape=np.shape(bad)):
                self.assertIsNone(
                    HeadPoseDetector.rotation_matrix_to_angles(bad)
                )

    def test_nan(self):
        matrix = np.array(S, dtype=np.float64)
        matrix[0, 0] = float("nan")

        self.assertIsNone(
            HeadPoseDetector.rotation_matrix_to_angles(matrix)
        )

    def test_infinity(self):
        for value in (float("inf"), float("-inf")):
            with self.subTest(value=value):
                matrix = np.array(S, dtype=np.float64)
                matrix[2, 2] = value

                self.assertIsNone(
                    HeadPoseDetector.rotation_matrix_to_angles(matrix)
                )

    def test_not_a_matrix(self):
        self.assertIsNone(
            HeadPoseDetector.rotation_matrix_to_angles("matrix")
        )


class CalibrationWithNormalizedAnglesTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        # One detector for all tests. It opens MediaPipe, not a camera.
        cls.detector = HeadPoseDetector()

    @classmethod
    def tearDownClass(cls):
        cls.detector.close()

    def setUp(self):
        self.detector.reset_calibration()

    def test_30_neutral_samples_complete_calibration(self):
        pose = pose_from_matrix(head_matrix())

        self.detector.start_calibration()

        for _ in range(30):
            self.assertTrue(
                self.detector.add_calibration_sample(pose)
            )

        baseline = self.detector.finish_calibration()

        self.assertIs(
            self.detector.calibration_state,
            CalibrationState.CALIBRATED
        )
        self.assertAlmostEqual(baseline["pitch"], 0.0, places=9)
        self.assertAlmostEqual(baseline["yaw"], 0.0, places=9)
        self.assertAlmostEqual(baseline["roll"], 0.0, places=9)

    def test_noisy_neutral_samples_are_accepted(self):
        self.detector.start_calibration()

        for offset in (0.0, 0.4, -0.4, 0.2, -0.2) * 6:
            pose = pose_from_matrix(
                head_matrix(pitch=offset, yaw=-offset, roll=offset)
            )

            self.assertTrue(
                self.detector.add_calibration_sample(pose)
            )

        baseline = self.detector.finish_calibration()

        self.assertLess(abs(baseline["pitch"]), 0.5)
        self.assertLess(abs(baseline["yaw"]), 0.5)
        self.assertLess(abs(baseline["roll"]), 0.5)

    def test_nan_measurement_is_rejected(self):
        matrix = np.array(S, dtype=np.float64)
        matrix[1, 2] = float("nan")

        pose = pose_from_matrix(head_matrix())
        pose["raw_pitch"] = float("nan")

        self.assertFalse(
            self.detector.add_calibration_sample(pose)
        )
        self.assertEqual(
            self.detector.calibration_progress()["samples"],
            0
        )

        self.assertIsNone(
            HeadPoseDetector.rotation_matrix_to_angles(matrix)
        )

    def test_infinity_measurement_is_rejected(self):
        for name in ("pitch", "yaw", "roll"):
            with self.subTest(name=name):
                pose = pose_from_matrix(head_matrix())
                pose[f"raw_{name}"] = float("inf")

                self.assertFalse(
                    self.detector.add_calibration_sample(pose)
                )

        self.assertEqual(
            self.detector.calibration_progress()["samples"],
            0
        )

    def test_turned_head_is_rejected_for_calibration(self):
        # 120 degrees yaw is a real measurement, but not a neutral
        # calibration sample. Validation must still reject it.
        pose = pose_from_matrix(head_matrix(yaw=120.0))

        self.assertAlmostEqual(pose["raw_yaw"], 120.0, places=9)
        self.assertFalse(
            self.detector.add_calibration_sample(pose)
        )

    def test_extreme_roll_is_rejected_for_calibration(self):
        pose = pose_from_matrix(head_matrix(roll=150.0))

        self.assertAlmostEqual(pose["raw_roll"], 150.0, places=9)
        self.assertFalse(
            self.detector.add_calibration_sample(pose)
        )

    def test_relative_angle_after_calibration(self):
        neutral = pose_from_matrix(head_matrix())

        self.detector.start_calibration()

        for _ in range(30):
            self.detector.add_calibration_sample(neutral)

        baseline = self.detector.finish_calibration()

        turned = pose_from_matrix(head_matrix(yaw=10.0))

        relative = HeadPoseDetector.angle_difference(
            turned["yaw"],
            baseline["yaw"]
        )

        self.assertAlmostEqual(relative, 10.0, places=9)


if __name__ == "__main__":
    unittest.main()
