"""Live head pose detector demo. Run deliberately; importing does nothing.

    python head_pose_detector_demo.py

Opens the webcam and shows raw pitch, yaw, and roll. This is not a test.
"""

import cv2

from monitoring.head_pose_detector import HeadPoseDetector


def main():
    camera = cv2.VideoCapture(0)
    detector = HeadPoseDetector()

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

            pose = detector.estimate(frame)

            if pose is not None:
                text = (
                    f"Pitch: {pose['pitch']:.1f} "
                    f"Yaw: {pose['yaw']:.1f} "
                    f"Roll: {pose['roll']:.1f}"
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
                    "No face detected",
                    (20, 35),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    (0, 0, 255),
                    2
                )

            cv2.imshow("Head Pose Module Test", frame)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    finally:
        camera.release()
        detector.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
