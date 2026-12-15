import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import MagicMock, patch

import numpy as np

import main as app


ERROR_MESSAGE = "Frame skipped: ValueError. Monitoring continues."
QUIT = ord("q")


def observations(face_count=1):
    return {
        "face_count": face_count,
        "head_pose": None,
        "gaze": None,
        "calibration": {
            "state": "CALIBRATED",
            "samples": 30,
            "required": 30,
            "remaining": 0,
            "calibrated": True
        }
    }


def image_frame():
    return np.zeros((64, 64, 3), dtype=np.uint8)


def good():
    return (True, image_frame())


def bad():
    return (False, None)


class FakeCamera:

    def __init__(self, reads=None, opened=True, release_error=None):
        self.read_items = list(reads or [])
        self.opened = opened
        self.release_error = release_error
        self.release_calls = 0
        self.read_calls = 0

    def isOpened(self):
        return self.opened

    def read(self):
        self.read_calls += 1

        if not self.read_items:
            return False, None

        item = self.read_items.pop(0)

        if isinstance(item, Exception):
            raise item

        return item

    def release(self):
        self.release_calls += 1

        if self.release_error is not None:
            raise self.release_error


class FakeEngine:

    def __init__(self, results):
        self.results = list(results)
        self.calls = 0
        self.close_calls = 0
        self.close_error = None
        self.is_calibrated = True
        self.head_movement_threshold = 25.0

    def process_frame(self, frame):
        self.calls += 1

        if not self.results:
            raise AssertionError("process_frame called more times than set")

        result = self.results.pop(0)

        if isinstance(result, Exception):
            raise result

        return result

    def close(self):
        self.close_calls += 1

        if self.close_error is not None:
            raise self.close_error


class MainLoopTestCase(unittest.TestCase):

    def run_main(self, cameras, results, wait_keys,
                 engine=None, engine_error=None, settings=None):
        engine = engine or FakeEngine(results)
        drawn = []
        destroy = MagicMock()
        camera_events = []
        monitor_started = MagicMock()

        if engine_error is not None:
            monitor_started.side_effect = engine_error
        else:
            monitor_started.return_value = engine

        def make_camera(*args):
            index = len(camera_events)
            released = [camera.release_calls for camera in cameras]
            camera_events.append((index, released))
            return cameras[min(index, len(cameras) - 1)]

        keys = list(wait_keys)

        def next_key(*args):
            return keys.pop(0) if keys else -1

        def record_text(text_frame, text, y, color, scale=0.6):
            drawn.append(text)

        patches = [
            patch.object(app.cv2, "VideoCapture", side_effect=make_camera),
            patch.object(app, "MonitoringEngine", monitor_started),
            patch.object(app.cv2, "imshow"),
            patch.object(app.cv2, "waitKey", side_effect=next_key),
            patch.object(app.cv2, "destroyAllWindows", destroy),
            patch.object(app, "_draw_line", side_effect=record_text),
            patch.object(app.time, "sleep", return_value=None),
        ]

        for name, value in (settings or {}).items():
            patches.append(patch.object(app, name, value))

        result = {}

        for patcher in patches:
            patcher.start()

        try:
            result["exit_code"] = app.main()
        finally:
            for patcher in reversed(patches):
                patcher.stop()

        result.update({
            "engine": engine,
            "monitor_started": monitor_started,
            "drawn": drawn,
            "destroy": destroy,
            "camera_events": camera_events,
        })

        return result


