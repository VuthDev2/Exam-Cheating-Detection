"""Live face detector demo. Run deliberately; importing does nothing.

    python face_detector_demo.py

Opens the webcam and shows face boxes. This file is not a test.
"""

import cv2

from monitoring.face_detector import FaceDetector


def main():
    camera = cv2.VideoCapture(0)
    detector = FaceDetector()

    if not camera.isOpened():
        camera.release()
        detector.close()
        raise RuntimeError("Cannot access webcam.")

    try:
        while True:
            success, frame = camera.read()

            if not success:
                print("Failed to read webcam frame.")
                break

            frame = cv2.flip(frame, 1)

            faces = detector.detect(frame)

            for face in faces:
                x1, y1, x2, y2 = face["bbox"]
                confidence = face["confidence"]

                cv2.rectangle(
                    frame,
                    (x1, y1, x2, y2),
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

            cv2.putText(
                frame,
                f"Faces detected: {len(faces)}",
                (20, 35),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (255, 255, 255),
                2
            )

            cv2.imshow("Face Detector Module Test", frame)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    finally:
        camera.release()
        detector.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
