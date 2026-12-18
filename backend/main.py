import sys
import time
import traceback

import cv2

from monitoring.monitoring_engine import MonitoringEngine


FONT = cv2.FONT_HERSHEY_SIMPLEX

WHITE = (255, 255, 255)
GRAY = (200, 200, 200)
GREEN = (0, 255, 0)
YELLOW = (0, 255, 255)
RED = (0, 0, 255)

# Errors from one frame that the loop can survive. These come from detectors
# and the event logger. Fatal errors, such as a failed camera open or a failed
# engine start, are raised before the loop and are not caught here.
RECOVERABLE_FRAME_ERRORS = (
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    OSError,
    RuntimeError,
    cv2.error
)

ERROR_REPEAT_SECONDS = 5.0

WINDOW_NAME = "KIT Exam"

# Camera recovery settings. Lower values make recovery faster but use more
# CPU; higher values tolerate longer camera stalls.
MAX_CONSECUTIVE_READ_FAILURES = 10
MAX_CAMERA_REOPEN_ATTEMPTS = 3
MAX_CAMERA_RECOVERY_ROUNDS = 3
READ_RETRY_DELAY_SECONDS = 0.1
RECOVERY_RETRY_DELAY_SECONDS = 0.5

EXIT_OK = 0
EXIT_CAMERA_FAILURE = 1


def _draw_line(frame, text, y, color, scale=0.6):
    cv2.putText(
        frame,
        text,
        (20, y),
        FONT,
        scale,
        color,
        2
    )


class FrameErrorReporter:
    """Show one short frame-error message and limit terminal repeats.

    The UI message contains only the exception class name. The full traceback
    goes to the terminal, for debugging.
    """

    def __init__(self, repeat_seconds=ERROR_REPEAT_SECONDS,
                 clock=time.monotonic):
        self.repeat_seconds = repeat_seconds
        self.clock = clock

        self.message = None
        self._signature = None
        self._last_report = None
        self._suppressed = 0

    @staticmethod
    def _short_message(error):
        return (
            f"Frame skipped: {type(error).__name__}. "
            "Monitoring continues."
        )

    def report(self, error):
        """Show the error. Return True when the terminal was written."""
        signature = (type(error).__name__, str(error))
        now = self.clock()

        repeated = (
            signature == self._signature
            and self._last_report is not None
            and now - self._last_report < self.repeat_seconds
        )

        self.message = self._short_message(error)

        if repeated:
            self._suppressed += 1
            return False

        if self._suppressed:
            print(
                f"[MONITOR] {self._suppressed} repeated identical "
                "frame error(s) suppressed."
            )
            self._suppressed = 0

        self._signature = signature
        self._last_report = now

        print("[MONITOR] Frame processing failed. Monitoring continues.")
        traceback.print_exception(
            type(error),
            error,
            error.__traceback__
        )

        return True

    def clear_display(self):
        """Remove the error from the UI after a good frame."""
        self.message = None


def _calibration_lines(calibration):
    """Return (text, color, scale) lines that describe calibration."""
    if calibration["calibrated"]:
        return [("CALIBRATED", GREEN, 0.8)]

    return [
        ("CALIBRATING", YELLOW, 0.8),
        (
            f"Calibration samples: "
            f"{calibration['samples']}/{calibration['required']}",
            YELLOW,
            0.6
        ),
        (
            f"Remaining samples: {calibration['remaining']}",
            YELLOW,
            0.6
        ),
        (
            "Hold a neutral, comfortable head position.",
            WHITE,
            0.6
        )
    ]


def _pose_lines(pose, calibrated):
    """Return relative head angles, but only when they are valid."""
    if not calibrated or pose is None:
        return [("Relative angles: waiting for calibration.", GRAY, 0.55)]

    relative_pitch = pose.get("relative_pitch")
    relative_yaw = pose.get("relative_yaw")
    relative_roll = pose.get("relative_roll")

    if None in (relative_pitch, relative_yaw, relative_roll):
        return [("Relative angles: waiting for calibration.", GRAY, 0.55)]

    return [
        (
            f"Relative pitch: {relative_pitch:+.1f}  "
            f"yaw: {relative_yaw:+.1f}  "
            f"roll: {relative_roll:+.1f}",
            WHITE,
            0.55
        )
    ]


