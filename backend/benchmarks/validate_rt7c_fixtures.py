"""Validate the RT-7C synthetic object-detection fixture manifest.

Checks manifest integrity, file availability, image dimensions, detector
label names, temporal sequence ordering, and negative fixture labels.
This script does not run object detection or model evaluation.
"""

import json
import re
from pathlib import Path

from PIL import Image

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent
FIXTURE_DIR = BACKEND_DIR / "tests" / "fixtures" / "object_detection"
MANIFEST_PATH = FIXTURE_DIR / "manifest.json"
MODEL_PATH = BACKEND_DIR / "models" / "efficientdet_lite0.tflite"

REQUIRED_PROHIBITED_LABELS = frozenset(
    {
        "cell phone",
        "book",
        "remote",
        "scissors",
        "knife",
        "handbag",
        "backpack",
        "teddy bear",
    }
)


def load_model_labels() -> set[str]:
    """Extract the embedded label list from the tflite model metadata."""
    data = MODEL_PATH.read_bytes()
    marker = b"labels.txt"
    first = -1
    start = 0
    while True:
        index = data.find(marker, start)
        if index == -1:
            break
        after = index + len(marker)
        if after < len(data) and 97 <= data[after] <= 122:
            first = after
            break
        start = after
    if first == -1:
        raise RuntimeError("model label list not found")
    chunk = data[first: first + 4096]
    end = chunk.find(marker)
    if end != -1:
        chunk = chunk[:end]
    labels = set()
    for raw in chunk.splitlines():
        line = raw.decode("utf-8", "ignore").strip()
        if not line or not re.fullmatch(r"[a-z][a-z0-9 ]*", line):
            continue
        labels.add(line)
    return labels


def _resolve_asset(asset: str) -> Path:
    candidate = FIXTURE_DIR / asset
    if candidate.exists():
        return candidate
    return REPO_DIR / asset


def _check_image(path: Path, expected_dimensions: dict | None) -> list[str]:
    errors = []
    if not path.is_file():
        return [f"missing file: {path}"]
    try:
        with Image.open(path) as image:
            image.verify()
        with Image.open(path) as image:
            size = image.size
    except Exception as error:  # noqa: BLE001 - report any open failure
        return [f"cannot open image {path}: {error}"]
    if expected_dimensions:
        expected = (
            int(expected_dimensions["width"]),
            int(expected_dimensions["height"]),
        )
        if size != expected:
            errors.append(
                f"{path}: dimensions {size} != manifest {expected}"
            )
    return errors


