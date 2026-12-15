"""Camera-free tests for GazeDetector landmark and coordinate checks.

A fake FaceMesh result and synthetic landmarks are used. No webcam is
opened and no real MediaPipe FaceMesh is created: the detector object is
built without calling its __init__.
"""
import math
import unittest
from types import SimpleNamespace

import numpy as np

from monitoring.gaze_detector import GazeDetector


# Indices copied from GazeDetector.left_eye / right_eye in
# monitoring/gaze_detector.py. The largest index is 473 (right iris),
# so a valid landmark list needs at least 474 points.
LEFT_EYE = {
    "iris": 468,
    "left": 33,
    "right": 133,
    "top": 159,
    "bottom": 145,
}
RIGHT_EYE = {
    "iris": 473,
    "left": 362,
    "right": 263,
    "top": 386,
    "bottom": 374,
}
REQUIRED_LENGTH = max(LEFT_EYE["iris"], RIGHT_EYE["iris"]) + 1  # 474

# Sentinel for FakeFaceMesh: UNSET uses the default one face,
# while an explicit None is passed through as "no faces".
UNSET = object()


def point(x, y):
    return SimpleNamespace(x=x, y=y)


def valid_landmarks():
    """Synthetic landmarks with known gaze values.

    Left eye: width 0.40..0.50, height 0.40..0.50, iris at (0.45, 0.45)
    gives horizontal 0.5 and vertical 0.5.
    Right eye: width 0.60..0.70, height 0.40..0.50, iris at (0.63, 0.43)
    gives horizontal 0.3 and vertical 0.3.
    Average is therefore 0.4 on both axes.
    """
    landmarks = [point(0.0, 0.0) for _ in range(REQUIRED_LENGTH)]

    landmarks[LEFT_EYE["left"]] = point(0.40, 0.45)
    landmarks[LEFT_EYE["right"]] = point(0.50, 0.45)
    landmarks[LEFT_EYE["top"]] = point(0.45, 0.40)
    landmarks[LEFT_EYE["bottom"]] = point(0.45, 0.50)
    landmarks[LEFT_EYE["iris"]] = point(0.45, 0.45)

    landmarks[RIGHT_EYE["left"]] = point(0.60, 0.45)
    landmarks[RIGHT_EYE["right"]] = point(0.70, 0.45)
    landmarks[RIGHT_EYE["top"]] = point(0.65, 0.40)
    landmarks[RIGHT_EYE["bottom"]] = point(0.65, 0.50)
    landmarks[RIGHT_EYE["iris"]] = point(0.63, 0.43)

    return landmarks


class FakeFaceMesh:
    def __init__(self, landmarks):
        self.landmarks = landmarks
        # UNSET means: return one face, as before. Any other value
        # (including None) is returned as multi_face_landmarks exactly.
        self.face_list = UNSET

    def process(self, rgb_frame):
        if self.face_list is not UNSET:
            faces = self.face_list
        else:
            faces = [SimpleNamespace(landmark=self.landmarks)]
        return SimpleNamespace(multi_face_landmarks=faces)

    def close(self):
        pass


def make_detector(landmarks, face_list=UNSET):
    detector = object.__new__(GazeDetector)
    detector.face_mesh = FakeFaceMesh(landmarks)
    detector.face_mesh.face_list = face_list
    detector.left_eye = dict(LEFT_EYE)
    detector.right_eye = dict(RIGHT_EYE)
    return detector


def frame():
    return np.zeros((10, 10, 3), dtype=np.uint8)


