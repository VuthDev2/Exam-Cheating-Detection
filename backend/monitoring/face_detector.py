
import threading

import cv2
import mediapipe as mp


class FaceDetector:
    def __init__(self, min_detection_confidence=0.6):
        self.mp_face_detection = mp.solutions.face_detection

        self.detector = self.mp_face_detection.FaceDetection(
            model_selection=0,
            min_detection_confidence=min_detection_confidence
        )

    def detect(self, frame):
        if frame is None:
            raise ValueError("Input frame cannot be None.")

        height, width = frame.shape[:2]

        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        rgb_frame.flags.writeable = False

        results = self.detector.process(rgb_frame)

        faces = []

        if results.detections:
            for detection in results.detections:
                bbox = detection.location_data.relative_bounding_box

                x1 = max(0, int(bbox.xmin * width))
                y1 = max(0, int(bbox.ymin * height))
                x2 = min(width, int((bbox.xmin + bbox.width) * width))
                y2 = min(height, int((bbox.ymin + bbox.height) * height))

                faces.append({
                    "bbox": (x1, y1, x2, y2),
                    "confidence": float(detection.score[0])
                })

        return faces

    def close(self):
        self.detector.close()


class SharedFaceDetector:
    """Thread-safe proxy to a single shared FaceDetector instance."""

    def __init__(self, detector: FaceDetector):
        self._inner = detector
        self._lock = threading.Lock()
        self._closed = False

    def detect(self, frame):
        with self._lock:
            return self._inner.detect(frame)

    def close(self):
        return None


_shared_face_lock = threading.Lock()
_shared_face_detector: SharedFaceDetector | None = None


def get_shared_face_detector() -> SharedFaceDetector:
    """Return the process-wide shared FaceDetector proxy."""
    global _shared_face_detector
    with _shared_face_lock:
        if _shared_face_detector is None or _shared_face_detector._closed:
            _shared_face_detector = SharedFaceDetector(FaceDetector())
        return _shared_face_detector


def shutdown_shared_face_detector() -> None:
    """Close the process-wide shared FaceDetector on app shutdown."""
    global _shared_face_detector
    with _shared_face_lock:
        proxy = _shared_face_detector
        _shared_face_detector = None
    if proxy is not None:
        proxy._closed = True
        proxy._inner.close()
