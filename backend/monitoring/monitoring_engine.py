import math
import time

import cv2

from monitoring.face_detector import FaceDetector
from monitoring.head_pose_detector import (
    CalibrationState,
    HeadPoseDetector
)
from monitoring.gaze_detector import GazeDetector
from monitoring.event_logger import EventLogger


# Detector input/processing errors that must not stop the rest of
# a frame. This matches RECOVERABLE_FRAME_ERRORS in main.py. Any
# other error (for example AttributeError from a programming bug)
# still escapes.
DETECTOR_RECOVERABLE_ERRORS = (
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    OSError,
    RuntimeError,
    cv2.error,
)

# Kept as an alias: gaze isolation (Stage 6.4.2-D) uses this name.
GAZE_RECOVERABLE_ERRORS = DETECTOR_RECOVERABLE_ERRORS


class MonitoringEngine:
    def __init__(
        self,
        face_detector=None,
        head_pose_detector=None,
        gaze_detector=None,
        event_logger=None,
        head_movement_threshold=25.0,
        cooldown_seconds=5.0
    ):
        if isinstance(cooldown_seconds, bool) or not isinstance(
            cooldown_seconds, (int, float)
        ):
            raise ValueError("cooldown_seconds must be a number")

        cooldown = float(cooldown_seconds)

        if not math.isfinite(cooldown) or cooldown < 0:
            raise ValueError(
                "cooldown_seconds must be zero or a finite number"
            )

        self.face_detector = face_detector or FaceDetector()
        self.head_pose_detector = head_pose_detector or HeadPoseDetector()
        self.gaze_detector = gaze_detector or GazeDetector()
        self.event_logger = event_logger or EventLogger()

        self.previous_states = {}
        self.last_event_times = {}
        self._closed = False
        # Event thresholds and cooldowns
        self.cooldown_seconds = cooldown
        self.head_movement_threshold = head_movement_threshold

        # Calibration must finish before head movement is evaluated.
        self.start_calibration()

    @property
    def calibration_progress(self):
        return self.head_pose_detector.calibration_progress()

    @property
    def is_calibrated(self):
        return self.head_pose_detector.is_calibrated

    def start_calibration(self):
        """Start a new calibration and disable head movement checks."""
        self.head_pose_detector.start_calibration()

        # A new baseline invalidates any previous head-movement state.
        self.previous_states["HEAD_ORIENTATION_CHANGE"] = False
        # Clear only this event's cooldown. Face-count cooldowns stay.
        self.last_event_times.pop("HEAD_ORIENTATION_CHANGE", None)

    def restart_calibration(self):
        self.start_calibration()

    def _log_if_changed(self, event_type, active, description,
                        confidence=None, face_count=None):
        """Write one new event. Return True only after a record.

        Return False when no write occurs: inactive condition,
        episode already reported, or cooldown suppression. The
        reported state and cooldown time are set only after the
        logger returns successfully.
        """

        if not active:
            self.previous_states[event_type] = False
            return False

        # This episode was already reported. Do not log it again.
        if self.previous_states.get(event_type, False):
            return False

        now = time.monotonic()
        last_time = self.last_event_times.get(event_type)

        # No previous log for this event type: eligible at once.
        # Otherwise wait until this event type's cooldown expires.
        # Leave the state unreported (False) while waiting, so the
        # next frame retries instead of losing the event.
        if (
            last_time is not None
            and now - last_time < self.cooldown_seconds
        ):
            self.previous_states[event_type] = False
            return False

        # Only mark reported after the write succeeds. If log_event
        # raises, the state stays False and a later frame can retry.
        self.event_logger.log_event(
            event_type=event_type,
            description=description,
            confidence=confidence,
            face_count=face_count
        )
        self.last_event_times[event_type] = now
        self.previous_states[event_type] = True
        return True

    def _log_event_if_changed(self, event_type, active, description,
                              face_count, confidence=None):
        """Log one event without aborting the frame.

        Shared by face-count events and the head-orientation event.
        A recoverable logging failure (for example a disk error) is
        swallowed here, so the rest of the frame can still run and
        ``process_frame`` returns a complete observation. ``_log_if_changed``
        marks an event as reported only after a successful write, so a
        failed write leaves the state unreported and a later eligible
        frame retries it. Unexpected errors still escape.
        Return True only when a record was written this call;
        a recoverable failure returns False.
        """
        try:
            return self._log_if_changed(
                event_type,
                active,
                description,
                confidence=confidence,
                face_count=face_count
            )
        except DETECTOR_RECOVERABLE_ERRORS:
            return False

    def _detect_faces(self, frame):
        """Return the face list, or None if face detection fails.

        Only expected detector errors are caught; unexpected errors
        (for example AttributeError) still escape. A successful
        empty result is ``[]`` (zero faces). ``None`` means the
        face count is unknown for this frame, not that no face
        is present.
        """
        try:
            return self.face_detector.detect(frame)
        except DETECTOR_RECOVERABLE_ERRORS:
            return None

    def _estimate_head_pose(self, frame):
        """Return the head pose, or None if head-pose processing fails.

        Only expected input/processing errors are caught. A failure
        here means "unknown pose" for this frame: no calibration
        sample, no head state change, and no event from the failure.
        Gaze and face-count handling still run normally.
        """
        try:
            return self.head_pose_detector.estimate(frame)
        except DETECTOR_RECOVERABLE_ERRORS:
            return None

    def _estimate_gaze(self, frame):
        """Return the gaze result, or None if gaze processing fails.

        Only expected input/processing errors are caught. A failure
        here must not block calibration or head-pose evaluation
        for this frame, and it never creates an event by itself.
        """
        try:
            return self.gaze_detector.estimate(frame)
        except GAZE_RECOVERABLE_ERRORS:
            return None

    def _update_calibration(self, pose):
        """Collect one sample and finish at the required count."""
        if pose is None:
            return

        detector = self.head_pose_detector

        if detector.calibration_state is not CalibrationState.COLLECTING:
            return

        if not detector.add_calibration_sample(pose):
            return

        progress = detector.calibration_progress()

        if progress["samples"] >= progress["required"]:
            detector.finish_calibration()

    def process_frame(self, frame):
        # Event types written to the CSV during this frame only.
        # A new list each frame, so lines never stay stale.
        recorded_events = []

        faces = self._detect_faces(frame)

        if faces is None:
            # Unknown face count. Do not treat this as zero faces:
            # no face-count event, no head pose or gaze, no
            # calibration sample, and no change to episode state.
            return {
                "face_count": None,
                "head_pose": None,
                "gaze": None,
                "calibration": self.calibration_progress,
                "recorded_events": recorded_events,
            }

        face_count = len(faces)

        observations = {
            "face_count": face_count,
            "head_pose": None,
            "gaze": None
        }

        if self._log_event_if_changed(
            "NO_FACE_DETECTED",
            face_count == 0,
            "No face detected in the camera frame.",
            face_count
        ):
            recorded_events.append("NO_FACE_DETECTED")

        if self._log_event_if_changed(
            "MULTIPLE_FACES",
            face_count > 1,
            "Multiple faces detected in the camera frame.",
            face_count
        ):
            recorded_events.append("MULTIPLE_FACES")

        if face_count == 1:
            pose = self._estimate_head_pose(frame)

            observations["head_pose"] = pose
            observations["gaze"] = self._estimate_gaze(frame)

            if pose is not None:
                self._update_calibration(pose)

            if self.is_calibrated and pose is not None:
                relative_yaw = pose.get("relative_yaw")

                if relative_yaw is not None:
                    # Observation only, not a cheating classification.
                    head_turned = (
                        abs(relative_yaw) > self.head_movement_threshold
                    )

                    if self._log_event_if_changed(
                        "HEAD_ORIENTATION_CHANGE",
                        head_turned,
                        "Head orientation is outside the "
                        "configured range.",
                        face_count=face_count
                    ):
                        recorded_events.append(
                            "HEAD_ORIENTATION_CHANGE")
                # Unknown relative yaw: skip the state update. A dropout
                # must not reset the episode state or cause a duplicate.
            # Unknown pose or not calibrated: skip the state update.
            # Only a measured yaw may change HEAD_ORIENTATION_CHANGE.

        # Progress only, never the internal sample list.
        observations["calibration"] = self.calibration_progress
        observations["recorded_events"] = recorded_events

        return observations

    def close(self):
        """Close each detector once; one failure must not block others.

        Ordinary cleanup errors are reported and swallowed so the
        caller (for example main's finally block) still sees any
        original error. BaseException still propagates.
        """
        if self._closed:
            return
        self._closed = True

        try:
            self.face_detector.close()
        except Exception:
            print("[MONITOR] Cleanup step failed: "
                  "face_detector.close")

        try:
            self.head_pose_detector.close()
        except Exception:
            print("[MONITOR] Cleanup step failed: "
                  "head_pose_detector.close")

        try:
            self.gaze_detector.close()
        except Exception:
            print("[MONITOR] Cleanup step failed: "
                  "gaze_detector.close")
