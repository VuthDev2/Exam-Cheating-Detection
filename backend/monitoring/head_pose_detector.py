import cv2
import mediapipe as mp
import numpy as np

import math
import numbers

from collections import deque
from enum import Enum


class CalibrationState(str, Enum):
    IDLE = "IDLE"
    COLLECTING = "COLLECTING"
    CALIBRATED = "CALIBRATED"


class HeadPoseDetector:

    REQUIRED_CALIBRATION_SAMPLES = 30
    MIN_CALIBRATION_ANGLE = -90.0
    MAX_CALIBRATION_ANGLE = 90.0
    ANGLE_NAMES = ("pitch", "yaw", "roll")

    # Rotation from the 3D model frame to the camera frame for a neutral,
    # frontal head. The model uses x right, y up and z toward the viewer.
    # The camera uses x right, y down and z into the scene. So x maps to x,
    # y maps to -y and z maps to -z. This is a 180 degree rotation about x.
    NEUTRAL_HEAD_ROTATION = np.diag([1.0, -1.0, -1.0])

    def __init__(self, smoothing_window=5):

        self.mp_face_mesh = mp.solutions.face_mesh

        self.face_mesh = self.mp_face_mesh.FaceMesh(
            static_image_mode=False,
            max_num_faces=1,
            refine_landmarks=False,
            min_detection_confidence=0.6,
            min_tracking_confidence=0.6
        )

        self.landmark_indices = [1, 152, 33, 263, 61, 291]

        self.model_points = np.array([
            (0.0, 0.0, 0.0),
            (0.0, -330.0, -65.0),
            (-225.0, 170.0, -135.0),
            (225.0, 170.0, -135.0),
            (-150.0, -150.0, -125.0),
            (150.0, -150.0, -125.0)
        ], dtype=np.float64)

        self.history = {
            "pitch": deque(maxlen=smoothing_window),
            "yaw": deque(maxlen=smoothing_window),
            "roll": deque(maxlen=smoothing_window)
        }

        self.calibration_samples = []
        self.baseline = None
        self.calibration_state = CalibrationState.IDLE

    @property
    def is_calibrated(self):
        return (
            self.calibration_state is CalibrationState.CALIBRATED
            and self.baseline is not None
        )

    def calibration_progress(self):
        """Return the calibration state without exposing internal samples."""
        required = self.REQUIRED_CALIBRATION_SAMPLES
        collected = len(self.calibration_samples)

        return {
            "state": self.calibration_state.value,
            "samples": collected,
            "required": required,
            "remaining": max(required - collected, 0),
            "calibrated": self.is_calibrated
        }

    @staticmethod
    def angle_difference(angle, reference):
        """Return the shortest signed angular difference."""
        return (angle - reference + 180) % 360 - 180

    @staticmethod
    def circular_mean(values):
        """Calculate an average while accounting for angle wrapping."""
        values = list(values)

        if not values:
            raise ValueError("circular_mean requires at least one angle")

        radians = np.radians(values)

        sine = np.mean(np.sin(radians))
        cosine = np.mean(np.cos(radians))

        return float(np.degrees(np.arctan2(sine, cosine)))

    @classmethod
    def rotation_matrix_to_angles(cls, rotation_matrix):
        """Convert a head rotation matrix to normalized pitch, yaw, roll.

        ``rotation_matrix`` maps the 3D model points (head frame) into the
        camera frame, as returned by ``solvePnP`` and ``Rodrigues``.

        Step 1 removes the constant model offset. At a neutral pose the
        matrix is ``NEUTRAL_HEAD_ROTATION``, so ``R0.T @ R`` is the identity.
        Angles are then measured from that neutral pose, not from the camera
        axes. This is why a neutral face gives near zero, while the raw
        OpenCV Euler angles give a pitch near +180 or -180 degrees.

        Step 2 decomposes the relative rotation as

            R = Ry(yaw) @ Rx(pitch) @ Rz(roll)

        which is the usual head-pose order: yaw about the vertical axis,
        then pitch about the horizontal axis, then roll about the view axis.
        Expanding that product gives:

            R[0, 2] = sin(yaw) * cos(pitch)
            R[1, 0] = cos(pitch) * sin(roll)
            R[1, 1] = cos(pitch) * cos(roll)
            R[1, 2] = -sin(pitch)
            R[2, 2] = cos(yaw) * cos(pitch)

        so pitch uses atan2 over cos(pitch) >= 0, and yaw and roll follow.
        The result is: pitch in -90..90, yaw and roll in -180..180.
        Pitch and roll are ambiguous only at pitch = +-90 (gimbal lock).

        Sign convention in the head frame (x right, y up, z to viewer):
        positive pitch looks down, positive yaw turns to +x, and positive
        roll turns counter-clockwise in a non-mirrored camera image.

        Returns a dict with ``pitch``, ``yaw`` and ``roll`` in degrees, or
        None when the matrix is missing, malformed, not finite, or at
        gimbal lock (pitch near +/-90 degrees, where yaw and roll are
        ambiguous).
        """
        if rotation_matrix is None:
            return None

        try:
            matrix = np.asarray(rotation_matrix, dtype=np.float64)
        except (TypeError, ValueError):
            return None

        if matrix.shape != (3, 3):
            return None

        if not np.all(np.isfinite(matrix)):
            return None

        relative = cls.NEUTRAL_HEAD_ROTATION.T @ matrix

        horizontal = math.hypot(relative[1, 0], relative[1, 1])

        # Gimbal lock: at pitch near +/-90 degrees the horizontal
        # component vanishes, so yaw and roll cannot be separated.
        # The epsilon is cos(pitch) at about 0.006 degrees from lock:
        # far below real measurement precision, yet it catches the
        # exact degeneracy where atan2(0, 0) would silently return 0.
        if horizontal < 1e-4:
            return None

        pitch = math.atan2(-relative[1, 2], horizontal)
        roll = math.atan2(relative[1, 0], relative[1, 1])
        yaw = math.atan2(relative[0, 2], relative[2, 2])

        return {
            "pitch": math.degrees(pitch),
            "yaw": math.degrees(yaw),
            "roll": math.degrees(roll)
        }

    def _clear_smoothing_history(self):
        for values in self.history.values():
            values.clear()

    @classmethod
    def _valid_angle(cls, value):
        if isinstance(value, bool):
            return None

        if not isinstance(value, numbers.Real):
            return None

        value = float(value)

        if not math.isfinite(value):
            return None

        if not (cls.MIN_CALIBRATION_ANGLE
                <= value
                <= cls.MAX_CALIBRATION_ANGLE):
            return None

        return value

    def _extract_calibration_sample(self, pose):
        """Return a valid raw-angle sample, or None.

        Raw angles are preferred when present, so that the baseline is not
        contaminated by the previous smoothing window.
        """
        if not isinstance(pose, dict):
            return None

        sample = {}

        for name in self.ANGLE_NAMES:

            if name not in pose:
                return None

            value = self._valid_angle(pose[name])

            if value is None:
                return None

            raw_name = f"raw_{name}"

            if raw_name in pose:
                value = self._valid_angle(pose[raw_name])

                if value is None:
                    return None

            sample[name] = value

        return sample

    def smooth_angles(self, angles):

        smoothed = {}

        for name, value in angles.items():

            self.history[name].append(value)

            smoothed[name] = self.circular_mean(
                list(self.history[name])
            )

        return smoothed

    def estimate(self, frame):
        try:
            return self._estimate(frame)
        except Exception:
            # Cleanup boundary only: stale angles must not influence
            # the next successful estimate. The original exception
            # then propagates unchanged; nothing is recovered here.
            self._clear_smoothing_history()
            raise

    def _estimate(self, frame):

        if frame is None:
            raise ValueError("Input frame cannot be None.")

        shape = getattr(frame, "shape", None)

        if (
            not isinstance(shape, tuple)
            or len(shape) != 3
            or any(
                isinstance(dimension, bool)
                or not isinstance(dimension, numbers.Integral)
                for dimension in shape
            )
        ):
            raise ValueError(
                "Input frame must be a three-dimensional BGR image."
            )

        height, width, channels = (int(dimension) for dimension in shape)

        if height <= 0 or width <= 0 or channels != 3:
            raise ValueError(
                "Input frame must be a non-empty BGR image "
                "with exactly three channels."
            )

        try:
            rgb_frame = cv2.cvtColor(
                frame,
                cv2.COLOR_BGR2RGB
            )
        except (cv2.error, TypeError, ValueError, AttributeError) as exc:
            raise ValueError(
                "Input frame must be a valid BGR image."
            ) from exc

        results = self.face_mesh.process(rgb_frame)

        if not results.multi_face_landmarks:
            # Old angles must not leak into the next visible face.
            self._clear_smoothing_history()
            return None

        landmarks = results.multi_face_landmarks[0].landmark

        if len(landmarks) <= max(self.landmark_indices):
            self._clear_smoothing_history()
            return None

        image_points = []

        for index in self.landmark_indices:
            try:
                landmark = landmarks[index]
                x = getattr(landmark, "x", None)
                y = getattr(landmark, "y", None)

                if (
                    isinstance(x, bool)
                    or isinstance(y, bool)
                    or not isinstance(x, numbers.Real)
                    or not isinstance(y, numbers.Real)
                ):
                    raise ValueError("Invalid landmark coordinate.")

                x = float(x)
                y = float(y)

                if not math.isfinite(x) or not math.isfinite(y):
                    raise ValueError("Invalid landmark coordinate.")
            except Exception:
                self._clear_smoothing_history()
                return None

            image_points.append((x * width, y * height))

        image_points = np.array(image_points, dtype=np.float64)

        if not np.all(np.isfinite(image_points)):
            self._clear_smoothing_history()
            return None

        focal_length = width
        center = (width / 2, height / 2)

        camera_matrix = np.array([
            [focal_length, 0, center[0]],
            [0, focal_length, center[1]],
            [0, 0, 1]
        ], dtype=np.float64)

        distortion = np.zeros((4, 1), dtype=np.float64)

        try:
            success, rotation_vector, translation_vector = cv2.solvePnP(
                self.model_points,
                image_points,
                camera_matrix,
                distortion,
                flags=cv2.SOLVEPNP_ITERATIVE
            )
        except cv2.error:
            self._clear_smoothing_history()
            return None

        if not success:
            self._clear_smoothing_history()
            return None

        rotation_matrix, _ = cv2.Rodrigues(rotation_vector)

        raw_angles = self.rotation_matrix_to_angles(rotation_matrix)

        if raw_angles is None:
            self._clear_smoothing_history()
            return None

        # Debug-only OpenCV Euler angles. Computed after validation so a
        # failure here can never discard a valid pose.
        try:
            opencv_euler = cv2.decomposeProjectionMatrix(
                np.hstack((rotation_matrix, translation_vector))
            )[6].flatten()

            debug_euler = {
                "pitch": float(opencv_euler[0]),
                "yaw": float(opencv_euler[1]),
                "roll": float(opencv_euler[2])
            }
        except Exception:
            debug_euler = {"pitch": None, "yaw": None, "roll": None}

        smoothed = self.smooth_angles(raw_angles)

        output = {
            **smoothed,
            # Normalized, unsmoothed angles relative to a neutral face.
            "raw_pitch": raw_angles["pitch"],
            "raw_yaw": raw_angles["yaw"],
            "raw_roll": raw_angles["roll"],
            # Raw OpenCV Euler angles, for debugging only. None on failure.
            "opencv_euler_pitch": debug_euler["pitch"],
            "opencv_euler_yaw": debug_euler["yaw"],
            "opencv_euler_roll": debug_euler["roll"],
            "calibrated": self.is_calibrated,
            "calibration_state": self.calibration_state.value
        }

        if self.baseline is not None:

            output["relative_pitch"] = self.angle_difference(
                smoothed["pitch"],
                self.baseline["pitch"]
            )

            output["relative_yaw"] = self.angle_difference(
                smoothed["yaw"],
                self.baseline["yaw"]
            )

            output["relative_roll"] = self.angle_difference(
                smoothed["roll"],
                self.baseline["roll"]
            )

        return output

    def start_calibration(self):
        """Discard any old baseline and begin a new 30-sample collection."""
        self.baseline = None
        self.calibration_samples.clear()
        self.calibration_state = CalibrationState.COLLECTING
        self._clear_smoothing_history()

    def add_calibration_sample(self, pose):

        # Compatibility: callers may add samples without start_calibration().
        if self.calibration_state is CalibrationState.IDLE:
            self.start_calibration()

        if self.calibration_state is CalibrationState.CALIBRATED:
            return False

        if len(self.calibration_samples) >= \
                self.REQUIRED_CALIBRATION_SAMPLES:
            return False

        sample = self._extract_calibration_sample(pose)

        if sample is None:
            return False

        self.calibration_samples.append(sample)

        return True

    def finish_calibration(self):

        required = self.REQUIRED_CALIBRATION_SAMPLES

        if self.calibration_state is CalibrationState.CALIBRATED:
            raise ValueError("Calibration is already complete.")

        if len(self.calibration_samples) < required:
            raise ValueError(
                f"Calibration requires {required} valid samples; "
                f"{len(self.calibration_samples)} collected."
            )

        baseline = {
            name: self.circular_mean([
                sample[name]
                for sample in self.calibration_samples
            ])
            for name in self.ANGLE_NAMES
        }

        self.baseline = baseline
        self.calibration_state = CalibrationState.CALIBRATED
        self.calibration_samples.clear()
        self._clear_smoothing_history()

        return self.baseline

    def reset_calibration(self):

        self.baseline = None
        self.calibration_samples.clear()
        self.calibration_state = CalibrationState.IDLE
        self._clear_smoothing_history()

    def close(self):
        self.face_mesh.close()
