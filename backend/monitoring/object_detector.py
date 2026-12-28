"""Prohibited object detection using MediaPipe's ObjectDetector.

The detector uses the EfficientDet-Lite0 model that ships with the
project (``backend/models/efficientdet_lite0.tflite``). If the model
file or the MediaPipe Tasks API is not available, the detector stays
disabled and returns an empty list. It never raises on missing model
files, so the rest of the monitoring engine keeps running.
"""

import os
import threading
from pathlib import Path

import numpy as np

DEFAULT_MODEL_PATH = (
    Path(__file__).resolve().parent.parent
    / "models"
    / "efficientdet_lite0.tflite"
)

# COCO labels that are not allowed during an exam.
PROHIBITED_LABELS = frozenset(
    {
        "cell phone",
        "book",
        "remote",
        "scissors",
        "knife",
        "handbag",
        "backpack",
        "teddy bear",
    }
)


class ObjectDetector:
    """Detect objects in a BGR OpenCV frame."""

    def __init__(
        self,
        model_path=None,
        min_confidence=0.4,
        prohibited_labels=None,
        max_results=5,
    ):
        if isinstance(min_confidence, bool) or not isinstance(
            min_confidence, (int, float)
        ):
            raise ValueError("min_confidence must be a number")
        if not 0.0 <= float(min_confidence) <= 1.0:
            raise ValueError("min_confidence must be between 0 and 1")

        self.min_confidence = float(min_confidence)
        self.prohibited_labels = frozenset(
            prohibited_labels
            if prohibited_labels is not None
            else PROHIBITED_LABELS
        )
        self._detector = None
        self._mp = None
        self._closed = False

        resolved = model_path
        if resolved is None:
            resolved = os.environ.get("OBJECT_DETECTION_MODEL_PATH")
        if resolved is None:
            resolved = DEFAULT_MODEL_PATH
        resolved = Path(resolved)
        if not resolved.is_file():
            print(
                "[MONITOR] Object detection disabled: model file not found "
                f"at {resolved}"
            )
            return

        try:
            import mediapipe as mp
            from mediapipe.tasks.python import BaseOptions, vision

            options = vision.ObjectDetectorOptions(
                base_options=BaseOptions(
                    model_asset_path=str(resolved)
                ),
                score_threshold=self.min_confidence,
                max_results=max_results,
                running_mode=vision.RunningMode.IMAGE,
            )
            self._detector = vision.ObjectDetector.create_from_options(
                options
            )
            self._mp = mp
        except Exception as error:
            print(
                "[MONITOR] Object detection disabled: could not load "
                f"model ({type(error).__name__}: {error})"
            )
            self._detector = None
            self._mp = None

    @property
    def enabled(self):
        return self._detector is not None

    def detect(self, frame):
        """Return detections as dicts with label, confidence, bbox.

        ``bbox`` is a pixel rectangle [x1, y1, x2, y2]. Every
        detection has a ``prohibited`` flag. An empty list means no
        object was found (or the detector is disabled).
        """
        if self._detector is None:
            return []
        if frame is None:
            raise ValueError("frame is required")
        rgb = np.ascontiguousarray(frame[:, :, ::-1])
        image = self._mp.Image(
            image_format=self._mp.ImageFormat.SRGB, data=rgb
        )
        result = self._detector.detect(image)
        height, width = frame.shape[:2]
        detections = []
        for detection in result.detections or []:
            categories = detection.categories or []
            if not categories:
                continue
            category = categories[0]
            label = str(category.category_name or "").strip().lower()
            score = float(category.score or 0.0)
            box = detection.bounding_box
            x1 = max(0, min(width, int(box.origin_x)))
            y1 = max(0, min(height, int(box.origin_y)))
            x2 = max(x1, min(width, int(box.origin_x + box.width)))
            y2 = max(y1, min(height, int(box.origin_y + box.height)))
            detections.append(
                {
                    "label": label,
                    "confidence": round(score, 4),
                    "bbox": [x1, y1, x2, y2],
                    "prohibited": label in self.prohibited_labels,
                }
            )
        return detections

    def close(self):
        if self._closed:
            return
        self._closed = True
        detector = self._detector
        self._detector = None
        if detector is not None:
            try:
                detector.close()
            except Exception:
                pass


class SharedObjectDetector:
    """Thread-safe proxy to a single shared ObjectDetector instance.

    Sharing the underlying TFLite/MediaPipe model across monitoring
    sessions avoids loading ``efficientdet_lite0.tflite`` per student.
    ``close()`` is intentionally a no-op so ending one session does not
    tear down the shared model for other active sessions.
    """

    def __init__(self, detector: ObjectDetector):
        self._inner = detector
        self._lock = threading.Lock()

    @property
    def enabled(self):
        return self._inner.enabled

    @property
    def min_confidence(self):
        return self._inner.min_confidence

    @property
    def prohibited_labels(self):
        return self._inner.prohibited_labels

    def detect(self, frame):
        with self._lock:
            return self._inner.detect(frame)

    def close(self):
        # Lifecycle is managed at application shutdown via
        # shutdown_shared_object_detector().
        return None


_shared_detector_lock = threading.Lock()
_shared_detector: SharedObjectDetector | None = None


def get_shared_object_detector() -> SharedObjectDetector:
    """Return the process-wide shared ObjectDetector proxy."""
    global _shared_detector
    with _shared_detector_lock:
        if _shared_detector is None or (
            _shared_detector._inner._closed
        ):
            _shared_detector = SharedObjectDetector(ObjectDetector())
        return _shared_detector


def shutdown_shared_object_detector() -> None:
    """Close the process-wide shared ObjectDetector on app shutdown."""
    global _shared_detector
    with _shared_detector_lock:
        proxy = _shared_detector
        _shared_detector = None
    if proxy is not None:
        proxy._inner.close()
