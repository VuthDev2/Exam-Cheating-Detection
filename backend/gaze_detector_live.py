"""Live gaze detector demo. Run deliberately; importing does nothing.

    python gaze_detector_live.py

Opens the webcam, shows the average gaze values, and quits on "q".
This file is not a test and must not be collected by test discovery.
"""

import cv2

from monitoring.gaze_detector import GazeDetector


def main():
    camera = cv2.VideoCapture(0)
    detector = GazeDetector()

    if not camera.isOpened():
        camera.release()
        detector.close()
        raise RuntimeError("Cannot access webcam.")

    try:
        while True:
            success, frame = camera.read()

            if not success:
                break

            frame = cv2.flip(frame, 1)

            gaze = detector.estimate(frame)

            if gaze is not None:
                horizontal = gaze["average"]["horizontal"]
                vertical = gaze["average"]["vertical"]

                text = (
                    f"Horizontal: {horizontal:.2f} "
                    f"Vertical: {vertical:.2f}"
                )

                cv2.putText(
                    frame,
                    text,
                    (20, 35),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (0, 255, 0),
                    2
                )
            else:
                cv2.putText(
                    frame,
                    "Gaze unavailable",
                    (20, 35),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    (0, 0, 255),
                    2
                )

            cv2.imshow("Gaze Detector Test", frame)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    finally:
        camera.release()
        detector.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
