import math
import numbers

import cv2
import mediapipe as mp
import numpy as np


class GazeDetector:
    def __init__(self):
        self.mp_face_mesh = mp.solutions.face_mesh

        self.face_mesh = self.mp_face_mesh.FaceMesh(
            static_image_mode=False,
            max_num_faces=1,
            refine_landmarks=True,
            min_detection_confidence=0.6,
            min_tracking_confidence=0.6
        )

        # Iris and eye landmark indices
        self.left_eye = {
            "iris": 468,
            "left": 33,
            "right": 133,
            "top": 159,
            "bottom": 145
        }

        self.right_eye = {
            "iris": 473,
            "left": 362,
            "right": 263,
            "top": 386,
            "bottom": 374
        }

    def estimate(self, frame):
        if frame is None:
            raise ValueError("Input frame cannot be None.")

        # Validate before conversion so ordinary bad input raises
        # ValueError here, not an OpenCV error from cvtColor.
        # A valid frame matches what the pipeline expects: a 3-D numeric
        # BGR image (uint8 is the camera form; other numeric dtypes are
        # left for cv2/MediaPipe, as before).
        if not isinstance(frame, np.ndarray):
            raise ValueError(
                "Input frame must be a NumPy array."
            )

        if frame.ndim != 3:
            raise ValueError(
                "Input frame must be a three-dimensional BGR image."
            )

        height, width, channels = frame.shape

        if channels != 3:
            raise ValueError(
                "Input frame must have exactly three channels."
            )

        if height <= 0 or width <= 0:
            raise ValueError(
                "Input frame must be a non-empty BGR image "
                "with non-zero height and width."
            )

        if frame.dtype.kind not in "uif":
            raise ValueError(
                "Input frame must use a supported numeric data type "
                "(unsigned integer, signed integer, or float)."
            )

        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = self.face_mesh.process(rgb_frame)

        if not results.multi_face_landmarks:
            return None

        # Use only an unambiguous single face. With more than one face,
        # silently taking the first one could report the wrong person.
        if len(results.multi_face_landmarks) != 1:
            return None

        landmarks = results.multi_face_landmarks[0].landmark

        # All required indices must exist before any landmark is read.
        # The largest index comes from the eye definitions above
        # (right iris, 473), so the list must hold at least 474 points.
        required_indices = (
            list(self.left_eye.values()) + list(self.right_eye.values())
        )

        try:
            if len(landmarks) <= max(required_indices):
                return None
        except TypeError:
            return None

        def valid_coordinate(landmark, attribute):
            """Return a finite float coordinate, or None if it is invalid."""
            try:
                value = getattr(landmark, attribute, None)
            except Exception:
                return None

            if isinstance(value, bool) or not isinstance(value, numbers.Real):
                return None

            try:
                number = float(value)
            except (OverflowError, TypeError, ValueError):
                return None

            if not math.isfinite(number):
                return None

            return number

        def calculate_eye(eye):
            iris = landmarks[eye["iris"]]

            left = landmarks[eye["left"]]
            right = landmarks[eye["right"]]
            top = landmarks[eye["top"]]
            bottom = landmarks[eye["bottom"]]

            iris_x = valid_coordinate(iris, "x")
            iris_y = valid_coordinate(iris, "y")
            left_x = valid_coordinate(left, "x")
            right_x = valid_coordinate(right, "x")
            top_y = valid_coordinate(top, "y")
            bottom_y = valid_coordinate(bottom, "y")

            if None in (iris_x, iris_y, left_x, right_x, top_y, bottom_y):
                return None

            horizontal_width = abs(right_x - left_x)
            vertical_height = abs(bottom_y - top_y)

            if (
                not math.isfinite(horizontal_width)
                or not math.isfinite(vertical_height)
                or horizontal_width < 1e-6
                or vertical_height < 1e-6
            ):
                return None

            horizontal = (
                iris_x - min(left_x, right_x)
            ) / horizontal_width

            vertical = (
                iris_y - min(top_y, bottom_y)
            ) / vertical_height

            if not math.isfinite(horizontal) or not math.isfinite(vertical):
                return None

            return {
                "horizontal": float(horizontal),
                "vertical": float(vertical)
            }

        left_result = calculate_eye(self.left_eye)
        right_result = calculate_eye(self.right_eye)

        if left_result is None or right_result is None:
            return None

        result = {
            "left_eye": left_result,
            "right_eye": right_result,
            "average": {
                "horizontal": (
                    left_result["horizontal"]
                    + right_result["horizontal"]
                ) / 2,
                "vertical": (
                    left_result["vertical"]
                    + right_result["vertical"]
                ) / 2
            }
        }

        # The average can overflow to infinity even when each eye value
        # is finite. Reject the whole result if any output is not finite.
        # Finite values outside 0..1 are kept unchanged (no clamp here).
        for eye_result in result.values():
            for value in eye_result.values():
                if not math.isfinite(value):
                    return None

        return result

    def close(self):
        self.face_mesh.close()