class FrameErrorTests(MainLoopTestCase):

    def test_one_bad_frame_does_not_stop_the_loop(self):
        camera = FakeCamera(reads=[good(), good()])

        result = self.run_main(
            cameras=[camera],
            results=[ValueError("detector failed"), observations()],
            wait_keys=[-1, QUIT]
        )

        self.assertEqual(result["exit_code"], app.EXIT_OK)
        self.assertEqual(result["engine"].calls, 2)
        self.assertEqual(camera.release_calls, 1)
        self.assertEqual(result["destroy"].call_count, 1)
        self.assertIn(ERROR_MESSAGE, result["drawn"])
        self.assertIn("Faces: 1", result["drawn"])

    def test_error_message_is_cleared_after_a_good_frame(self):
        camera = FakeCamera(reads=[good(), good()])

        result = self.run_main(
            cameras=[camera],
            results=[ValueError("detector failed"), observations()],
            wait_keys=[-1, QUIT]
        )

        drawn = result["drawn"]

        self.assertLess(
            drawn.index(ERROR_MESSAGE),
            drawn.index("Faces: 1")
        )
        self.assertEqual(drawn.count(ERROR_MESSAGE), 1)

    def test_ui_message_has_no_exception_text(self):
        reporter = app.FrameErrorReporter()

        reporter.report(ValueError("secret path /home/user/private"))

        self.assertEqual(
            reporter.message,
            "Frame skipped: ValueError. Monitoring continues."
        )
        self.assertNotIn("secret", reporter.message)
        self.assertNotIn("/home", reporter.message)

    def test_q_still_exits_after_one_frame(self):
        camera = FakeCamera(reads=[good(), good()])

        result = self.run_main(
            cameras=[camera],
            results=[observations()],
            wait_keys=[QUIT]
        )

        self.assertEqual(result["exit_code"], app.EXIT_OK)
        self.assertEqual(result["engine"].calls, 1)
        self.assertEqual(camera.release_calls, 1)


class ErrorRateLimitTests(MainLoopTestCase):

    def test_repeated_identical_errors_are_printed_once(self):
        buffer = io.StringIO()
        errors = io.StringIO()
        camera = FakeCamera(reads=[good(), good(), good(), good()])

        with redirect_stdout(buffer), redirect_stderr(errors):
            result = self.run_main(
                cameras=[camera],
                results=[
                    ValueError("same failure"),
                    ValueError("same failure"),
                    ValueError("same failure"),
                    ValueError("same failure")
                ],
                wait_keys=[-1, -1, -1, QUIT]
            )

        self.assertEqual(buffer.getvalue().count("Frame processing failed"), 1)
        self.assertEqual(errors.getvalue().count("Traceback"), 1)
        self.assertEqual(result["engine"].calls, 4)
        self.assertEqual(result["drawn"].count(ERROR_MESSAGE), 4)

    def test_identical_error_after_success_is_suppressed(self):
        buffer = io.StringIO()
        camera = FakeCamera(reads=[good(), good(), good()])

        with redirect_stdout(buffer):
            result = self.run_main(
                cameras=[camera],
                results=[
                    ValueError("same failure"),
                    observations(),
                    ValueError("same failure")
                ],
                wait_keys=[-1, -1, QUIT]
            )

        self.assertEqual(buffer.getvalue().count("Frame processing failed"), 1)
        self.assertEqual(result["drawn"].count(ERROR_MESSAGE), 2)

    def test_different_errors_are_each_printed(self):
        buffer = io.StringIO()
        camera = FakeCamera(reads=[good(), good()])

        with redirect_stdout(buffer):
            result = self.run_main(
                cameras=[camera],
                results=[
                    ValueError("first"),
                    RuntimeError("second")
                ],
                wait_keys=[-1, QUIT]
            )

        self.assertEqual(buffer.getvalue().count("Frame processing failed"), 2)

    def test_reporter_prints_again_after_the_repeat_window(self):
        now = [0.0]
        reporter = app.FrameErrorReporter(
            repeat_seconds=5.0,
            clock=lambda: now[0]
        )
        error = ValueError("same failure")

        self.assertTrue(reporter.report(error))

        now[0] = 1.0
        self.assertFalse(reporter.report(error))

        now[0] = 6.0
        self.assertTrue(reporter.report(error))


