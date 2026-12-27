"""Human-review record helpers for RT-7C synthetic object-detection fixtures.

Review records are separate from ``manifest.json``. Expected labels in the
manifest are never changed by this module. Any correction proposed by a
reviewer is stored next to the original labels in the review history.
"""

from datetime import datetime, timezone
import json
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
FIXTURE_DIR = BACKEND_DIR / "tests" / "fixtures" / "object_detection"
MANIFEST_PATH = FIXTURE_DIR / "manifest.json"
REVIEW_RECORDS_PATH = FIXTURE_DIR / "review_records.json"

PENDING = "pending_review"
DECISIONS = (
    PENDING,
    "approved",
    "rejected",
    "needs_correction",
    "uncertain",
)
REVIEWER_DECISIONS = tuple(d for d in DECISIONS if d != PENDING)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def is_valid_iso_timestamp(value) -> bool:
    if not isinstance(value, str) or not value:
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def load_manifest(path: Path = MANIFEST_PATH) -> dict:
    return json.loads(Path(path).read_text())


def load_records(path: Path = REVIEW_RECORDS_PATH) -> dict:
    return json.loads(Path(path).read_text())


def _original_labels(entry: dict, kind: str) -> list[str]:
    if kind == "image":
        return list(entry.get("expected_labels", []))
    return list(entry.get("expected_prohibited_labels", []))


def _original_counts(entry: dict, kind: str) -> dict:
    if kind == "image":
        return dict(entry.get("expected_counts", {}))
    return {}


def make_record(entry: dict, kind: str) -> dict:
    return {
        "id": entry["id"],
        "kind": kind,
        "decision": PENDING,
        "review_status": PENDING,
        "notes": "",
        "reviewer_reference": None,
        "reviewed_at": None,
        "verified_labels": [],
        "verified_object_count": {},
        "sequence_checks": None,
        "approval_confirmation": False,
        "original_expected_labels": _original_labels(entry, kind),
        "original_expected_counts": _original_counts(entry, kind),
        "corrections": [],
        "history": [],
        "updated_at": None,
    }


def build_initial_records(manifest: dict) -> dict:
    records = {}
    for fixture in manifest.get("fixtures", []):
        records[fixture["id"]] = make_record(fixture, "image")
    for sequence in manifest.get("sequences", []):
        records[sequence["id"]] = make_record(sequence, "sequence")
    return {
        "schema_version": 1,
        "record_type": "rt7c_human_review_records",
        "note": (
            "Human review records. Expected labels in manifest.json stay "
            "unchanged until a reviewer explicitly approves a correction."
        ),
        "records": records,
    }


def ensure_review_records(
    manifest: dict | None = None, records: dict | None = None
) -> dict:
    """Return records with one pending entry for every manifest ID."""
    if manifest is None:
        manifest = load_manifest()
    if records is None:
        records = (
            load_records()
            if REVIEW_RECORDS_PATH.is_file()
            else build_initial_records(manifest)
        )
    entries = records.setdefault("records", {})
    for fixture in manifest.get("fixtures", []):
        if fixture["id"] not in entries:
            entries[fixture["id"]] = make_record(fixture, "image")
    for sequence in manifest.get("sequences", []):
        if sequence["id"] not in entries:
            entries[sequence["id"]] = make_record(sequence, "sequence")
    return records


def save_records(records: dict, path: Path = REVIEW_RECORDS_PATH) -> None:
    Path(path).write_text(json.dumps(records, indent=2) + "\n")


def approved_evaluation_subset(manifest: dict, records: dict) -> dict:
    """Return only entries with an explicit approved human decision."""
    approved = {
        entry_id
        for entry_id, record in records.get("records", {}).items()
        if record.get("decision") == "approved"
    }
    return {
        "fixtures": [
            fixture
            for fixture in manifest.get("fixtures", [])
            if fixture["id"] in approved
        ],
        "sequences": [
            sequence
            for sequence in manifest.get("sequences", [])
            if sequence["id"] in approved
        ],
    }