# Lines for events actually written to the CSV this frame.
# Observations below are current signals only; they do not claim
# a record exists until the engine reports a successful write.
_RECORDED_EVENT_LINES = {
    "NO_FACE_DETECTED": "Recorded this frame: no-face event.",
    "MULTIPLE_FACES": "Recorded this frame: multiple-faces event.",
    "HEAD_ORIENTATION_CHANGE": (
        "Recorded this frame: head-orientation event."
    ),
    "EYE_MOVEMENT": "Recorded this frame: eye-movement event.",
    "MOUTH_MOVEMENT": "Recorded this frame: mouth-movement event.",
}


def _event_lines(observations, engine):
    """Return observation messages. These are not cheating judgments."""
    face_count = observations["face_count"]
    pose = observations["head_pose"]

    events = []

    if face_count is None:
        # Unknown face count. Detection failed for this frame, so
        # show no face-count or head observation for it.
        return events

    if face_count == 0:
        events.append("Observed: no face in frame.")
    elif face_count > 1:
        events.append("Observed: more than one face in frame.")
    elif engine.is_calibrated and pose is not None:
        relative_yaw = pose.get("relative_yaw")

        if (
            relative_yaw is not None
            and abs(relative_yaw) > engine.head_movement_threshold
        ):
            events.append(
                "Observed: head turned beyond set range."
            )

    gaze = observations.get("gaze")

    if isinstance(gaze, dict):
        average = gaze.get("average")
        if isinstance(average, dict):
            horizontal = average.get("horizontal")
            if (
                isinstance(horizontal, (int, float))
                and not isinstance(horizontal, bool)
                and abs(horizontal - 0.5)
                > engine.gaze_deviation_threshold
                            ):
                    events.append(
                        "Observed: gaze away from screen center."
                    )

    mouth = observations.get("mouth")

    if isinstance(mouth, dict):
        openness = mouth.get("openness")
        threshold = getattr(
            engine, "mouth_openness_threshold", 0.5)
        if (
            isinstance(openness, (int, float))
            and not isinstance(openness, bool)
            and openness > threshold
        ):
            events.append(
                "Observed: mouth open beyond set range."
            )

    return events


def _run_cleanup_step(name, action):
    """Run one cleanup step. A failure must not block later steps."""
    try:
        action()
    except Exception:
        print(f"[MONITOR] Cleanup step failed: {name}")
        traceback.print_exc()


def _release_camera(camera):
    """Release one capture. Safe to call when it is missing or closed."""
    if camera is not None:
        _run_cleanup_step("camera.release", camera.release)


def _open_camera():
    """Open the camera once and confirm it works.

    A capture that does not open is released at once, so it cannot leak.
    Errors from the capture constructor are fatal and not caught here.
    """
    camera = cv2.VideoCapture(0)

    if camera.isOpened():
        return camera

    _release_camera(camera)
    return None


def _recover_camera(camera, round_number):
    """Release the old capture and try to open a replacement.

    Return the new capture, or None when every attempt fails. The old
    capture is released once, before the first open attempt.
    """
    _release_camera(camera)

    for attempt in range(1, MAX_CAMERA_REOPEN_ATTEMPTS + 1):
        print(
            f"[MONITOR] Reopening webcam: recovery round "
            f"{round_number}/{MAX_CAMERA_RECOVERY_ROUNDS}, "
            f"attempt {attempt}/{MAX_CAMERA_REOPEN_ATTEMPTS}."
        )

        replacement = _open_camera()

        if replacement is not None:
            return replacement

        time.sleep(RECOVERY_RETRY_DELAY_SECONDS)

    return None


def _show_camera_status(frame, message, color=YELLOW):
    """Draw a camera status line on the last frame.

    Return True when the user pressed q.
    """
    if frame is None:
        return False

    display = frame.copy()
    _draw_line(display, message, 35, color, 0.6)
    cv2.imshow(WINDOW_NAME, display)

    return (cv2.waitKey(1) & 0xFF) == ord("q")