class CameraRecoveryTests(MainLoopTestCase):

    def test_temporary_read_failure_then_success(self):
        camera = FakeCamera(reads=[bad(), good()])

        result = self.run_main(
            cameras=[camera],
            results=[observations()],
            wait_keys=[QUIT]
        )

        self.assertEqual(result["exit_code"], app.EXIT_OK)
        self.assertEqual(result["engine"].calls, 1)
        self.assertEqual(len(result["camera_events"]), 1)

    def test_recovery_after_consecutive_failures(self):
        old = FakeCamera(reads=[bad(), bad(), bad()])
        new = FakeCamera(reads=[good()])

        result = self.run_main(
            cameras=[old, new],
            results=[observations()],
            wait_keys=[QUIT],
            settings={"MAX_CONSECUTIVE_READ_FAILURES": 3}
        )

        self.assertEqual(result["exit_code"], app.EXIT_OK)
        self.assertEqual(result["engine"].calls, 1)
        self.assertEqual(len(result["camera_events"]), 2)
        self.assertEqual(old.release_calls, 1)
        self.assertEqual(new.release_calls, 1)

    def test_old_camera_is_released_before_replacement(self):
        old = FakeCamera(reads=[bad(), bad(), bad()])
        new = FakeCamera(reads=[good()])

        result = self.run_main(
            cameras=[old, new],
            results=[observations()],
            wait_keys=[QUIT],
            settings={"MAX_CONSECUTIVE_READ_FAILURES": 3}
        )

        second_open = result["camera_events"][1]
        self.assertEqual(second_open[0], 1)
        self.assertEqual(second_open[1][0], 1)

    def test_engine_is_not_recreated_during_recovery(self):
        old = FakeCamera(reads=[bad(), bad(), bad()])
        new = FakeCamera(reads=[good()])

        result = self.run_main(
            cameras=[old, new],
            results=[observations()],
            wait_keys=[QUIT],
            settings={"MAX_CONSECUTIVE_READ_FAILURES": 3}
        )

        self.assertEqual(result["monitor_started"].call_count, 1)

    def test_successful_recovery_resets_the_failure_counter(self):
        old = FakeCamera(reads=[bad(), bad(), bad()])
        new = FakeCamera(reads=[
            bad(), bad(), good(), bad(), bad(), good()
        ])

        result = self.run_main(
            cameras=[old, new],
            results=[observations(), observations()],
            wait_keys=[-1, -1, -1, -1, QUIT],
            settings={"MAX_CONSECUTIVE_READ_FAILURES": 3}
        )

        self.assertEqual(result["exit_code"], app.EXIT_OK)
        self.assertEqual(len(result["camera_events"]), 2)
        self.assertEqual(result["engine"].calls, 2)

    def test_recovery_failure_returns_non_zero(self):
        old = FakeCamera(reads=[bad(), bad(), bad()])
        failed_one = FakeCamera(opened=False)
        failed_two = FakeCamera(opened=False)
        buffer = io.StringIO()

        with redirect_stdout(buffer):
            result = self.run_main(
                cameras=[old, failed_one, failed_two],
                results=[],
                wait_keys=[QUIT],
                settings={
                    "MAX_CONSECUTIVE_READ_FAILURES": 3,
                    "MAX_CAMERA_REOPEN_ATTEMPTS": 2,
                }
            )

        self.assertEqual(result["exit_code"], app.EXIT_CAMERA_FAILURE)
        self.assertNotEqual(result["exit_code"], 0)
        self.assertIn("Monitoring stopped", buffer.getvalue())
        self.assertEqual(len(result["camera_events"]), 3)
        self.assertEqual(old.release_calls, 1)
        self.assertEqual(failed_one.release_calls, 1)
        self.assertEqual(failed_two.release_calls, 1)
        self.assertEqual(result["destroy"].call_count, 1)

    def test_recovery_round_limit_returns_non_zero(self):
        first = FakeCamera(reads=[bad()])
        second = FakeCamera(reads=[bad()])
        third = FakeCamera(reads=[bad()])

        result = self.run_main(
            cameras=[first, second, third],
            results=[],
            wait_keys=[QUIT],
            settings={
                "MAX_CONSECUTIVE_READ_FAILURES": 1,
                "MAX_CAMERA_REOPEN_ATTEMPTS": 1,
                "MAX_CAMERA_RECOVERY_ROUNDS": 2,
            }
        )

        self.assertEqual(result["exit_code"], app.EXIT_CAMERA_FAILURE)
        self.assertEqual(len(result["camera_events"]), 3)
        self.assertEqual(first.release_calls, 1)
        self.assertEqual(second.release_calls, 1)
        self.assertEqual(third.release_calls, 1)
        self.assertEqual(result["destroy"].call_count, 1)

    def test_cleanup_after_recovery_failure(self):
        old = FakeCamera(reads=[bad(), bad(), bad()])
        failed = FakeCamera(opened=False)
        engine = FakeEngine([])
        engine.close_error = RuntimeError("close failed")

        result = self.run_main(
            cameras=[old, failed],
            results=[],
            wait_keys=[QUIT],
            engine=engine,
            settings={
                "MAX_CONSECUTIVE_READ_FAILURES": 3,
                "MAX_CAMERA_REOPEN_ATTEMPTS": 1,
            }
        )

        self.assertEqual(result["exit_code"], app.EXIT_CAMERA_FAILURE)
        self.assertEqual(engine.close_calls, 1)
        self.assertEqual(old.release_calls, 1)
        self.assertEqual(result["destroy"].call_count, 1)