def _normalise_labels(value) -> list[str]:
    if not isinstance(value, list) or any(
        not isinstance(label, str) for label in value
    ):
        raise ValueError("verified_labels must be a list of strings")
    return [label.strip() for label in value if label.strip()]


def _normalise_counts(value) -> dict:
    if not isinstance(value, dict):
        raise ValueError("verified_object_count must be an object")
    counts = {}
    for key, count in value.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError("verified_object_count keys must be labels")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError(
                "verified_object_count values must be non-negative integers"
            )
        counts[key.strip()] = count
    return counts


def _normalise_sequence_checks(value, entry: dict) -> dict:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("sequence_checks must be an object")
    checks = {
        "frame_order_verified": bool(value.get("frame_order_verified")),
        "visible_frames_verified": bool(value.get("visible_frames_verified")),
        "classification_verified": bool(
            value.get("classification_verified")
        ),
        "observed_visible_frames": value.get("observed_visible_frames", []),
        "mismatch_notes": str(value.get("mismatch_notes", "")),
    }
    observed = checks["observed_visible_frames"]
    if not isinstance(observed, list) or any(
        isinstance(index, bool) or not isinstance(index, int)
        for index in observed
    ):
        raise ValueError(
            "observed_visible_frames must be a list of frame indexes"
        )
    frame_count = int(entry.get("frames", 0))
    if any(index < 0 or index >= frame_count for index in observed):
        raise ValueError("observed_visible_frames out of range")
    classification = (
        "persistent"
        if list(entry.get("visible_frames", []))
        == list(range(frame_count))
        else "short_lived"
    )
    checks["expected_classification"] = classification
    return checks


def _upsert_correction(
    record: dict,
    field: str,
    original: object,
    proposed: object,
    reviewer_reference: str,
    approve_correction: bool,
    timestamp: str,
) -> None:
    corrections = record.setdefault("corrections", [])
    original_labels = record.get("original_expected_labels")
    original_counts = record.get("original_expected_counts")

    def matches(item: dict) -> bool:
        if item.get("field") != field:
            return False
        if field == "expected_counts":
            return (
                item.get("original_expected_counts") == original_counts
                and item.get("proposed_expected_counts") == proposed
            )
        return (
            item.get("original_expected_labels") == original_labels
            and item.get("proposed_expected_labels") == proposed
        )

    existing = next((item for item in corrections if matches(item)), None)
    status = (
        "reviewer_confirmed"
        if approve_correction
        else "proposed_pending_approval"
    )
    proposed_labels = proposed if field == "expected_labels" else None
    proposed_counts = proposed if field == "expected_counts" else None
    if existing is None:
        correction = {
            "field": field,
            "original_expected_labels": original_labels,
            "original_expected_counts": original_counts,
            "proposed_expected_labels": proposed_labels,
            "proposed_expected_counts": proposed_counts,
            "status": status,
            "recorded_at": timestamp,
            "reviewer_reference": reviewer_reference,
        }
        corrections.append(correction)
        record.setdefault("history", []).append(
            {
                "event": "correction_proposed",
                "field": field,
                "original_expected_labels": original_labels,
                "original_expected_counts": original_counts,
                "proposed_expected_labels": proposed_labels,
                "proposed_expected_counts": proposed_counts,
                "status": status,
                "timestamp": timestamp,
                "reviewer_reference": reviewer_reference,
            }
        )
    else:
        existing["status"] = status
        existing["recorded_at"] = timestamp
        existing["reviewer_reference"] = reviewer_reference
    if approve_correction:
        record.setdefault("history", []).append(
            {
                "event": "correction_confirmed",
                "field": field,
                "original_expected_labels": original_labels,
                "original_expected_counts": original_counts,
                "proposed_expected_labels": proposed_labels,
                "proposed_expected_counts": proposed_counts,
                "timestamp": timestamp,
                "reviewer_reference": reviewer_reference,
            }
        )


