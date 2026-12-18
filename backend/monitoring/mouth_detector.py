import math
import numbers

import cv2
import mediapipe as mp
import numpy as np


class MouthDetector:
    """Estimate mouth openness from a single face using MediaPipe FaceMesh.

    Returns a dict with an ``openness`` ratio (vertical lip distance
    divided by horizontal mouth width), or ``None`` when no single
    unambiguous face is available. Values near 0 mean a closed mouth.
    """

    def __init__(self):
        self.mp_face_mesh = mp.solutions.face_mesh

        self.face_mesh = self.mp_face_mesh.FaceMesh(
            static_image_mode=False,
            max_num_faces=1,
            refine_landmarks=True,
            min_detection_confidence=0.6,
            min_tracking_confidence=0.6,
        )

        # Lip landmarks (MediaPipe FaceMesh).
        self.upper_lip = 13
        self.lower_lip = 14
        self.left_corner = 61
        self.right_corner = 291

    def estimate(self, frame):
        if frame is None:
            raise ValueError("Input frame cannot be None.")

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

        if len(results.multi_face_landmarks) != 1:
            return None

        landmarks = results.multi_face_landmarks[0].landmark

        required_indices = (
            self.upper_lip,
            self.lower_lip,
            self.left_corner,
            self.right_corner,
        )

        try:
            if len(landmarks) <= max(required_indices):
                return None
        except TypeError:
            return None

        def valid_coordinate(landmark, attribute):
            try:
                value = getattr(landmark, attribute, None)
            except Exception:
                return None

            if isinstance(value, bool) or not isinstance(
                value, numbers.Real
            ):
                return None

            try:
                number = float(value)
            except (OverflowError, TypeError, ValueError):
                return None

            if not math.isfinite(number):
                return None

            return number

        upper = landmarks[self.upper_lip]
        lower = landmarks[self.lower_lip]
        left = landmarks[self.left_corner]
        right = landmarks[self.right_corner]

        ux = valid_coordinate(upper, "x")
        uy = valid_coordinate(upper, "y")
        lx = valid_coordinate(lower, "x")
        ly = valid_coordinate(lower, "y")
        llx = valid_coordinate(left, "x")
        lrx = valid_coordinate(right, "x")

        if None in (ux, uy, lx, ly, llx, lrx):
            return None

        vertical = abs(ly - uy)
        horizontal = abs(lrx - llx)

        if (
            not math.isfinite(vertical)
            or not math.isfinite(horizontal)
            or horizontal < 1e-6
        ):
            return None

        openness = vertical / horizontal

        if not math.isfinite(openness):
            return None

        return {"openness": float(openness)}

    def close(self):
        self.face_mesh.close()