class StartupAndCleanupTests(MainLoopTestCase):

    def test_camera_open_failure_returns_non_zero_without_loop(self):
        camera = FakeCamera(opened=False)
        buffer = io.StringIO()

        with redirect_stdout(buffer):
            result = self.run_main(
                cameras=[camera],
                results=[],
                wait_keys=[QUIT]
            )

        self.assertEqual(result["exit_code"], app.EXIT_CAMERA_FAILURE)
        self.assertNotEqual(result["exit_code"], 0)
        self.assertIn("Monitoring stopped", buffer.getvalue())
        self.assertEqual(camera.release_calls, 1)
        self.assertEqual(result["monitor_started"].call_count, 0)
        self.assertEqual(result["destroy"].call_count, 1)

    def test_engine_start_failure_is_not_swallowed(self):
        camera = FakeCamera(reads=[])
        destroy = MagicMock()

        with patch.object(
            app.cv2, "VideoCapture", return_value=camera
        ), patch.object(
            app, "MonitoringEngine",
            side_effect=RuntimeError("cannot start engine")
        ), patch.object(
            app.cv2, "destroyAllWindows", destroy
        ), patch.object(
            app.cv2, "imshow"
        ):
            with self.assertRaises(RuntimeError):
                app.main()

        self.assertEqual(camera.release_calls, 1)
        self.assertEqual(destroy.call_count, 1)

    def test_camera_is_released_when_engine_close_raises(self):
        camera = FakeCamera(reads=[good()])
        engine = FakeEngine([observations()])
        engine.close_error = RuntimeError("close failed")

        result = self.run_main(
            cameras=[camera],
            results=[],
            wait_keys=[QUIT],
            engine=engine
        )

        self.assertEqual(engine.close_calls, 1)
        self.assertEqual(camera.release_calls, 1)
        self.assertEqual(result["destroy"].call_count, 1)

    def test_windows_are_destroyed_when_camera_release_raises(self):
        camera = FakeCamera(
            reads=[good()],
            release_error=RuntimeError("release failed")
        )

        result = self.run_main(
            cameras=[camera],
            results=[observations()],
            wait_keys=[QUIT]
        )

        self.assertEqual(camera.release_calls, 1)
        self.assertEqual(result["engine"].close_calls, 1)
        self.assertEqual(result["destroy"].call_count, 1)

