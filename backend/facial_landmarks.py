"""Live facial landmarks demo. Run deliberately; importing does nothing.

    python facial_landmarks.py

This file is not a test.
"""


import cv2
import mediapipe as mp


def main():
    # Initialize MediaPipe Face Mesh
    mp_face_mesh = mp.solutions.face_mesh
    mp_drawing = mp.solutions.drawing_utils
    mp_drawing_styles = mp.solutions.drawing_styles

    camera = cv2.VideoCapture(0)

    if not camera.isOpened():
        print("Cannot access webcam.")
        return

    print("Facial landmark detection started. Press Q to quit.")

    with mp_face_mesh.FaceMesh(
        max_num_faces=2,
        refine_landmarks=True,
        min_detection_confidence=0.6,
        min_tracking_confidence=0.6
    ) as face_mesh:

        while True:
            success, frame = camera.read()

            if not success:
                print("Cannot read camera frame.")
                break

            # Convert frame to RGB
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

            # Process facial landmarks
            results = face_mesh.process(rgb_frame)

            if results.multi_face_landmarks:

                for face_landmarks in results.multi_face_landmarks:

                    # Draw facial landmarks
                    mp_drawing.draw_landmarks(
                        image=frame,
                        landmark_list=face_landmarks,
                        connections=mp_face_mesh.FACEMESH_TESSELATION,
                        landmark_drawing_spec=None,
                        connection_drawing_spec=mp_drawing_styles
                        .get_default_face_mesh_tesselation_style()
                    )

                    # Draw eye and lip contours
                    mp_drawing.draw_landmarks(
                        image=frame,
                        landmark_list=face_landmarks,
                        connections=mp_face_mesh.FACEMESH_CONTOURS,
                        landmark_drawing_spec=None,
                        connection_drawing_spec=mp_drawing_styles
                        .get_default_face_mesh_contours_style()
                    )

            cv2.imshow("AI Exam Proctoring - Facial Landmarks", frame)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    camera.release()
    cv2.destroyAllWindows()

    print("Facial landmark detection stopped.")


if __name__ == "__main__":
    main()
