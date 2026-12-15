"""Live multiple face detection demo. Run deliberately; importing does nothing.

    python multiple_face_detection.py

The CSV file is created only when this demo runs, not on import.
This file is not a test.
"""


import cv2
import mediapipe as mp
import csv
from pathlib import Path
from datetime import datetime


# Initialize MediaPipe Face Detection
mp_face_detection = mp.solutions.face_detection

# Event log file path. The file itself is created inside main().
LOG_FILE = Path("monitoring_events.csv")


def log_event(event_type, face_count):
    """Save an event only when its state changes."""

    timestamp = datetime.now().isoformat(
        timespec="seconds"
    )

    with open(LOG_FILE, "a", newline="") as file:
        writer = csv.writer(file)
        writer.writerow([
            timestamp,
            event_type,
            face_count
        ])

    print(f"[{timestamp}] {event_type}: {face_count} face(s)")


def main():
    if not LOG_FILE.exists():
        with open(LOG_FILE, "w", newline="") as file:
            writer = csv.writer(file)
            writer.writerow([
                "timestamp",
                "event_type",
                "face_count"
            ])

    camera = cv2.VideoCapture(0)

    if not camera.isOpened():
        camera.release()
        raise RuntimeError("Cannot access webcam.")

    previous_event = None

    print("Multiple face detection started.")
    print("Press Q to quit.")

    try:
        with mp_face_detection.FaceDetection(
            model_selection=0,
            min_detection_confidence=0.6
        ) as face_detection:

            while True:
                success, frame = camera.read()

                if not success:
                    print("Cannot read webcam frame.")
                    break

                # Mirror webcam image
                frame = cv2.flip(frame, 1)

                height, width, _ = frame.shape

                # Convert BGR to RGB
                rgb_frame = cv2.cvtColor(
                    frame,
                    cv2.COLOR_BGR2RGB
                )

                results = face_detection.process(rgb_frame)

                face_count = 0

                if results.detections:
                    face_count = len(results.detections)

                    for detection in results.detections:

                        bbox = detection.location_data.relative_bounding_box

                        x1 = max(0, int(bbox.xmin * width))
                        y1 = max(0, int(bbox.ymin * height))
                        x2 = min(
                            width,
                            int((bbox.xmin + bbox.width) * width)
                        )
                        y2 = min(
                            height,
                            int((bbox.ymin + bbox.height) * height)
                        )

                        confidence = detection.score[0]

                        cv2.rectangle(
                            frame,
                            (x1, y1),
                            (x2, y2),
                            (0, 255, 0),
                            2
                        )

                        cv2.putText(
                            frame,
                            f"Face: {confidence:.2f}",
                            (x1, max(25, y1 - 10)),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            0.6,
                            (0, 255, 0),
                            2
                        )

                # Determine current observation
                if face_count == 0:
                    current_event = "NO_FACE"
                    status_color = (0, 0, 255)

                elif face_count == 1:
                    current_event = "SINGLE_FACE"
                    status_color = (0, 255, 0)

                else:
                    current_event = "MULTIPLE_FACES"
                    status_color = (0, 165, 255)

                # Log only when the event changes
                if current_event != previous_event:
                    log_event(current_event, face_count)
                    previous_event = current_event

                # Display monitoring status
                cv2.putText(
                    frame,
                    f"Faces detected: {face_count}",
                    (20, 35),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.8,
                    status_color,
                    2
                )

                cv2.putText(
                    frame,
                    f"Status: {current_event}",
                    (20, 70),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.65,
                    status_color,
                    2
                )

                cv2.imshow(
                    "AI Exam Proctoring - Multiple Face Detection",
                    frame
                )

                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

    finally:
        camera.release()
        cv2.destroyAllWindows()

    print("Monitoring stopped.")
    print(f"Event history saved to: {LOG_FILE.resolve()}")


if __name__ == "__main__":
    main()
