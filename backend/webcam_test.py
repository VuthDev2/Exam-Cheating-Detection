"""Live webcam face detection demo. Run deliberately; importing does nothing.

    python webcam_test.py

This file is not a test.
"""


import cv2
import mediapipe as mp


def main():
    # Initialize MediaPipe Face Detection
    mp_face_detection = mp.solutions.face_detection

    # Open the default webcam
    camera = cv2.VideoCapture(0)

    if not camera.isOpened():
        print("Error: Could not access the webcam.")
        return

    print("Webcam started. Press Q to quit.")

    with mp_face_detection.FaceDetection(
        model_selection=0,
        min_detection_confidence=0.6
    ) as face_detection:

        while True:
            success, frame = camera.read()

            if not success:
                print("Error: Could not read camera frame.")
                break

            # Convert BGR to RGB
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

            # Detect faces
            results = face_detection.process(rgb_frame)

            face_count = 0

            if results.detections:
                face_count = len(results.detections)

                height, width, _ = frame.shape

                for detection in results.detections:
                    bbox = detection.location_data.relative_bounding_box

                    x1 = max(0, int(bbox.xmin * width))
                    y1 = max(0, int(bbox.ymin * height))
                    x2 = min(width, int((bbox.xmin + bbox.width) * width))
                    y2 = min(height, int((bbox.ymin + bbox.height) * height))

                    confidence = detection.score[0]

                    # Draw face bounding box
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

            # Display monitoring information
            status = f"Faces detected: {face_count}"

            cv2.putText(
                frame,
                status,
                (20, 35),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (255, 255, 255),
                2
            )

            cv2.imshow("AI Exam Proctoring - Face Detection", frame)

            # Press Q to quit
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    camera.release()
    cv2.destroyAllWindows()

    print("Webcam stopped.")


if __name__ == "__main__":
    main()