class UnknownFaceCountTests(MainLoopTestCase):
    """Stage 6.4.4-C: face_count=None is unknown, not zero faces."""

    def texts(self, lines):
        return [text for text, _color, _scale in lines]

    def render(self, face_count):
        reporter = app.FrameErrorReporter()
        return app._frame_lines(
            observations(face_count=face_count), FakeEngine([]), reporter)

    def test_unknown_does_not_raise(self):
        lines = self.render(None)
        self.assertTrue(lines)

    def test_unknown_shows_unavailable_message(self):
        lines = self.render(None)
        self.assertIn("Face detection: unavailable", self.texts(lines))
        self.assertNotIn("Faces: None", self.texts(lines))

    def test_unknown_has_no_face_count_event_line(self):
        lines = self.render(None)
        observed_lines = [
            text for text in self.texts(lines)
            if text.startswith("Observed:")]
        recorded_lines = [
            text for text in self.texts(lines)
            if text.startswith("Recorded this frame:")]
        self.assertEqual(observed_lines, [])
        self.assertEqual(recorded_lines, [])

    def test_zero_faces_unchanged(self):
        lines = self.render(0)
        texts = self.texts(lines)
        self.assertIn("Faces: 0", texts)
        self.assertNotIn("Face detection: unavailable", texts)
        self.assertIn("Observed: no face in frame.", texts)
        self.assertFalse(any(
            text.startswith("Recorded this frame:") for text in texts))

    def test_one_face_unchanged(self):
        lines = self.render(1)
        texts = self.texts(lines)
        self.assertIn("Faces: 1", texts)
        self.assertNotIn("Face detection: unavailable", texts)
        self.assertFalse(any(
            text.startswith("Observed:") for text in texts))
        self.assertFalse(any(
            text.startswith("Recorded this frame:") for text in texts))

    def test_multiple_faces_unchanged(self):
        lines = self.render(2)
        texts = self.texts(lines)
        self.assertIn("Faces: 2", texts)
        self.assertNotIn("Face detection: unavailable", texts)
        self.assertIn(
            "Observed: more than one face in frame.", texts)

    def test_unknown_in_main_loop_shows_unavailable_and_continues(self):
        camera = FakeCamera(reads=[good(), good()])

        result = self.run_main(
            cameras=[camera],
            results=[observations(face_count=None), observations()],
            wait_keys=[-1, QUIT]
        )

        self.assertEqual(result["exit_code"], app.EXIT_OK)
        self.assertEqual(result["engine"].calls, 2)
        self.assertIn("Face detection: unavailable", result["drawn"])
        self.assertNotIn("Faces: None", result["drawn"])
        self.assertNotIn(ERROR_MESSAGE, result["drawn"])

    def test_frame_error_handling_still_works(self):
        camera = FakeCamera(reads=[good(), good()])

        result = self.run_main(
            cameras=[camera],
            results=[ValueError("detector failed"), observations()],
            wait_keys=[-1, QUIT]
        )

        self.assertEqual(result["exit_code"], app.EXIT_OK)
        self.assertIn(ERROR_MESSAGE, result["drawn"])
        self.assertIn("Faces: 1", result["drawn"])