def validate(manifest_path: Path = MANIFEST_PATH) -> list[str]:
    errors: list[str] = []
    manifest = json.loads(manifest_path.read_text())
    valid_labels = load_model_labels()

    if manifest.get("human_review_status") != "pending_human_review":
        errors.append(
            "manifest human_review_status must be pending_human_review"
        )

    fixture_ids: list[str] = []
    file_names: list[str] = []
    sequence_ids: list[str] = []
    directories: list[str] = []
    covered_labels: set[str] = set()

    def check_label_set(context: str, labels: list) -> None:
        for label in labels:
            if label not in valid_labels:
                errors.append(
                    f"{context}: invalid detector label {label!r}"
                )

    for fixture in manifest.get("fixtures", []):
        fixture_id = fixture.get("id", "")
        file_name = fixture.get("file", "")
        context = f"fixture {fixture_id!r}"
        fixture_ids.append(fixture_id)
        file_names.append(file_name)
        if not fixture_id:
            errors.append(f"{context}: missing id")
        if not file_name:
            errors.append(f"{context}: missing file")

        expected_labels = fixture.get("expected_labels", [])
        expected_prohibited = fixture.get(
            "expected_prohibited_labels", []
        )
        expected_counts = fixture.get("expected_counts", {})
        check_label_set(context, expected_labels)
        check_label_set(context, expected_prohibited)
        check_label_set(context, list(expected_counts))

        for label in expected_prohibited:
            if label not in REQUIRED_PROHIBITED_LABELS:
                errors.append(
                    f"{context}: expected prohibited label {label!r} "
                    "is not an application prohibited label"
                )
        if not set(expected_prohibited).issubset(set(expected_labels)):
            errors.append(
                f"{context}: expected_prohibited_labels not in "
                "expected_labels"
            )
        for label, count in expected_counts.items():
            if not isinstance(count, int) or count < 1:
                errors.append(f"{context}: invalid count for {label!r}")
        for label in expected_labels:
            if label not in expected_counts:
                errors.append(
                    f"{context}: expected label {label!r} missing count"
                )

        is_negative = bool(fixture.get("negative")) or fixture_id.startswith(
            "empty-scene"
        ) or fixture_id.startswith("person-only")
        if is_negative:
            if expected_prohibited:
                errors.append(
                    f"{context}: negative fixture has prohibited labels"
                )
            if any(
                label in REQUIRED_PROHIBITED_LABELS
                for label in expected_labels
            ):
                errors.append(
                    f"{context}: negative fixture has prohibited "
                    "expected label"
                )
            if any(
                label in REQUIRED_PROHIBITED_LABELS
                for label in expected_counts
            ):
                errors.append(
                    f"{context}: negative fixture counts prohibited label"
                )

        for label in expected_prohibited:
            covered_labels.add(label)

        if fixture.get("human_review_status") != "pending_human_review":
            errors.append(
                f"{context}: human_review_status must be "
                "pending_human_review"
            )
        conditions = fixture.get("conditions")
        required_conditions = {
            "scene",
            "scale",
            "position",
            "lighting",
            "occlusion",
        }
        if not isinstance(conditions, dict) or not required_conditions.issubset(
            conditions
        ):
            errors.append(
                f"{context}: conditions must include "
                f"{sorted(required_conditions)}"
            )
        elif isinstance(conditions.get("occlusion"), dict):
            occlusion = conditions["occlusion"]
            for key in (
                "type",
                "visible_portion",
                "visible_fraction",
                "expected_label",
            ):
                if key not in occlusion:
                    errors.append(
                        f"{context}: occlusion metadata missing {key!r}"
                    )

        errors.extend(
            _check_image(
                FIXTURE_DIR / file_name, fixture.get("dimensions")
            )
        )
        for asset in fixture.get("source_assets", []):
            asset_path = _resolve_asset(asset)
            if not asset_path.is_file():
                errors.append(f"{context}: missing source asset {asset}")
                continue
            try:
                with Image.open(asset_path) as image:
                    image.verify()
            except Exception as error:  # noqa: BLE001
                errors.append(
                    f"{context}: source asset {asset} cannot open: {error}"
                )

    for seq in manifest.get("sequences", []):
        seq_id = seq.get("id", "")
        directory = seq.get("directory", "")
        context = f"sequence {seq_id!r}"
        sequence_ids.append(seq_id)
        directories.append(directory)
        if not seq_id:
            errors.append(f"{context}: missing id")
        if not directory:
            errors.append(f"{context}: missing directory")
        if not re.fullmatch(r"[a-z0-9_-]+", seq_id):
            errors.append(f"{context}: invalid sequence id format")

        frame_count = seq.get("frames")
        if not isinstance(frame_count, int) or frame_count < 1:
            errors.append(f"{context}: invalid frame count")
            frame_count = 0
        visible_frames = seq.get("visible_frames", [])
        if (
            not isinstance(visible_frames, list)
            or any(
                not isinstance(v, int) or v < 0 or v >= frame_count
                for v in visible_frames
            )
            or visible_frames != sorted(set(visible_frames))
        ):
            errors.append(f"{context}: invalid visible_frames")
        check_label_set(context, seq.get("expected_prohibited_labels", []))

        if seq.get("human_review_status") != "pending_human_review":
            errors.append(
                f"{context}: human_review_status must be "
                "pending_human_review"
            )
        seq_conditions = seq.get("conditions")
        if not isinstance(seq_conditions, dict) or not {
            "scene",
            "scale",
            "position",
            "lighting",
            "occlusion",
        }.issubset(seq_conditions):
            errors.append(
                f"{context}: conditions must include scene, scale, "
                "position, lighting, and occlusion"
            )

        pattern = seq.get("frame_pattern", "frame_%03d.png")
        frame_dir = FIXTURE_DIR / directory
        expected_names = [pattern % i for i in range(frame_count)]
        actual_names = (
            sorted(p.name for p in frame_dir.glob("frame_*.png"))
            if frame_dir.is_dir()
            else []
        )
        if actual_names != expected_names:
            errors.append(
                f"{context}: frame ordering/names mismatch: "
                f"{actual_names} != {expected_names}"
            )
        dimensions = seq.get("dimensions") or {}
        if not dimensions and isinstance(seq.get("resolution"), str):
            width, height = seq["resolution"].lower().split("x")
            dimensions = {"width": int(width), "height": int(height)}
        for name in expected_names:
            errors.extend(
                _check_image(frame_dir / name, dimensions or None)
            )
        for asset in seq.get("source_assets", []):
            asset_path = _resolve_asset(asset)
            if not asset_path.is_file():
                errors.append(f"{context}: missing source asset {asset}")

        for label in seq.get("expected_prohibited_labels", []):
            covered_labels.add(label)

    if len(fixture_ids) != len(set(fixture_ids)):
        duplicates = sorted(
            {i for i in fixture_ids if fixture_ids.count(i) > 1}
        )
        errors.append(f"duplicate fixture ids: {duplicates}")
    if len(file_names) != len(set(file_names)):
        duplicates = sorted(
            {f for f in file_names if file_names.count(f) > 1}
        )
        errors.append(f"duplicate fixture filenames: {duplicates}")
    if len(sequence_ids) != len(set(sequence_ids)):
        errors.append("duplicate sequence ids")
    if len(directories) != len(set(directories)):
        errors.append("duplicate sequence directories")

    for label in sorted(REQUIRED_PROHIBITED_LABELS):
        if label not in covered_labels:
            errors.append(
                f"missing fixture for required prohibited label {label!r}"
            )

    return errors


def main() -> int:
    errors = validate()
    if errors:
        print(f"FAILED: {len(errors)} validation error(s)")
        for error in errors:
            print(f"- {error}")
        return 1
    manifest = json.loads(MANIFEST_PATH.read_text())
    print("OK: fixture manifest validated")
    print(f"fixtures: {len(manifest['fixtures'])}")
    print(f"sequences: {len(manifest['sequences'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