def apply_review_update(
    records: dict,
    manifest: dict,
    entry_id: str,
    payload: dict,
) -> dict:
    """Apply one explicit reviewer update to an in-memory records object.

    Raises ValueError when required human-review fields are missing.
    Never modifies the manifest.
    """
    entries = records.get("records", {})
    if entry_id not in entries:
        raise ValueError("unknown review record id")
    record = entries[entry_id]
    fixtures = {f["id"]: f for f in manifest.get("fixtures", [])}
    sequences = {s["id"]: s for s in manifest.get("sequences", [])}
    if entry_id in fixtures:
        entry = fixtures[entry_id]
        kind = "image"
    elif entry_id in sequences:
        entry = sequences[entry_id]
        kind = "sequence"
    else:
        raise ValueError("review record has no manifest entry")

    decision = payload.get("decision", record.get("decision", PENDING))
    if decision not in DECISIONS:
        raise ValueError(f"invalid decision: {decision!r}")

    notes = payload.get("notes", record.get("notes", ""))
    if not isinstance(notes, str):
        raise ValueError("notes must be a string")
    reviewer_reference = payload.get(
        "reviewer_reference", record.get("reviewer_reference")
    )
    if reviewer_reference is None:
        reviewer_reference = ""
    if not isinstance(reviewer_reference, str):
        raise ValueError("reviewer_reference must be a string")
    reviewer_reference = reviewer_reference.strip()
    if decision != PENDING and not reviewer_reference:
        raise ValueError(
            "reviewer_reference is required for an explicit human decision"
        )

    if "verified_labels" in payload:
        verified_labels = _normalise_labels(payload["verified_labels"])
    else:
        verified_labels = list(record.get("verified_labels", []))
    if "verified_object_count" in payload:
        verified_count = _normalise_counts(payload["verified_object_count"])
    else:
        verified_count = dict(record.get("verified_object_count", {}))

    sequence_checks = record.get("sequence_checks")
    if kind == "sequence" and "sequence_checks" in payload:
        sequence_checks = _normalise_sequence_checks(
            payload["sequence_checks"], entry
        )
    if decision == "approved":
        if payload.get("confirm_approval") is not True:
            raise ValueError(
                "explicit confirmation is required to mark an entry approved"
            )
        if kind == "sequence":
            checks = sequence_checks or {}
            for key in (
                "frame_order_verified",
                "visible_frames_verified",
                "classification_verified",
            ):
                if checks.get(key) is not True:
                    raise ValueError(
                        f"sequence approval requires {key} to be true"
                    )

    timestamp = utc_now_iso()
    previous_decision = record.get("decision", PENDING)
    record["decision"] = decision
    record["review_status"] = decision
    record["notes"] = notes
    record["reviewer_reference"] = reviewer_reference or None
    record["verified_labels"] = verified_labels
    record["verified_object_count"] = verified_count
    record["sequence_checks"] = sequence_checks
    record["approval_confirmation"] = bool(
        decision == "approved" and payload.get("confirm_approval") is True
    )
    record["reviewed_at"] = timestamp if decision != PENDING else None
    record["updated_at"] = timestamp

    record.setdefault("history", []).append(
        {
            "event": "review_saved",
            "previous_decision": previous_decision,
            "decision": decision,
            "reviewer_reference": reviewer_reference or None,
            "timestamp": timestamp,
        }
    )

    if decision != PENDING:
        original_labels = record.get("original_expected_labels", [])
        if verified_labels != original_labels:
            _upsert_correction(
                record,
                "expected_labels",
                original_labels,
                verified_labels,
                reviewer_reference,
                payload.get("approve_correction") is True,
                timestamp,
            )
        if kind == "image":
            original_counts = record.get("original_expected_counts", {})
            if verified_count != original_counts:
                _upsert_correction(
                    record,
                    "expected_counts",
                    original_counts,
                    verified_count,
                    reviewer_reference,
                    payload.get("approve_correction") is True,
                    timestamp,
                )
    return record
