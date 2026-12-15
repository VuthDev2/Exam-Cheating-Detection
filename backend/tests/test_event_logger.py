import csv
import os
import re
import tempfile
import threading
import unittest
from datetime import datetime, timezone

from monitoring.event_logger import (
    CSV_FIELDS,
    CSVSchemaError,
    DEFAULT_CSV_FILENAME,
    EventLogger
)


REAL_LOG = "monitoring_events.csv"
REAL_LOG_PATH = os.path.abspath(REAL_LOG)
TIMESTAMP_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?\+00:00$"
)

# Every EventLogger created during this test run is recorded, so a test can
# prove that none of them points at the real monitoring_events.csv. The real
# file can also change from the running app, so a size/mtime comparison would
# be flaky.
_used_filenames = []
_original_init = EventLogger.__init__


def _recording_init(self, filename=DEFAULT_CSV_FILENAME):
    _used_filenames.append(os.path.abspath(filename))
    _original_init(self, filename)


EventLogger.__init__ = _recording_init


def tearDownModule():
    EventLogger.__init__ = _original_init

    if REAL_LOG_PATH in _used_filenames:
        raise AssertionError(
            "A test used the real event log path: "
            f"{REAL_LOG_PATH}"
        )


class EventLoggerTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.filename = os.path.join(
            self.temp_dir.name,
            "events.csv"
        )

    def read_rows(self):
        with open(
            self.filename,
            mode="r",
            newline="",
            encoding="utf-8"
        ) as file:
            return list(csv.DictReader(file))

    def read_header(self):
        with open(
            self.filename,
            mode="r",
            newline="",
            encoding="utf-8"
        ) as file:
            return next(csv.reader([file.readline()]))

    def read_bytes(self):
        with open(self.filename, mode="rb") as file:
            return file.read()

    def test_file_created_with_header(self):
        EventLogger(filename=self.filename)

        with open(
            self.filename,
            mode="r",
            newline="",
            encoding="utf-8"
        ) as file:
            header = file.readline().strip().split(",")

        self.assertEqual(
            header,
            [
                "timestamp",
                "event_type",
                "description",
                "confidence",
                "face_count",
                "review_status"
            ]
        )
        self.assertEqual(tuple(header), CSV_FIELDS)

    def test_log_event_writes_one_row(self):
        logger = EventLogger(filename=self.filename)

        logger.log_event(
            event_type="MULTIPLE_FACES",
            description="Multiple faces detected.",
            confidence=0.95,
            face_count=2
        )

        rows = self.read_rows()

        self.assertEqual(len(rows), 1)
        self.assertEqual(
            list(rows[0].keys()),
            list(CSV_FIELDS)
        )
        self.assertEqual(rows[0]["event_type"], "MULTIPLE_FACES")
        self.assertEqual(
            rows[0]["description"],
            "Multiple faces detected."
        )
        self.assertEqual(rows[0]["confidence"], "0.95")
        self.assertEqual(rows[0]["face_count"], "2")
        self.assertEqual(rows[0]["review_status"], "PENDING")

        # Timestamp must parse as ISO 8601.
        datetime.fromisoformat(rows[0]["timestamp"])

    def test_log_event_appends(self):
        logger = EventLogger(filename=self.filename)

        logger.log_event(
            event_type="NO_FACE_DETECTED",
            description="No face.",
            face_count=0
        )
        logger.log_event(
            event_type="HEAD_ORIENTATION_CHANGE",
            description="Head turned.",
            face_count=1
        )

        rows = self.read_rows()

        self.assertEqual(len(rows), 2)
        self.assertEqual(
            [row["event_type"] for row in rows],
            ["NO_FACE_DETECTED", "HEAD_ORIENTATION_CHANGE"]
        )

    def test_reopen_does_not_duplicate_header(self):
        EventLogger(filename=self.filename)
        EventLogger(filename=self.filename)

        with open(
            self.filename,
            mode="r",
            newline="",
            encoding="utf-8"
        ) as file:
            lines = [
                line for line in file.read().splitlines()
                if line
            ]

        self.assertEqual(len(lines), 1)

    def test_timestamp_format_is_consistent(self):
        logger = EventLogger(filename=self.filename)

        for _ in range(3):
            logger.log_event(
                event_type="NO_FACE_DETECTED",
                description="No face detected in the camera frame.",
                face_count=0
            )

        rows = self.read_rows()
        stamps = [row["timestamp"] for row in rows]

        for stamp in stamps:
            self.assertRegex(stamp, TIMESTAMP_PATTERN)

            parsed = datetime.fromisoformat(stamp)
            self.assertIsNotNone(parsed.tzinfo)
            self.assertEqual(parsed.utcoffset(), timezone.utc.utcoffset(None))

        self.assertEqual(stamps, sorted(stamps))

    def test_all_rows_have_six_columns(self):
        logger = EventLogger(filename=self.filename)

        logger.log_event(
            event_type="NO_FACE_DETECTED",
            description="No face detected in the camera frame.",
            face_count=0
        )
        logger.log_event(
            event_type="MULTIPLE_FACES",
            description="Multiple faces detected in the camera frame.",
            face_count=2
        )

        with open(
            self.filename,
            mode="r",
            newline="",
            encoding="utf-8"
        ) as file:
            rows = list(csv.reader(file))

        self.assertEqual(rows[0], list(CSV_FIELDS))

        for row in rows[1:]:
            self.assertEqual(len(row), 6)

    def test_missing_values_are_written_as_empty_cells(self):
        logger = EventLogger(filename=self.filename)

        logger.log_event(
            event_type="NO_FACE_DETECTED",
            description="No face detected in the camera frame.",
            face_count=0
        )

        rows = self.read_rows()
        self.assertEqual(rows[0]["confidence"], "")
        self.assertEqual(rows[0]["face_count"], "0")

    def test_review_status_defaults_to_pending(self):
        logger = EventLogger(filename=self.filename)

        logger.log_event(
            event_type="NO_FACE_DETECTED",
            description="No face detected in the camera frame.",
            face_count=0
        )

        self.assertEqual(self.read_rows()[0]["review_status"], "PENDING")

    def test_invalid_confidence_is_rejected(self):
        logger = EventLogger(filename=self.filename)
        before = self.read_bytes()

        for value in (-0.1, 1.5, "0.9", True, float("nan")):
            with self.assertRaises(ValueError):
                logger.log_event(
                    event_type="MULTIPLE_FACES",
                    description="Multiple faces detected in the camera frame.",
                    confidence=value,
                    face_count=1
                )

        self.assertEqual(self.read_bytes(), before)

    def test_invalid_face_count_is_rejected(self):
        logger = EventLogger(filename=self.filename)
        before = self.read_bytes()

        for value in (-1, 2.5, "2", True):
            with self.assertRaises(ValueError):
                logger.log_event(
                    event_type="MULTIPLE_FACES",
                    description="Multiple faces detected in the camera frame.",
                    face_count=value
                )

        self.assertEqual(self.read_bytes(), before)

    def test_valid_boundary_values_are_written(self):
        logger = EventLogger(filename=self.filename)

        logger.log_event(
            event_type="MULTIPLE_FACES",
            description="Multiple faces detected in the camera frame.",
            confidence=0.0,
            face_count=0
        )
        logger.log_event(
            event_type="MULTIPLE_FACES",
            description="Multiple faces detected in the camera frame.",
            confidence=1.0,
            face_count=10
        )

        rows = self.read_rows()
        self.assertEqual(rows[0]["confidence"], "0")
        self.assertEqual(rows[0]["face_count"], "0")
        self.assertEqual(rows[1]["confidence"], "1")
        self.assertEqual(rows[1]["face_count"], "10")

    def test_missing_file_is_created_on_log(self):
        logger = EventLogger(filename=self.filename)
        os.remove(self.filename)
        self.assertFalse(os.path.exists(self.filename))

        logger.log_event(
            event_type="NO_FACE_DETECTED",
            description="No face detected in the camera frame.",
            face_count=0
        )

        self.assertEqual(self.read_header(), list(CSV_FIELDS))
        self.assertEqual(len(self.read_rows()), 1)

    def test_empty_file_gets_one_header(self):
        with open(self.filename, mode="w", encoding="utf-8"):
            pass

        logger = EventLogger(filename=self.filename)
        logger.log_event(
            event_type="NO_FACE_DETECTED",
            description="No face detected in the camera frame.",
            face_count=0
        )

        with open(
            self.filename,
            mode="r",
            newline="",
            encoding="utf-8"
        ) as file:
            lines = [line for line in file.read().splitlines() if line]

        self.assertEqual(len(lines), 2)
        self.assertEqual(self.read_header(), list(CSV_FIELDS))

    def test_header_written_once_after_many_events(self):
        logger = EventLogger(filename=self.filename)

        for index in range(5):
            logger.log_event(
                event_type="NO_FACE_DETECTED",
                description="No face detected in the camera frame.",
                face_count=0
            )

        with open(
            self.filename,
            mode="r",
            newline="",
            encoding="utf-8"
        ) as file:
            lines = [line for line in file.read().splitlines() if line]

        self.assertEqual(len(lines), 6)
        self.assertEqual(
            sum(1 for line in lines if line.startswith("timestamp,")),
            1
        )

    def test_malformed_header_is_reported_and_preserved(self):
        original = (
            "timestamp,event,confidence\r\n"
            "2026-12-13T21:40:07,NO_FACE,0.9\r\n"
        )

        with open(self.filename, mode="w", newline="", encoding="utf-8") as file:
            file.write(original)

        before = self.read_bytes()

        with self.assertRaises(CSVSchemaError) as context:
            EventLogger(filename=self.filename)

        self.assertIn("incompatible header", str(context.exception))
        self.assertEqual(self.read_bytes(), before)

    def test_three_column_header_is_reported_and_preserved(self):
        original = (
            "timestamp,event_type,face_count\r\n"
            "2026-12-13T21:40:07,SINGLE_FACE,1\r\n"
        )

        with open(self.filename, mode="w", newline="", encoding="utf-8") as file:
            file.write(original)

        before = self.read_bytes()

        with self.assertRaises(CSVSchemaError):
            EventLogger(filename=self.filename)

        self.assertEqual(self.read_bytes(), before)

    def test_valid_crlf_header_is_accepted(self):
        with open(self.filename, mode="w", newline="", encoding="utf-8") as file:
            file.write(",".join(CSV_FIELDS) + "\r\n")

        logger = EventLogger(filename=self.filename)
        logger.log_event(
            event_type="NO_FACE_DETECTED",
            description="No face detected in the camera frame.",
            face_count=0
        )

        self.assertEqual(len(self.read_rows()), 1)
        self.assertEqual(self.read_header(), list(CSV_FIELDS))

    def test_threads_do_not_corrupt_rows(self):
        logger = EventLogger(filename=self.filename)
        thread_count = 8
        events_per_thread = 25
        errors = []

        def worker(thread_index):
            try:
                for index in range(events_per_thread):
                    logger.log_event(
                        event_type="NO_FACE_DETECTED",
                        description="No face detected in the camera frame.",
                        face_count=thread_index
                    )
            except Exception as error:  # pragma: no cover - failure only
                errors.append(error)

        threads = [
            threading.Thread(target=worker, args=(index,))
            for index in range(thread_count)
        ]

        for thread in threads:
            thread.start()

        for thread in threads:
            thread.join()

        self.assertEqual(errors, [])

        with open(
            self.filename,
            mode="r",
            newline="",
            encoding="utf-8"
        ) as file:
            rows = list(csv.reader(file))

        self.assertEqual(rows[0], list(CSV_FIELDS))
        self.assertEqual(len(rows) - 1, thread_count * events_per_thread)

        for row in rows[1:]:
            self.assertEqual(len(row), 6)
            datetime.fromisoformat(row[0])
            self.assertEqual(row[5], "PENDING")


class RealLogUnchangedTests(unittest.TestCase):

    def test_no_test_uses_the_real_event_log(self):
        self.assertNotIn(REAL_LOG_PATH, _used_filenames)

    def test_real_event_log_keeps_its_own_header(self):
        if not os.path.exists(REAL_LOG):
            self.skipTest("No real event log exists.")

        with open(REAL_LOG, mode="r", newline="", encoding="utf-8") as file:
            first_line = file.readline()

        # Reading is safe. The file is never opened for writing by tests.
        self.assertTrue(first_line.strip())
        self.assertNotEqual(first_line.strip(), "")


if __name__ == "__main__":
    unittest.main()