class GazeValidationTests(unittest.TestCase):

    def estimate(self, landmarks):
        return make_detector(landmarks).estimate(frame())

    def test_valid_landmarks_produce_existing_output_structure(self):
        result = self.estimate(valid_landmarks())

        self.assertIsNotNone(result)
        self.assertEqual(
            set(result), {"left_eye", "right_eye", "average"}
        )
        for eye in ("left_eye", "right_eye", "average"):
            self.assertEqual(set(result[eye]), {"horizontal", "vertical"})

        self.assertAlmostEqual(result["left_eye"]["horizontal"], 0.5)
        self.assertAlmostEqual(result["left_eye"]["vertical"], 0.5)
        self.assertAlmostEqual(result["right_eye"]["horizontal"], 0.3)
        self.assertAlmostEqual(result["right_eye"]["vertical"], 0.3)
        self.assertAlmostEqual(result["average"]["horizontal"], 0.4)
        self.assertAlmostEqual(result["average"]["vertical"], 0.4)

    def test_landmark_list_shorter_than_largest_index_returns_none(self):
        for length in (0, 100, REQUIRED_LENGTH - 1):
            with self.subTest(length=length):
                landmarks = valid_landmarks()[:length]
                self.assertIsNone(self.estimate(landmarks))

    def test_nan_coordinate_returns_none(self):
        for index, attribute in (
            (LEFT_EYE["iris"], "x"),
            (LEFT_EYE["left"], "x"),
            (RIGHT_EYE["iris"], "y"),
            (RIGHT_EYE["bottom"], "y"),
        ):
            with self.subTest(index=index, attribute=attribute):
                landmarks = valid_landmarks()
                setattr(landmarks[index], attribute, math.nan)
                self.assertIsNone(self.estimate(landmarks))

    def test_infinite_coordinate_returns_none(self):
        for value in (math.inf, -math.inf):
            with self.subTest(value=value):
                landmarks = valid_landmarks()
                landmarks[LEFT_EYE["iris"]].x = value
                self.assertIsNone(self.estimate(landmarks))

                landmarks = valid_landmarks()
                landmarks[RIGHT_EYE["right"]].x = value
                self.assertIsNone(self.estimate(landmarks))

    def test_non_numeric_coordinate_returns_none(self):
        for value in ("0.45", None, object()):
            with self.subTest(value=type(value).__name__):
                landmarks = valid_landmarks()
                landmarks[LEFT_EYE["iris"]].x = value
                self.assertIsNone(self.estimate(landmarks))

    def test_missing_x_attribute_returns_none(self):
        landmarks = valid_landmarks()
        landmarks[LEFT_EYE["iris"]] = SimpleNamespace(y=0.45)
        self.assertIsNone(self.estimate(landmarks))

    def test_missing_y_attribute_returns_none(self):
        landmarks = valid_landmarks()
        landmarks[RIGHT_EYE["iris"]] = SimpleNamespace(x=0.63)
        self.assertIsNone(self.estimate(landmarks))

    def test_none_landmark_returns_none(self):
        for index in (LEFT_EYE["iris"], LEFT_EYE["left"], RIGHT_EYE["iris"]):
            with self.subTest(index=index):
                landmarks = valid_landmarks()
                landmarks[index] = None
                self.assertIsNone(self.estimate(landmarks))

    def test_boolean_coordinate_returns_none(self):
        for value in (True, False):
            with self.subTest(value=value):
                landmarks = valid_landmarks()
                landmarks[LEFT_EYE["iris"]].x = value
                self.assertIsNone(self.estimate(landmarks))

    def test_overflowing_coordinate_returns_none(self):
        landmarks = valid_landmarks()
        landmarks[LEFT_EYE["iris"]].x = 10 ** 400
        self.assertIsNone(self.estimate(landmarks))

    def test_nonfinite_eye_result_returns_none(self):
        # Width 1e-6 passes the eye guard, but the iris is far away.
        # The horizontal value is about 1e308, which is finite for one
        # eye, yet the average of two such values overflows to infinity.
        landmarks = valid_landmarks()

        landmarks[LEFT_EYE["left"]] = point(0.0, 0.45)
        landmarks[LEFT_EYE["right"]] = point(0.000001, 0.45)
        landmarks[LEFT_EYE["iris"]] = point(1e302, 0.45)

        landmarks[RIGHT_EYE["left"]] = point(0.0, 0.45)
        landmarks[RIGHT_EYE["right"]] = point(0.000001, 0.45)
        landmarks[RIGHT_EYE["iris"]] = point(1e302, 0.43)

        self.assertIsNone(self.estimate(landmarks))

    def test_finite_values_outside_zero_to_one_are_preserved(self):
        # Iris outside the eye box: left horizontal is 1.5, right
        # horizontal is -0.5. Both stay finite and must not be clamped.
        landmarks = valid_landmarks()

        landmarks[LEFT_EYE["iris"]] = point(0.55, 0.45)
        landmarks[RIGHT_EYE["iris"]] = point(0.55, 0.43)

        result = self.estimate(landmarks)

        self.assertIsNotNone(result)
        self.assertAlmostEqual(result["left_eye"]["horizontal"], 1.5)
        self.assertAlmostEqual(result["left_eye"]["vertical"], 0.5)
        self.assertAlmostEqual(result["right_eye"]["horizontal"], -0.5)
        self.assertAlmostEqual(result["right_eye"]["vertical"], 0.3)
        self.assertAlmostEqual(result["average"]["horizontal"], 0.5)
        self.assertAlmostEqual(result["average"]["vertical"], 0.4)
        for eye_result in result.values():
            for value in eye_result.values():
                self.assertTrue(math.isfinite(value))

    def test_none_frame_raises_value_error(self):
        detector = make_detector(valid_landmarks())

        with self.assertRaises(ValueError):
            detector.estimate(None)

    def test_non_numpy_frame_raises_value_error(self):
        detector = make_detector(valid_landmarks())

        for bad in ([[[0, 0, 0]]], "frame", 42, object()):
            with self.subTest(value=type(bad).__name__):
                with self.assertRaises(ValueError):
                    detector.estimate(bad)

    def test_two_dimensional_grayscale_frame_raises_value_error(self):
        detector = make_detector(valid_landmarks())

        with self.assertRaises(ValueError):
            detector.estimate(np.zeros((10, 10), dtype=np.uint8))

    def test_four_channel_frame_raises_value_error(self):
        detector = make_detector(valid_landmarks())

        with self.assertRaises(ValueError):
            detector.estimate(np.zeros((10, 10, 4), dtype=np.uint8))

    def test_empty_frame_raises_value_error(self):
        detector = make_detector(valid_landmarks())

        with self.assertRaises(ValueError):
            detector.estimate(np.zeros((0, 0, 3), dtype=np.uint8))

    def test_zero_height_or_width_frame_raises_value_error(self):
        detector = make_detector(valid_landmarks())

        for shape in ((0, 10, 3), (10, 0, 3)):
            with self.subTest(shape=shape):
                with self.assertRaises(ValueError):
                    detector.estimate(
                        np.zeros(shape, dtype=np.uint8)
                    )

    def test_unsupported_dtype_frame_raises_value_error(self):
        detector = make_detector(valid_landmarks())

        for dtype in (bool, object):
            with self.subTest(dtype=dtype):
                with self.assertRaises(ValueError):
                    detector.estimate(
                        np.zeros((10, 10, 3), dtype=dtype)
                    )

    def test_valid_synthetic_bgr_frame_is_accepted(self):
        detector = make_detector(valid_landmarks())

        result = detector.estimate(
            np.zeros((10, 10, 3), dtype=np.uint8)
        )

        self.assertIsNotNone(result)
        self.assertAlmostEqual(result["average"]["horizontal"], 0.4)
        self.assertAlmostEqual(result["average"]["vertical"], 0.4)