def _frame_lines(observations, engine, reporter):
    """Build the overlay lines for this frame."""
    lines = []

    if observations is None:
        lines.append(
            ("Frame skipped. Monitoring continues.", GRAY, 0.6)
        )
    else:
        face_count = observations["face_count"]

        if face_count is None:
            # Unknown is not zero faces. Say detection is unavailable.
            lines.append(("Face detection: unavailable", WHITE, 0.6))
        else:
            lines.append((f"Faces: {face_count}", WHITE, 0.6))

        calibration = observations["calibration"]
        pose = observations["head_pose"]

        lines += _calibration_lines(calibration)
        lines += _pose_lines(pose, calibration["calibrated"])

        for event in _event_lines(observations, engine):
            lines.append((event, RED, 0.55))

        # Recorded lines come only from successful writes this
        # frame. Legacy observations without the key mean none.
        for event_type in observations.get("recorded_events") or []:
            text = _RECORDED_EVENT_LINES.get(event_type)
            if text is not None:
                lines.append((text, GREEN, 0.55))

    if reporter.message is not None:
        lines.append((reporter.message, YELLOW, 0.55))

    return lines


def main():
    """Run monitoring. Return 0 for a normal exit, 1 if the webcam fails."""
    camera = None
    engine = None
    reporter = FrameErrorReporter()

    try:
        camera = _open_camera()

        if camera is None:
            # Fatal setup error: do not enter the loop without a camera.
            print(
                "[MONITOR] Webcam cannot be opened. "
                "Monitoring stopped. It is not running."
            )
            return EXIT_CAMERA_FAILURE

        engine = MonitoringEngine()

        consecutive_failures = 0
        recovery_rounds = 0
        last_frame = None

        while True:
            success, frame = camera.read()

            frame_is_valid = (
                success
                and frame is not None
                and getattr(frame, "size", 1) != 0
            )

            if not frame_is_valid:
                consecutive_failures += 1

                if consecutive_failures < MAX_CONSECUTIVE_READ_FAILURES:
                    # One failed read can be temporary. Wait and try again.
                    if consecutive_failures == 1:
                        print(
                            "[MONITOR] Webcam read failed. Retrying."
                        )

                    if _show_camera_status(
                        last_frame,
                        "Webcam signal lost. Retrying..."
                    ):
                        break

                    time.sleep(READ_RETRY_DELAY_SECONDS)
                    continue

                recovery_rounds += 1

                if recovery_rounds > MAX_CAMERA_RECOVERY_ROUNDS:
                    print(
                        "[MONITOR] Webcam recovery limit reached. "
                        "Monitoring stopped. It is not running."
                    )
                    _show_camera_status(
                        last_frame,
                        "Webcam unavailable. Monitoring stopped.",
                        RED
                    )
                    return EXIT_CAMERA_FAILURE

                print(
                    f"[MONITOR] Webcam read failed "
                    f"{consecutive_failures} times in a row. "
                    "Trying to reopen the webcam. "
                    "Monitoring is paused until a frame arrives."
                )
                _show_camera_status(
                    last_frame,
                    "Webcam signal lost. Reconnecting..."
                )

                # The old capture is released inside _recover_camera.
                # The engine and logger are kept as they are.
                camera = _recover_camera(camera, recovery_rounds)

                if camera is None:
                    print(
                        "[MONITOR] Webcam cannot be reopened. "
                        "Monitoring stopped. It is not running."
                    )
                    _show_camera_status(
                        last_frame,
                        "Webcam unavailable. Monitoring stopped.",
                        RED
                    )
                    return EXIT_CAMERA_FAILURE

                consecutive_failures = 0
                continue

            # A good frame clears the failure count.
            consecutive_failures = 0

            frame = cv2.flip(frame, 1)
            last_frame = frame

            observations = None

            try:
                observations = engine.process_frame(frame)
            except RECOVERABLE_FRAME_ERRORS as error:
                # A detector or logger fault skips this frame only.
                reporter.report(error)
            else:
                reporter.clear_display()

            lines = _frame_lines(observations, engine, reporter)

            y = 35

            for text, color, scale in lines:
                _draw_line(frame, text, y, color, scale)
                y += 35

            cv2.imshow(WINDOW_NAME, frame)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

        return EXIT_OK

    finally:
        if engine is not None:
            _run_cleanup_step("engine.close", engine.close)

        _release_camera(camera)
        _run_cleanup_step(
            "cv2.destroyAllWindows", cv2.destroyAllWindows
        )


if __name__ == "__main__":
    sys.exit(main())
