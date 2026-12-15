"""Live head pose calibration demo. importing does nothing.

    python head_pose_calibration_demo.py

Opens the webcam, collects 30 samples, then shows relative angles.
This file is not a test.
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

    calibration_count = 30
    completed = False

    try:

        while True:

            success, frame = camera.read()

            if not success:
                break

            frame = cv2.flip(frame, 1)

            pose = detector.estimate(frame)

            if pose is not None and not completed:

                detector.add_calibration_sample(pose)

                progress = len(detector.calibration_samples)

                cv2.putText(
                    frame,
                    f"Calibrating: {progress}/{calibration_count}",
                    (20, 35),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.8,
                    (0, 255, 255),
                    2
                )

                if progress >= calibration_count:

                    baseline = detector.finish_calibration()

                    completed = True

                    print("\nCalibration completed!")
                    print("Baseline:", baseline)

            elif pose is not None and completed:

                text = (
                    f"Pitch: {pose['relative_pitch']:.1f} "
                    f"Yaw: {pose['relative_yaw']:.1f} "
                    f"Roll: {pose['relative_roll']:.1f}"
                )

                cv2.putText(
                    frame,
                    "CALIBRATED",
                    (20, 35),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    (0, 255, 0),
                    2
                )

                cv2.putText(
                    frame,
                    text,
                    (20, 75),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (255, 255, 255),
                    2
                )

            else:

                cv2.putText(
                    frame,
                    "Face not detected",
                    (20, 35),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    (0, 0, 255),
                    2
                )

            cv2.imshow("Head Pose Calibration", frame)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    finally:

        camera.release()
        detector.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
