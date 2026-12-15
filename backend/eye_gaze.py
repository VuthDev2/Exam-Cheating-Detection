"""Live eye gaze demo. Run deliberately; importing does nothing.

    python eye_gaze.py

This file is not a test.
"""


import cv2
import mediapipe as mp
import numpy as np


# Initialize MediaPipe Face Mesh
mp_face_mesh = mp.solutions.face_mesh


def calculate_eye_position(landmarks, width, height, eye_points, iris_index):
    """
    Calculate iris position relative to eye boundaries.
    Returns normalized horizontal and vertical positions.
    """

    # Get eye corner coordinates
    corner_a = landmarks[eye_points[0]]
    corner_b = landmarks[eye_points[1]]

    x1 = corner_a.x * width
    x2 = corner_b.x * width

    eye_left = min(x1, x2)
    eye_right = max(x1, x2)

    # Get upper and lower eyelid coordinates
    upper = landmarks[eye_points[2]]
    lower = landmarks[eye_points[3]]

    upper_y = upper.y * height
    lower_y = lower.y * height

    # Get iris center
    iris = landmarks[iris_index]

    iris_x = iris.x * width
    iris_y = iris.y * height

    # Calculate normalized position
    eye_width = eye_right - eye_left
    eye_height = lower_y - upper_y

    if eye_width < 1 or eye_height < 1:
        return None

    horizontal = (iris_x - eye_left) / eye_width
    vertical = (iris_y - upper_y) / eye_height

    return horizontal, vertical, int(iris_x), int(iris_y)


def main():
    camera = cv2.VideoCapture(0)

    if not camera.isOpened():
        camera.release()
        raise RuntimeError("Cannot access webcam.")

    print("Eye gaze estimation started.")
    print("Press Q to quit.")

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

                # Convert BGR to RGB
                rgb_frame = cv2.cvtColor(
                    frame,
                    cv2.COLOR_BGR2RGB
                )

                results = face_mesh.process(rgb_frame)

                if results.multi_face_landmarks:

                    face = results.multi_face_landmarks[0]

                    # Eye boundary indexes:
                    # corner 1, corner 2, upper eyelid, lower eyelid

                    # Eye on the left side of the image
                    eye_a_points = (33, 133, 159, 145)

                    # Eye on the right side of the image
                    eye_b_points = (362, 263, 386, 374)

                    # Refined iris center indexes
                    iris_a_index = 468
                    iris_b_index = 473

                    eye_a = calculate_eye_position(
                        face.landmark,
                        width,
                        height,
                        eye_a_points,
                        iris_a_index
                    )

                    eye_b = calculate_eye_position(
                        face.landmark,
                        width,
                        height,
                        eye_b_points,
                        iris_b_index
                    )

                    if eye_a is not None and eye_b is not None:

                        # Display iris positions
                        for eye, label, color in [
                            (eye_a, "Eye A", (0, 255, 0)),
                            (eye_b, "Eye B", (255, 0, 0))
                        ]:

                            horizontal, vertical, x, y = eye

                            cv2.circle(
                                frame,
                                (x, y),
                                4,
                                color,
                                -1
                            )

                            cv2.putText(
                                frame,
                                f"{label}: H={horizontal:.2f} V={vertical:.2f}",
                                (20, 40 if label == "Eye A" else 75),
                                cv2.FONT_HERSHEY_SIMPLEX,
                                0.65,
                                color,
                                2
                            )

                else:
                    cv2.putText(
                        frame,
                        "No face detected",
                        (20, 40),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.7,
                        (0, 0, 255),
                        2
                    )

                cv2.imshow(
                    "AI Exam Proctoring - Eye Gaze Estimation",
                    frame
                )

                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

    finally:
        camera.release()
        cv2.destroyAllWindows()

    print("Eye gaze estimation stopped.")


if __name__ == "__main__":
    main()
