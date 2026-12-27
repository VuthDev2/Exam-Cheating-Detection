"""Validate RT-7C human-review records against the fixture manifest."""

import json
from pathlib import Path

from rt7c_review_records import (
    DECISIONS,
    MANIFEST_PATH,
    REVIEW_RECORDS_PATH,
    approved_evaluation_subset,
    is_valid_iso_timestamp,
)

VALID_CORRECTION_STATUSES = {
    "proposed_pending_approval",
    "reviewer_confirmed",
}


def validate(
    manifest_path: Path = MANIFEST_PATH,
    records_path: Path = REVIEW_RECORDS_PATH,
) -> list[str]:
    errors: list[str] = []
    manifest = json.loads(Path(manifest_path).read_text())
    records_doc = json.loads(Path(records_path).read_text())
    records = records_doc.get("records")
    if not isinstance(records, dict):
        return ["review records must contain a 'records' object"]

    fixtures = {f["id"]: f for f in manifest.get("fixtures", [])}
    sequences = {s["id"]: s for s in manifest.get("sequences", [])}
    expected_ids = set(fixtures) | set(sequences)

    for entry_id in sorted(expected_ids):
        if entry_id not in records:
            errors.append(f"missing review record for {entry_id!r}")
    for entry_id in records:
        if entry_id not in expected_ids:
            errors.append(
                f"review record {entry_id!r} does not reference a valid "
                "manifest ID"
            )

    for entry_id, record in records.items():
        context = f"review record {entry_id!r}"
        if not isinstance(record, dict):
            errors.append(f"{context}: must be an object")
            continue
        if record.get("id") != entry_id:
            errors.append(f"{context}: id field does not match key")
        expected_kind = (
            "image"
            if entry_id in fixtures
            else ("sequence" if entry_id in sequences else None)
        )
        if expected_kind and record.get("kind") != expected_kind:
            errors.append(
                f"{context}: kind must be {expected_kind!r}"
            )

        decision = record.get("decision")
        if decision not in DECISIONS:
            errors.append(f"{context}: invalid decision {decision!r}")
        if record.get("review_status") != decision:
            errors.append(
                f"{context}: review_status must match decision"
            )

        if not isinstance(record.get("notes"), str):
            errors.append(f"{context}: notes must be a string")
        reviewer = record.get("reviewer_reference")
        if reviewer is not None and not isinstance(reviewer, str):
            errors.append(f"{context}: reviewer_reference must be a string")
        reviewed_at = record.get("reviewed_at")
        if reviewed_at is not None and not is_valid_iso_timestamp(reviewed_at):
            errors.append(f"{context}: reviewed_at must be an ISO timestamp")

        if decision != "pending_review":
            if not isinstance(reviewer, str) or not reviewer.strip():
                errors.append(
                    f"{context}: a non-pending decision requires a "
                    "reviewer_reference"
                )
            if not is_valid_iso_timestamp(reviewed_at):
                errors.append(
                    f"{context}: a non-pending decision requires a valid "
                    "reviewed_at timestamp"
                )

        if not isinstance(record.get("verified_labels"), list):
            errors.append(f"{context}: verified_labels must be a list")
        if not isinstance(record.get("verified_object_count"), dict):
            errors.append(
                f"{context}: verified_object_count must be an object"
            )

        if decision == "approved":
            if record.get("approval_confirmation") is not True:
                errors.append(
                    f"{context}: approved entry requires explicit human "
                    "approval confirmation"
                )

        if entry_id in sequences:
            checks = record.get("sequence_checks")
            if decision == "approved":
                if not isinstance(checks, dict):
                    errors.append(
                        f"{context}: approved sequence requires "
                        "sequence_checks"
                    )
                else:
                    for key in (
                        "frame_order_verified",
                        "visible_frames_verified",
                        "classification_verified",
                    ):
                        if checks.get(key) is not True:
                            errors.append(
                                f"{context}: approved sequence requires "
                                f"{key} to be true"
                            )

        corrections = record.get("corrections", [])
        if not isinstance(corrections, list):
            errors.append(f"{context}: corrections must be a list")
            corrections = []
        history = record.get("history", [])
        if not isinstance(history, list):
            errors.append(f"{context}: history must be a list")
            history = []
        for correction in corrections:
            if not isinstance(correction, dict):
                errors.append(f"{context}: correction must be an object")
                continue
            if correction.get("status") not in VALID_CORRECTION_STATUSES:
                errors.append(
                    f"{context}: invalid correction status "
                    f"{correction.get('status')!r}"
                )
            if "original_expected_labels" not in correction:
                errors.append(
                    f"{context}: correction must preserve "
                    "original_expected_labels"
                )
            original_labels = correction.get("original_expected_labels")
            if not isinstance(original_labels, list):
                errors.append(
                    f"{context}: correction original_expected_labels must "
                    "be a list"
                )
            if not is_valid_iso_timestamp(correction.get("recorded_at")):
                errors.append(
                    f"{context}: correction requires a valid recorded_at"
                )
            if not isinstance(correction.get("reviewer_reference"), str) or (
                not correction["reviewer_reference"].strip()
            ):
                errors.append(
                    f"{context}: correction requires reviewer_reference"
                )
            preserved = any(
                isinstance(item, dict)
                and item.get("original_expected_labels")
                == original_labels
                and item.get("event")
                in ("correction_proposed", "correction_confirmed")
                for item in history
            )
            if not preserved:
                errors.append(
                    f"{context}: correction original labels must be "
                    "preserved in review history"
                )

    # Rejected, uncertain, needs-correction, and pending entries must never
    # enter the approved evaluation subset.
    subset = approved_evaluation_subset(manifest, records_doc)
    approved_ids = {
        entry["id"]
        for entry in subset["fixtures"] + subset["sequences"]
    }
    for entry_id, record in records.items():
        if entry_id not in expected_ids:
            continue
        if entry_id in approved_ids and record.get("decision") != "approved":
            errors.append(
                f"review record {entry_id!r}: non-approved entry in "
                "approved evaluation subset"
            )
        if record.get("decision") == "approved" and entry_id not in approved_ids:
            errors.append(
                f"review record {entry_id!r}: approved entry missing from "
                "approved evaluation subset"
            )
    return errors


def main() -> int:
    errors = validate()
    if errors:
        print(f"FAILED: {len(errors)} validation error(s)")
        for error in errors:
            print(f"- {error}")
        return 1
    records = json.loads(REVIEW_RECORDS_PATH.read_text())["records"]
    manifest = json.loads(MANIFEST_PATH.read_text())
    subset = approved_evaluation_subset(manifest, {"records": records})
    print("OK: review records validated")
    print(f"image fixtures: {len(manifest['fixtures'])}")
    print(f"sequences: {len(manifest['sequences'])}")
    print(
        "approved evaluation subset: "
        f"{len(subset['fixtures'])} fixtures, "
        f"{len(subset['sequences'])} sequences"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
