import unittest

from monitoring.head_pose_detector import HeadPoseDetector


class DetectorTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        # One detector for all tests. It opens MediaPipe, not a camera.
        cls.detector = HeadPoseDetector()

    @classmethod
    def tearDownClass(cls):
        cls.detector.close()

    def setUp(self):
        self.detector.reset_calibration()


class AngleDifferenceTests(DetectorTestCase):

    def test_identity(self):
        self.assertEqual(
            self.detector.angle_difference(30, 30),
            0.0
        )

    def test_positive_difference(self):
        self.assertEqual(
            self.detector.angle_difference(10, 0),
            10.0
        )

    def test_negative_difference(self):
        self.assertEqual(
            self.detector.angle_difference(-10, 0),
            -10.0
        )

    def test_across_positive_wrap(self):
        self.assertEqual(
            self.detector.angle_difference(179, -179),
            -2.0
        )

    def test_across_negative_wrap(self):
        self.assertEqual(
            self.detector.angle_difference(-179, 179),
            2.0
        )

    def test_result_always_in_short_range(self):
        for angle in range(-360, 361, 7):
            for reference in range(-360, 361, 11):
                difference = self.detector.angle_difference(
                    angle,
                    reference
                )
                self.assertGreaterEqual(difference, -180.0)
                self.assertLess(difference, 180.0)


class CircularMeanTests(DetectorTestCase):

    def test_empty_input_raises_value_error(self):
        with self.assertRaises(ValueError):
            HeadPoseDetector.circular_mean([])

        with self.assertRaises(ValueError):
            HeadPoseDetector.circular_mean(())

    def test_single_value(self):
        self.assertAlmostEqual(
            self.detector.circular_mean([42.0]),
            42.0,
            places=6
        )

    def test_values_near_zero_do_not_wrap(self):
        self.assertAlmostEqual(
            self.detector.circular_mean([10.0, 350.0]),
            0.0,
            places=6
        )

    def test_values_near_180_do_not_wrap_to_zero(self):
        mean = self.detector.circular_mean([179.0, -179.0])
        self.assertAlmostEqual(abs(mean), 180.0, places=6)

    def test_symmetric_values(self):
        self.assertAlmostEqual(
            self.detector.circular_mean([-20.0, 20.0]),
            0.0,
            places=6
        )

    def test_constant_series(self):
        self.assertAlmostEqual(
            self.detector.circular_mean([7.0, 7.0, 7.0]),
            7.0,
            places=6
        )


class SmoothingWrapTests(DetectorTestCase):

    def test_smoothing_does_not_jump_across_wrap(self):
        self.detector.reset_calibration()

        self.detector.smooth_angles({
            "pitch": 179.0,
            "yaw": 179.0,
            "roll": 179.0
        })

        smoothed = self.detector.smooth_angles({
            "pitch": -179.0,
            "yaw": -179.0,
            "roll": -179.0
        })

        self.assertAlmostEqual(abs(smoothed["pitch"]), 180.0, places=6)
        self.assertAlmostEqual(abs(smoothed["yaw"]), 180.0, places=6)
        self.assertAlmostEqual(abs(smoothed["roll"]), 180.0, places=6)

    def test_history_keeps_window_size(self):
        self.detector.reset_calibration()

        for value in range(10):
            self.detector.smooth_angles({
                "pitch": float(value),
                "yaw": 0.0,
                "roll": 0.0
            })

        # Default smoothing window is 5.
        self.assertEqual(
            len(self.detector.history["pitch"]),
            5
        )


if __name__ == "__main__":
    unittest.main()
