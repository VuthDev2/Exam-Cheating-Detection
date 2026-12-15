"""Live event logger demo. Run deliberately; importing does nothing.

    python event_logger_demo.py

Writes three sample rows to the default CSV file. This file is not
a test. The camera-free checks live in ``tests/test_event_logger.py``.
"""

from monitoring.event_logger import EventLogger


def main():
    logger = EventLogger()

    logger.log_event(
        event_type="FACE_NOT_DETECTED",
        description="No face detected in the camera frame.",
        face_count=0
    )

    logger.log_event(
        event_type="MULTIPLE_FACES",
        description="More than one face detected.",
        confidence=0.95,
        face_count=2
    )

    logger.log_event(
        event_type="HEAD_MOVEMENT",
        description="Head orientation changed significantly.",
        face_count=1
    )

    print("\nEvent logging demo completed.")


if __name__ == "__main__":
    main()