class GazeFaceCountTests(unittest.TestCase):
    """Stage 6.4.2-E: never use the first face when several are present."""

    def estimate_with_faces(self, faces):
        detector = make_detector(valid_landmarks(), face_list=faces)
        return detector.estimate(frame())

    def face(self):
        return SimpleNamespace(landmark=valid_landmarks())

    def test_no_detected_faces_returns_none(self):
        self.assertIsNone(self.estimate_with_faces(None))

    def test_empty_face_list_returns_none(self):
        self.assertIsNone(self.estimate_with_faces([]))

    def test_exactly_one_face_uses_existing_calculation(self):
        result = self.estimate_with_faces([self.face()])

        self.assertIsNotNone(result)
        self.assertAlmostEqual(result["left_eye"]["horizontal"], 0.5)
        self.assertAlmostEqual(result["left_eye"]["vertical"], 0.5)
        self.assertAlmostEqual(result["right_eye"]["horizontal"], 0.3)
        self.assertAlmostEqual(result["right_eye"]["vertical"], 0.3)
        self.assertAlmostEqual(result["average"]["horizontal"], 0.4)
        self.assertAlmostEqual(result["average"]["vertical"], 0.4)

    def test_two_faces_return_none(self):
        self.assertIsNone(
            self.estimate_with_faces([self.face(), self.face()])
        )

    def test_more_than_two_faces_return_none(self):
        faces = [self.face(), self.face(), self.face()]
        self.assertIsNone(self.estimate_with_faces(faces))


if __name__ == "__main__":
    unittest.main()
