"""Live head pose demo. Run deliberately; importing does nothing.

    python head_pose.py

This file is not a test.
"""


import cv2
import mediapipe as mp
import numpy as np

# Initialize MediaPipe
mp_face_mesh = mp.solutions.face_mesh


# Initialize MediaPipe
mp_face_mesh = mp.solutions.face_mesh


# 3D reference facial points
model_points = np.array([
    (0.0, 0.0, 0.0),
    (0.0, -330.0, -65.0),
    (-225.0, 170.0, -135.0),
    (225.0, 170.0, -135.0),
    (-150.0, -150.0, -125.0),
    (150.0, -150.0, -125.0)
], dtype=np.float64)

# MediaPipe landmark indexes
landmark_ids = [1, 152, 33, 263, 61, 291]

# Calibration settings
baseline = None
calibration_values = []
CALIBRATION_FRAMES = 30


def normalize_angle(angle):
    """Keep angle differences between -180 and 180 degrees."""
    return (angle + 180) % 360 - 180


def main():
    camera = cv2.VideoCapture(0)

    if not camera.isOpened():
        camera.release()
        raise RuntimeError("Cannot access webcam.")

    baseline = None
    calibration_values = []

    print("Starting head pose estimation...")
    print("Keep your head in a comfortable forward-facing position.")

    try:
        with mp_face_mesh.FaceMesh(
            max_num_faces=1,
            refine_landmarks=True,
            min_detection_confidence=0.6,
            min_tracking_confidence=0.6
        ) as face_mesh:

            while True:
                success, frame = camera.read()

                if not success:
                    print("Cannot read webcam frame.")
                    break

                height, width, _ = frame.shape

                # Convert image to RGB
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

                results = face_mesh.process(rgb)

                status = "No face detected"

                if results.multi_face_landmarks:

                    face = results.multi_face_landmarks[0]

                    # Extract facial reference points
                    image_points = []

                    for idx in landmark_ids:
                        landmark = face.landmark[idx]

                        x = landmark.x * width
                        y = landmark.y * height

                        image_points.append((x, y))

                    image_points = np.array(
                        image_points,
                        dtype=np.float64
                    )

                    # Camera parameters
                    focal_length = width
                    center = (width / 2, height / 2)

                    camera_matrix = np.array([
                        [focal_length, 0, center[0]],
                        [0, focal_length, center[1]],
                        [0, 0, 1]
                    ], dtype=np.float64)

                    distortion = np.zeros((4, 1))

                    # Estimate head orientation
                    success, rotation_vector, translation_vector = (
                        cv2.solvePnP(
                            model_points,
                            image_points,
                            camera_matrix,
                            distortion,
                            flags=cv2.SOLVEPNP_ITERATIVE
                        )
                    )

                    if success:

                        rotation_matrix, _ = cv2.Rodrigues(
                            rotation_vector
                        )

                        projection = np.hstack(
                            (rotation_matrix, translation_vector)
                        )

                        _, _, _, _, _, _, angles = (
                            cv2.decomposeProjectionMatrix(projection)
                        )

                        raw_angles = angles.flatten()

                        # Collect neutral-position calibration frames
                        if baseline is None:

                            calibration_values.append(raw_angles)

                            progress = len(calibration_values)

                            status = (
                                f"Calibrating: {progress}/"
                                f"{CALIBRATION_FRAMES}"
                            )

                            if progress >= CALIBRATION_FRAMES:

                                baseline = np.mean(
                                    np.array(calibration_values),
                                    axis=0
                                )

                                print("Neutral position calibrated!")

                        else:

                            # Calculate relative angles
                            pitch, yaw, roll = [
                                normalize_angle(current - reference)
                                for current, reference in zip(
                                    raw_angles,
                                    baseline
                                )
                            ]

                            status = "Tracking head orientation"

                            # Display measurements
                            cv2.putText(
                                frame,
                                f"Pitch: {pitch:.1f} deg",
                                (20, 40),
                                cv2.FONT_HERSHEY_SIMPLEX,
                                0.7,
                                (0, 255, 0),
                                2
                            )

                            cv2.putText(
                                frame,
                                f"Yaw: {yaw:.1f} deg",
                                (20, 70),
                                cv2.FONT_HERSHEY_SIMPLEX,
                                0.7,
                                (0, 255, 0),
                                2
                            )

                            cv2.putText(
                                frame,
                                f"Roll: {roll:.1f} deg",
                                (20, 100),
                                cv2.FONT_HERSHEY_SIMPLEX,
                                0.7,
                                (0, 255, 0),
                                2
                            )

                # Display system status
                cv2.putText(
                    frame,
                    status,
                    (20, height - 25),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.65,
                    (0, 255, 255),
                    2
                )

                cv2.imshow(
                    "AI Exam Proctoring - Head Pose",
                    frame
                )

                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

    finally:
        camera.release()
        cv2.destroyAllWindows()

    print("Head pose estimation stopped.")


if __name__ == "__main__":
    main()
