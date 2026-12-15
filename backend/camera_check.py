"""Live camera check demo. Run deliberately; importing does nothing.

    python camera_check.py

This file is not a test.
"""

import cv2


def main():
    camera = cv2.VideoCapture(0)

    if not camera.isOpened():
        print("Camera could not be opened.")
    else:
        print("Camera connected successfully!")

        while True:
            success, frame = camera.read()

            if not success:
                print("Could not read camera frame.")
                break

            cv2.imshow("Camera Test", frame)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    camera.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