class RecordedEventDisplayTests(MainLoopTestCase):
    """Stage 7.1-B2: Observed lines differ from Recorded lines."""

    TURNED_POSE = {
        "relative_pitch": 0.0,
        "relative_yaw": 50.0,
        "relative_roll": 0.0
    }

    def texts(self, lines):
        return [text for text, _color, _scale in lines]

    def render(self, face_count=1, pose=None, recorded="legacy"):
        obs = observations(face_count=face_count)
        if pose is not None:
            obs["head_pose"] = pose
        if recorded != "legacy":
            obs["recorded_events"] = recorded
        reporter = app.FrameErrorReporter()
        return app._frame_lines(obs, FakeEngine([]), reporter)

    def test_legacy_dict_without_recorded_events_is_safe(self):
        texts = self.texts(self.render(face_count=0))
        self.assertNotIn("recorded_events", observations(face_count=0))
        self.assertIn("Observed: no face in frame.", texts)
        self.assertFalse(any(
            text.startswith("Recorded this frame:") for text in texts))

        texts = self.texts(self.render(face_count=2))
        self.assertIn("Observed: more than one face in frame.", texts)
        self.assertFalse(any(
            text.startswith("Recorded this frame:") for text in texts))

        texts = self.texts(self.render(pose=self.TURNED_POSE))
        self.assertIn("Observed: head turned beyond set range.", texts)
        self.assertFalse(any(
            text.startswith("Recorded this frame:") for text in texts))

    def test_observed_only_when_no_successful_write(self):
        texts = self.texts(self.render(pose=self.TURNED_POSE, recorded=[]))
        self.assertIn("Observed: head turned beyond set range.", texts)
        self.assertFalse(any(
            text.startswith("Recorded this frame:") for text in texts))
        joined = " ".join(texts)
        self.assertNotIn("disk", joined)
        self.assertNotIn("OSError", joined)
        self.assertNotIn("secret", joined)

    def test_successful_head_write_shows_both_lines(self):
        texts = self.texts(self.render(
            pose=self.TURNED_POSE,
            recorded=["HEAD_ORIENTATION_CHANGE"]))
        self.assertIn("Observed: head turned beyond set range.", texts)
        self.assertIn(
            "Recorded this frame: head-orientation event.", texts)

    def test_face_count_recorded_lines_are_distinct(self):
        texts = self.texts(self.render(
            face_count=0, recorded=["NO_FACE_DETECTED"]))
        self.assertIn("Observed: no face in frame.", texts)
        self.assertIn("Recorded this frame: no-face event.", texts)
        self.assertNotIn(
            "Recorded this frame: multiple-faces event.", texts)
        self.assertNotIn(
            "Recorded this frame: head-orientation event.", texts)

        texts = self.texts(self.render(
            face_count=2, recorded=["MULTIPLE_FACES"]))
        self.assertIn("Observed: more than one face in frame.", texts)
        self.assertIn(
            "Recorded this frame: multiple-faces event.", texts)
        self.assertNotIn("Recorded this frame: no-face event.", texts)
        self.assertNotIn(
            "Recorded this frame: head-orientation event.", texts)

    def test_normal_frame_has_no_observed_or_recorded_lines(self):
        texts = self.texts(self.render(recorded=[]))
        self.assertFalse(any(
            text.startswith("Observed:") for text in texts))
        self.assertFalse(any(
            text.startswith("Recorded this frame:") for text in texts))

    def test_recorded_line_does_not_stay_stale(self):
        first = self.texts(self.render(
            pose=self.TURNED_POSE,
            recorded=["HEAD_ORIENTATION_CHANGE"]))
        self.assertIn(
            "Recorded this frame: head-orientation event.", first)

        second = self.texts(self.render(pose=self.TURNED_POSE, recorded=[]))
        self.assertIn("Observed: head turned beyond set range.", second)
        self.assertNotIn(
            "Recorded this frame: head-orientation event.", second)

    def test_unknown_face_count_has_no_false_lines(self):
        for recorded in ([], "legacy"):
            texts = self.texts(self.render(face_count=None, recorded=recorded))
            self.assertIn("Face detection: unavailable", texts)
            self.assertNotIn("Observed: no face in frame.", texts)
            self.assertFalse(any(
                text.startswith("Observed:") for text in texts))
            self.assertFalse(any(
                text.startswith("Recorded this frame:") for text in texts))


if __name__ == "__main__":
    unittest.main()
