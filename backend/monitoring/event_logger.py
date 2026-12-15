"""Append-only event logging to a fixed six-column CSV file.

The CSV schema is:
    timestamp,event_type,description,confidence,face_count,review_status

Existing files are never rewritten. An existing file with a different header
is reported with a ``CSVSchemaError`` instead of being appended to or
migrated, so historical records stay intact.
"""

import csv
import math
import os
import threading
from datetime import datetime, timezone


CSV_FIELDS = (
    "timestamp",
    "event_type",
    "description",
    "confidence",
    "face_count",
    "review_status"
)

DEFAULT_CSV_FILENAME = "monitoring_events.csv"
PENDING_REVIEW_STATUS = "PENDING"

# One lock per CSV path, shared by every logger in this process. This keeps
# rows from different threads or EventLogger instances from interleaving.
_file_locks = {}
_file_locks_guard = threading.Lock()


class CSVSchemaError(ValueError):
    """An existing CSV file has a header this logger cannot append to."""


def _lock_for(filename):
    path = os.path.abspath(filename)

    with _file_locks_guard:
        lock = _file_locks.get(path)

        if lock is None:
            lock = threading.Lock()
            _file_locks[path] = lock

        return lock


def _current_timestamp():
    """UTC time in ISO 8601 format, for example 2026-12-14T21:51:00+00:00."""
    return datetime.now(timezone.utc).isoformat()


class EventLogger:
    def __init__(self, filename=DEFAULT_CSV_FILENAME):
        self.filename = filename
        self.fields = list(CSV_FIELDS)
        self._lock = _lock_for(filename)

        # Create the header, or report an incompatible existing header.
        with self._lock:
            self._prepare_file()

    # -- initialization and header checks ---------------------------------

    def _read_header(self):
        """Return the header cells, or None when the file is missing/empty."""
        if not os.path.exists(self.filename):
            return None

        with open(
            self.filename,
            mode="r",
            newline="",
            encoding="utf-8-sig"
        ) as file:
            line = file.readline()

        if not line.strip():
            return None

        return next(csv.reader([line]))

    def _check_header(self, header):
        if header != self.fields:
            raise CSVSchemaError(
                f"CSV file {self.filename!r} has an incompatible header "
                f"{header!r}. Expected {self.fields!r}. "
                "The file was not changed. Move or rename the old file to "
                "keep its records, then start again."
            )

    def _write_header(self):
        with open(
            self.filename,
            mode="w",
            newline="",
            encoding="utf-8"
        ) as file:
            writer = csv.DictWriter(
                file,
                fieldnames=self.fields
            )
            writer.writeheader()

    def _prepare_file(self):
        """Create a missing/empty file, or validate an existing header.

        The caller must hold ``self._lock``.
        """
        header = self._read_header()

        if header is None:
            # Missing, empty, or whitespace-only: no records can be lost.
            self._write_header()
            return

        self._check_header(header)

    # -- value checks and formatting --------------------------------------

    def _format_confidence(self, confidence):
        if confidence is None:
            return ""

        if isinstance(confidence, bool) or not isinstance(
            confidence, (int, float)
        ):
            raise ValueError(
                "confidence must be a number between 0 and 1, or None"
            )

        number = float(confidence)

        if not math.isfinite(number) or not 0.0 <= number <= 1.0:
            raise ValueError(
                "confidence must be a number between 0 and 1, or None"
            )

        return format(number, ".12g")

    def _format_face_count(self, face_count):
        if face_count is None:
            return ""

        if isinstance(face_count, bool) or not isinstance(face_count, int):
            raise ValueError(
                "face_count must be a whole number of zero or more, or None"
            )

        if face_count < 0:
            raise ValueError(
                "face_count must be a whole number of zero or more, or None"
            )

        return str(face_count)

    # -- logging -----------------------------------------------------------

    def log_event(
        self,
        event_type,
        description,
        confidence=None,
        face_count=None
    ):
        if not isinstance(event_type, str) or not event_type.strip():
            raise ValueError("event_type must be a non-empty text value")

        if not isinstance(description, str):
            raise ValueError("description must be a text value")

        event = {
            "timestamp": _current_timestamp(),
            "event_type": event_type,
            "description": description,
            "confidence": self._format_confidence(confidence),
            "face_count": self._format_face_count(face_count),
            "review_status": PENDING_REVIEW_STATUS
        }

        with self._lock:
            # Re-check on every write: the file may be replaced or emptied.
            self._prepare_file()

            with open(
                self.filename,
                mode="a",
                newline="",
                encoding="utf-8"
            ) as file:
                writer = csv.DictWriter(
                    file,
                    fieldnames=self.fields
                )
                writer.writerow(event)
                file.flush()
                os.fsync(file.fileno())

        print(f"[EVENT] {event_type}: {description}")
