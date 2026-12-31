import math
import numbers
import threading
import time
import uuid
from datetime import datetime, timezone

import cv2

from monitoring.event_logger import EventLogger
from monitoring.event_record import SinkFailure, StructuredEventRecord

from monitoring.face_detector import FaceDetector
from monitoring.gaze_detector import GazeDetector
from monitoring.mouth_detector import MouthDetector
from monitoring.head_pose_detector import (
    CalibrationState,
    HeadPoseDetector
)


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

# Default capacity for retained structured-handoff failures
# (Stage 8.3-K2). At the default 5s cooldown with 3 event types
# about 0.6 failures are added per second at most, so 256 holds
# several minutes of total sink outage. The store never drops an
# older failure to make room: a new failure past capacity is
# counted and reported, not silently stored.
DEFAULT_SINK_FAILURE_CAPACITY = 256


class MonitoringEngine:
    def __init__(
        self,
        face_detector=None,
        head_pose_detector=None,
        gaze_detector=None,
        mouth_detector=None,
        object_detector=None,
        event_logger=None,
        event_sink=None,
        sink_failure_capacity=DEFAULT_SINK_FAILURE_CAPACITY,
        head_movement_threshold=25.0,
        cooldown_seconds=5.0,
        # Measured at the browser frame size (640x480): a frontal
        # face is within 0.01 of center, while a sideways eye glance
        # reaches 0.12 to 0.13. 0.10 separates the two.
        gaze_deviation_threshold=0.10,
        gaze_consecutive_frames=5,
        mouth_openness_threshold=0.5,
        mouth_consecutive_frames=5,
        audio_threshold=0.08,
        audio_consecutive_frames=3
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

        if (
            isinstance(gaze_deviation_threshold, bool)
            or not isinstance(gaze_deviation_threshold, numbers.Real)
        ):
            raise ValueError(
                "gaze_deviation_threshold must be a number"
            )

        gaze_threshold = float(gaze_deviation_threshold)

        if not math.isfinite(gaze_threshold) or gaze_threshold < 0:
            raise ValueError(
                "gaze_deviation_threshold must be zero or a "
                "finite number"
            )

        if (
            isinstance(gaze_consecutive_frames, bool)
            or not isinstance(gaze_consecutive_frames, int)
            or gaze_consecutive_frames < 1
        ):
            raise ValueError(
                "gaze_consecutive_frames must be a positive integer"
            )

        if (
            isinstance(mouth_openness_threshold, bool)
            or not isinstance(mouth_openness_threshold, numbers.Real)
        ):
            raise ValueError(
                "mouth_openness_threshold must be a number"
            )

        mouth_threshold = float(mouth_openness_threshold)

        if not math.isfinite(mouth_threshold) or mouth_threshold < 0:
            raise ValueError(
                "mouth_openness_threshold must be zero or a "
                "finite number"
            )

        if (
            isinstance(mouth_consecutive_frames, bool)
            or not isinstance(mouth_consecutive_frames, int)
            or mouth_consecutive_frames < 1
        ):
            raise ValueError(
                "mouth_consecutive_frames must be a positive integer"
            )

        if (
            isinstance(sink_failure_capacity, bool) or not isinstance(
                sink_failure_capacity, int
            )
            or sink_failure_capacity < 0
        ):
            raise ValueError(
                "sink_failure_capacity must be a non-negative integer"
            )

        if (
            isinstance(audio_threshold, bool)
            or not isinstance(audio_threshold, numbers.Real)
        ):
            raise ValueError("audio_threshold must be a number")

        audio_threshold_value = float(audio_threshold)

        if not math.isfinite(audio_threshold_value) or audio_threshold_value < 0:
            raise ValueError(
                "audio_threshold must be zero or a finite number"
            )

        if (
            isinstance(audio_consecutive_frames, bool)
            or not isinstance(audio_consecutive_frames, int)
            or audio_consecutive_frames < 1
        ):
            raise ValueError(
                "audio_consecutive_frames must be a positive integer"
            )

        # Build detectors one by one. If a later constructor fails,
        # close every detector built so far, then re-raise the
        # original error. Cleanup failures never replace it.
        built = []
        try:
            self.face_detector = face_detector or FaceDetector()
            built.append(self.face_detector)
            self.head_pose_detector = (
                head_pose_detector or HeadPoseDetector())
            built.append(self.head_pose_detector)
            self.gaze_detector = gaze_detector or GazeDetector()
            built.append(self.gaze_detector)
            self.mouth_detector = mouth_detector or MouthDetector()
            built.append(self.mouth_detector)
        except Exception:
            for detector in built:
                try:
                    detector.close()
                except Exception:
                    print("[MONITOR] Cleanup step failed: "
                          "detector.close during engine construction")
            raise

        # Object detection is optional. When no detector is given,
        # the engine skips it. The online worker injects one.
        self.object_detector = object_detector
        self.event_logger = event_logger or EventLogger()
        # Optional structured record sink (Stage 8.3-K). The
        # desktop path passes none and behaves as before.
        self.event_sink = event_sink
        # Bounded, thread-safe store for failed structured
        # handoffs (Stage 8.3-K2). One lock protects the store
        # and both counters. The internal list is never exposed:
        # callers use snapshot_sink_failures() and
        # acknowledge_sink_failures(). Entries are SinkFailure
        # values (record, compact error text) - never exception
        # objects.
        self.sink_failure_capacity = sink_failure_capacity
        self._sink_failure_lock = threading.Lock()
        self._sink_failures = []
        self._sink_failure_total = 0
        self._sink_failure_dropped = 0

        self.previous_states = {}
        self.last_event_times = {}
        self._closed = False
        # Event thresholds and cooldowns
        self.cooldown_seconds = cooldown
        self.head_movement_threshold = head_movement_threshold
        self.gaze_deviation_threshold = gaze_threshold
        self.gaze_consecutive_frames = gaze_consecutive_frames
        self._gaze_away_frames = 0
        self.mouth_openness_threshold = mouth_threshold
        self.mouth_consecutive_frames = mouth_consecutive_frames
        self._mouth_open_frames = 0
        self.audio_threshold = audio_threshold_value
        self.audio_consecutive_frames = audio_consecutive_frames
        self._audio_loud_frames = 0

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
        self.previous_states["MOUTH_MOVEMENT"] = False
        # Clear only this event's cooldown. Face-count cooldowns stay.
        self.last_event_times.pop("HEAD_ORIENTATION_CHANGE", None)
        self.last_event_times.pop("MOUTH_MOVEMENT", None)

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
        # Structured handoff (Stage 8.3-K): only after the CSV
        # write succeeds. The record is built once here, so a
        # later retry of this same record keeps the same id and
        # occurred_at. A sink failure is observable and never
        # changes the CSV result: the episode still counts as
        # recorded for CSV (recorded_events) purposes, and the
        # failure is stored in the bounded failure store plus
        # printed. It never claims database persistence.
        if self.event_sink is not None:
            record = StructuredEventRecord(
                id=str(uuid.uuid4()),
                event_type=event_type,
                description=description,
                confidence=confidence,
                face_count=face_count,
                occurred_at=datetime.now(timezone.utc),
            )
            try:
                self.event_sink.emit(record)
            except Exception as error:
                self._retain_sink_failure(record, error)
        self.last_event_times[event_type] = now
        self.previous_states[event_type] = True
        return True

    def _retain_sink_failure(self, record, error):
        """Store one failed handoff, or count it as dropped.

        Called from the frame loop after a successful CSV write.
        Never blocks: it only takes the store lock briefly. When
        the store is full the new failure is not retained and no
        older failure is removed. The dropped counter grows and a
        printed warning names the dropped record ID. Only compact
        error text is kept, never the exception object.

        ``sink_failure_total`` counts every failed handoff,
        including dropped ones. Retained plus dropped therefore
        never exceeds the total.
        """
        error_description = f"{type(error).__name__}: {error}"
        dropped_id = None
        with self._sink_failure_lock:
            self._sink_failure_total += 1
            if len(self._sink_failures) < self.sink_failure_capacity:
                self._sink_failures.append(
                    SinkFailure(record, error_description))
            else:
                self._sink_failure_dropped += 1
                dropped_id = record.id
        print(
            "[MONITOR] Structured event handoff failed. "
            f"event_type={record.event_type} "
            f"error={error_description}"
        )
        if dropped_id is not None:
            print(
                "[MONITOR] WARNING: structured event failure could "
                "not be retained because the failure store is full. "
                f"event_type={record.event_type} id={dropped_id} "
                f"dropped_total={self.sink_failure_dropped_count}"
            )

    def snapshot_sink_failures(self):
        """Return a copy of the retained failures, oldest first.

        Each item is a SinkFailure(record, error_description)
        with the original immutable record. The store is not
        changed. Safe to call while the frame loop appends.
        """
        with self._sink_failure_lock:
            return list(self._sink_failures)

    def acknowledge_sink_failures(self, records):
        """Remove acknowledged failures by canonical event ID.

        ``records`` is normally the records from a snapshot, but
        any object with an ``id`` attribute works. Only records
        still retained are removed. Unknown IDs and repeated
        acknowledgement change nothing and remove nothing extra.
        Returns the number of entries removed.
        """
        ids = {record.id for record in records}
        if not ids:
            return 0
        with self._sink_failure_lock:
            before = len(self._sink_failures)
            self._sink_failures = [
                failure for failure in self._sink_failures
                if failure.record.id not in ids
            ]
            return before - len(self._sink_failures)

    @property
    def sink_failure_total_count(self):
        """All failed handoffs ever seen, dropped ones included."""
        with self._sink_failure_lock:
            return self._sink_failure_total

    @property
    def sink_failure_dropped_count(self):
        """Failed handoffs not retained because the store was full."""
        with self._sink_failure_lock:
            return self._sink_failure_dropped

    @property
    def retained_sink_failure_count(self):
        """Failures currently held in the store."""
        with self._sink_failure_lock:
            return len(self._sink_failures)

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

    def _estimate_mouth(self, frame):
        """Return the mouth result, or None if mouth processing fails.

        Only expected input/processing errors are caught.
        """
        try:
            return self.mouth_detector.estimate(frame)
        except DETECTOR_RECOVERABLE_ERRORS:
            return None

    def _detect_objects(self, frame):
        """Return raw object detections, or None if detection fails."""
        if self.object_detector is None:
            return None
        try:
            return self.object_detector.detect(frame)
        except DETECTOR_RECOVERABLE_ERRORS:
            return None

    @staticmethod
    def _normalize_objects(objects, frame):
        """Return object boxes as normalized 0..1 rectangles."""
        if not isinstance(objects, (list, tuple)):
            return []
        try:
            height, width = frame.shape[:2]
        except Exception:
            return []
        if not width or not height:
            return []
        result = []
        for item in objects:
            if not isinstance(item, dict):
                continue
            bbox = item.get("bbox")
            if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
                continue
            x1, y1, x2, y2 = bbox
            confidence = item.get("confidence")
            result.append(
                {
                    "label": str(item.get("label") or ""),
                    "prohibited": bool(item.get("prohibited")),
                    "x": max(0.0, min(1.0, x1 / width)),
                    "y": max(0.0, min(1.0, y1 / height)),
                    "width": max(0.0, min(1.0, (x2 - x1) / width)),
                    "height": max(0.0, min(1.0, (y2 - y1) / height)),
                    "confidence": (
                        float(confidence)
                        if isinstance(confidence, numbers.Real)
                        and not isinstance(confidence, bool)
                        else None
                    ),
                }
            )
        return result

    @staticmethod
    def _prohibited_labels(objects):
        labels = []
        if not isinstance(objects, (list, tuple)):
            return labels
        for item in objects:
            if not isinstance(item, dict) or not item.get("prohibited"):
                continue
            label = str(item.get("label") or "").strip()
            if label and label not in labels:
                labels.append(label)
        return labels

    def process_audio(self, level):
        """Evaluate one microphone loudness sample (0..1).

        A sustained loud signal creates a VOICE_DETECTED event through
        the same sink and CSV logger as frame events. Returns the list
        of recorded event types (empty when nothing was written).
        """
        if isinstance(level, bool) or not isinstance(level, numbers.Real):
            return []
        try:
            value = float(level)
        except (OverflowError, TypeError, ValueError):
            return []
        if not math.isfinite(value) or value < 0:
            return []
        if value > self.audio_threshold:
            self._audio_loud_frames += 1
        else:
            self._audio_loud_frames = 0
        sustained = (
            self._audio_loud_frames >= self.audio_consecutive_frames
        )
        recorded = []
        if self._log_if_changed(
            "VOICE_DETECTED",
            sustained,
            "Voice or whispering detected in the student's environment.",
            confidence=min(1.0, value),
            face_count=None,
        ):
            recorded.append("VOICE_DETECTED")
        return recorded

    @staticmethod
    def _mouth_openness(mouth):
        """Return the mouth openness value, or None if malformed."""
        if not isinstance(mouth, dict):
            return None

        openness = mouth.get("openness")

        if isinstance(openness, bool) or not isinstance(
            openness, numbers.Real
        ):
            return None

        try:
            value = float(openness)
        except (OverflowError, TypeError, ValueError):
            return None

        if not math.isfinite(value):
            return None

        return value

    def _evaluate_mouth(self, mouth, face_count):
        """Record MOUTH_MOVEMENT after sustained mouth openness."""
        openness = self._mouth_openness(mouth)

        if openness is None:
            return False

        if openness > self.mouth_openness_threshold:
            self._mouth_open_frames += 1
        else:
            self._mouth_open_frames = 0

        sustained = (
            self._mouth_open_frames >= self.mouth_consecutive_frames
        )

        return self._log_event_if_changed(
            "MOUTH_MOVEMENT",
            sustained,
            "Mouth stayed open beyond the configured range.",
            face_count=face_count
        )

    @staticmethod
    def _gaze_deviation(gaze):
        """Return the horizontal distance from eye-gaze center, or None.

        ``GazeDetector`` reports the average iris position as a normalized
        horizontal value where about 0.5 is centered. A missing or
        malformed result returns None so an unknown gaze reading never
        changes the eye-movement episode state.
        """
        if not isinstance(gaze, dict):
            return None

        average = gaze.get("average")

        if not isinstance(average, dict):
            return None

        horizontal = average.get("horizontal")

        if isinstance(horizontal, bool) or not isinstance(
            horizontal, numbers.Real
        ):
            return None

        try:
            value = float(horizontal)
        except (OverflowError, TypeError, ValueError):
            return None

        if not math.isfinite(value):
            return None

        return abs(value - 0.5)

    def _evaluate_gaze(self, gaze, face_count):
        """Record EYE_MOVEMENT after sustained gaze deviation.

        A single noisy frame must not create an event: the deviation must
        last for ``gaze_consecutive_frames`` valid readings. An unknown
        gaze reading leaves the counter and episode state unchanged, so
        a short dropout neither creates nor clears an event.
        """
        deviation = self._gaze_deviation(gaze)

        if deviation is None:
            return False

        if deviation > self.gaze_deviation_threshold:
            self._gaze_away_frames += 1
        else:
            self._gaze_away_frames = 0

        sustained = (
            self._gaze_away_frames >= self.gaze_consecutive_frames
        )

        return self._log_event_if_changed(
            "EYE_MOVEMENT",
            sustained,
            "Eye gaze stayed away from the screen center.",
            face_count=face_count
        )

    @staticmethod
    def _normalize_faces(faces, frame):
        """Return face boxes as normalized 0..1 rectangles for display."""
        try:
            height, width = frame.shape[:2]
        except Exception:
            return []
        if not width or not height:
            return []
        boxes = []
        for face in faces:
            if not isinstance(face, dict):
                continue
            bbox = face.get("bbox")
            if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
                continue
            x1, y1, x2, y2 = bbox
            confidence = face.get("confidence")
            boxes.append(
                {
                    "x": max(0.0, min(1.0, x1 / width)),
                    "y": max(0.0, min(1.0, y1 / height)),
                    "width": max(0.0, min(1.0, (x2 - x1) / width)),
                    "height": max(0.0, min(1.0, (y2 - y1) / height)),
                    "confidence": (
                        float(confidence)
                        if isinstance(confidence, numbers.Real)
                        and not isinstance(confidence, bool)
                        else None
                    ),
                }
            )
        return boxes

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
                "faces": None,
                "objects": None,
                "head_pose": None,
                "gaze": None,
                "mouth": None,
                "calibration": self.calibration_progress,
                "recorded_events": recorded_events,
                "active_states": [
                    k for k, v in self.previous_states.items() if v
                ],
            }

        face_count = len(faces)

        observations = {
            "face_count": face_count,
            "faces": self._normalize_faces(faces, frame),
            "head_pose": None,
            "gaze": None,
            "mouth": None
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

        raw_objects = self._detect_objects(frame)
        normalized_objects = self._normalize_objects(raw_objects, frame)
        observations["objects"] = normalized_objects
        prohibited_labels = self._prohibited_labels(raw_objects)
        object_confidence = None
        if prohibited_labels:
            scores = [
                float(item["confidence"])
                for item in (raw_objects or [])
                if isinstance(item, dict)
                and item.get("prohibited")
                and isinstance(item.get("confidence"), numbers.Real)
                and not isinstance(item.get("confidence"), bool)
            ]
            if scores:
                object_confidence = max(scores)
        object_description = (
            "Prohibited object detected: "
            + ", ".join(prohibited_labels)
            if prohibited_labels
            else "No prohibited object detected."
        )
        if self._log_event_if_changed(
            "PROHIBITED_OBJECT",
            bool(prohibited_labels),
            object_description,
            face_count=face_count,
            confidence=object_confidence,
        ):
            recorded_events.append("PROHIBITED_OBJECT")

        if face_count == 1:
            pose = self._estimate_head_pose(frame)

            observations["head_pose"] = pose
            observations["gaze"] = self._estimate_gaze(frame)
            observations["mouth"] = self._estimate_mouth(frame)

            if self._evaluate_gaze(
                observations["gaze"], face_count
            ):
                recorded_events.append("EYE_MOVEMENT")

            if self._evaluate_mouth(
                observations["mouth"], face_count
            ):
                recorded_events.append("MOUTH_MOVEMENT")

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
        observations["active_states"] = [
            k for k, v in self.previous_states.items() if v
        ]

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

        try:
            self.mouth_detector.close()
        except Exception:
            print("[MONITOR] Cleanup step failed: "
                  "mouth_detector.close")

        if self.object_detector is not None:
            try:
                self.object_detector.close()
            except Exception:
                print("[MONITOR] Cleanup step failed: "
                      "object_detector.close")
