"""Generate the RT-7C.1 synthetic object-detection fixture additions.

These fixtures are synthetic composites built from AI-generated source
assets and the existing synthetic rt6c portrait. No real student data
is used. All generated fixtures remain pending human review.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parent.parent
FIXTURE_DIR = ROOT / "tests" / "fixtures" / "object_detection"
PERSON_BASE = ROOT / "tests" / "fixtures" / "rt6c" / "frontal_01.png"
NEUTRAL = (210, 210, 210)

SOURCES = {
    "cell phone": "src_phone.jpg",
    "book": "src_book.jpg",
    "remote": "src_remote.jpg",
    "scissors": "src_scissors.jpg",
    "knife": "src_knife.jpg",
    "handbag": "src_handbag.jpg",
    "backpack": "src_backpack.jpg",
    "teddy bear": "src_teddy.jpg",
}

RESOLUTIONS = {
    "640x480": (640, 480),
    "1024x1024": (1024, 1024),
}


def _source(label: str) -> Path:
    return FIXTURE_DIR / SOURCES[label]


def _object_crop(label: str) -> Image.Image:
    """Load a source image and softly blend its rectangular edges."""
    return Image.open(_source(label)).convert("RGB")


def _rounded_mask(size: tuple[int, int], radius: int = 18) -> Image.Image:
    mask = Image.new("L", size, 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle(
        (0, 0, size[0] - 1, size[1] - 1), radius=radius, fill=255
    )
    return mask.filter(ImageFilter.GaussianBlur(radius=5))


def _full_frame(label: str, size: tuple[int, int]) -> Image.Image:
    src = _object_crop(label)
    return ImageOps.fit(src, size, method=Image.LANCZOS)


def _neutral(size: tuple[int, int]) -> Image.Image:
    return Image.new("RGB", size, NEUTRAL)


def _paste_object(
    canvas: Image.Image,
    label: str,
    width_fraction: float,
    center_fraction: tuple[float, float],
    lighting: float = 1.0,
) -> Image.Image:
    """Paste a scaled, soft-edged source image on the canvas."""
    width = max(1, int(canvas.width * width_fraction))
    src = _object_crop(label)
    height = max(1, int(src.height * width / src.width))
    resized = src.resize((width, height), Image.LANCZOS)
    if lighting != 1.0:
        resized = ImageEnhance.Brightness(resized).enhance(lighting)
    cx = int(canvas.width * center_fraction[0])
    cy = int(canvas.height * center_fraction[1])
    x = cx - width // 2
    y = cy - height // 2
    mask = _rounded_mask((width, height))
    canvas.paste(resized, (x, y), mask)
    return canvas


def _apply_lighting(canvas: Image.Image, factor: float) -> Image.Image:
    return ImageEnhance.Brightness(canvas).enhance(factor)


def _covered_object(
    canvas: Image.Image,
    label: str,
    width_fraction: float,
    center_fraction: tuple[float, float],
    cover_fraction: float = 0.4,
) -> tuple[Image.Image, float]:
    """Cover the right side of the pasted object with a neutral card."""
    canvas = _paste_object(canvas, label, width_fraction, center_fraction)
    # Object bounding rectangle from the pasted drawing.
    src = _object_crop(label)
    width = max(1, int(canvas.width * width_fraction))
    height = max(1, int(src.height * width / src.width))
    cx = int(canvas.width * center_fraction[0])
    cy = int(canvas.height * center_fraction[1])
    x1 = cx - width // 2
    y1 = cy - height // 2
    x2 = x1 + width
    y2 = y1 + height
    cover_x = x1 + int(width * (1.0 - cover_fraction))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((cover_x, y1, x2, y2), fill=(235, 233, 229))
    return canvas, 1.0 - cover_fraction


def _save(canvas: Image.Image, name: str) -> None:
    canvas.save(FIXTURE_DIR / name, "PNG")


def generate_images() -> list[dict]:
    entries: list[dict] = []

    def add_fixture(
        fixture_id: str,
        file_name: str,
        size_key: str,
        label: str | None,
        generation_method: str,
        conditions: dict,
        limitations: str,
        negative: bool = False,
    ) -> None:
        if conditions.get("scene") == "person present" and label:
            expected_labels = ["person", label]
        elif label:
            expected_labels = [label]
        else:
            expected_labels = []
        expected_prohibited = [label] if label else []
        conditions = dict(conditions)
        conditions.setdefault(
            "scale",
            "full frame"
            if "-full-" in fixture_id
            else (
                "small (~20% of frame width)"
                if "-small-" in fixture_id
                else (
                    "large"
                    if "occluded" in fixture_id
                    else (
                        "small (~26% of frame width)"
                        if conditions.get("scene") == "person present"
                        else "medium (~30% of frame width)"
                    )
                )
            ),
        )
        counts = {}
        for text in expected_labels:
            counts[text] = counts.get(text, 0) + 1
        entries.append(
            {
                "id": fixture_id,
                "file": file_name,
                "dimensions": dict(
                    zip(("width", "height"), RESOLUTIONS[size_key])
                ),
                "generation_method": generation_method,
                "source_assets": (
                    []
                    if not label
                    else [SOURCES[label]]
                    + (
                        ["backend/tests/fixtures/rt6c/frontal_01.png"]
                        if conditions.get("scene") == "person present"
                        else []
                    )
                ),
                "expected_labels": expected_labels,
                "expected_prohibited_labels": expected_prohibited,
                "expected_counts": counts,
                "conditions": conditions,
                "limitations": limitations,
                "kind": "image",
                "negative": negative,
                "human_review_status": "pending_human_review",
            }
        )

    # --- Handbag full-frame and variants ---
    for size_key in ("640x480", "1024x1024"):
        size = RESOLUTIONS[size_key]
        _save(_full_frame("handbag", size), f"handbag_full_{size_key}.png")
        add_fixture(
            f"handbag-full-{size_key}",
            f"handbag_full_{size_key}.png",
            size_key,
            "handbag",
            "AI-generated handbag source resized to target resolution",
            {
                "scene": "neutral background",
                "position": "center",
                "lighting": "normal",
                "occlusion": "none",
            },
            "AI-generated image; detector recognition not guaranteed. "
            "Pending human review.",
        )

    for position, cx in (("left", 0.25), ("right", 0.75)):
        name = f"handbag_{position}_640x480.png"
        canvas = _neutral(RESOLUTIONS["640x480"])
        _save(
            _paste_object(canvas, "handbag", 0.30, (cx, 0.5)),
            name,
        )
        add_fixture(
            f"handbag-{position}-640x480",
            name,
            "640x480",
            "handbag",
            "AI-generated handbag resized and composited on neutral background",
            {
                "scene": "neutral background",
                "position": position,
                "lighting": "normal",
                "occlusion": "none",
            },
            "Off-center object; may be harder to detect. Pending human review.",
        )

    for lighting_name, factor in (("dim", 0.55), ("bright", 1.3)):
        name = f"handbag_{lighting_name}_640x480.png"
        canvas = _neutral(RESOLUTIONS["640x480"])
        canvas = _paste_object(canvas, "handbag", 0.30, (0.5, 0.5))
        _save(_apply_lighting(canvas, factor), name)
        add_fixture(
            f"handbag-{lighting_name}-640x480",
            name,
            "640x480",
            "handbag",
            f"AI-generated handbag composited then brightness x{factor}",
            {
                "scene": "neutral background",
                "position": "center",
                "lighting": lighting_name,
                "occlusion": "none",
            },
            f"{lighting_name.capitalize()} lighting; may reduce detection. "
            "Pending human review.",
        )

    # Handbag occlusion variants.
    name = "handbag_occluded_offframe_640x480.png"
    canvas = _neutral(RESOLUTIONS["640x480"])
    _save(
        _paste_object(canvas, "handbag", 0.45, (1.02, 0.98)),
        name,
    )
    add_fixture(
        "handbag-occluded-offframe-640x480",
        name,
        "640x480",
        "handbag",
        "AI-generated handbag scaled and placed partly outside the frame",
        {
            "scene": "neutral background",
            "position": "bottom-right, partially outside frame",
            "lighting": "normal",
            "occlusion": {
                "type": "partial_off_frame",
                "visible_portion": "upper-left portion of the handbag "
                "inside the bottom-right frame corner; roughly 50% visible",
                "visible_fraction": 0.5,
                "expected_label": "handbag",
            },
        },
        "Partially off-frame object; expected label remains handbag. "
        "Pending human review.",
    )

    name = "handbag_occluded_covered_640x480.png"
    canvas = _neutral(RESOLUTIONS["640x480"])
    canvas, visible = _covered_object(
        canvas, "handbag", 0.40, (0.5, 0.5), cover_fraction=0.4
    )
    _save(canvas, name)
    add_fixture(
        "handbag-occluded-covered-640x480",
        name,
        "640x480",
        "handbag",
        "AI-generated handbag composited then partially covered by a "
        "neutral card",
        {
            "scene": "neutral background",
            "position": "center",
            "lighting": "normal",
            "occlusion": {
                "type": "covered_by_neutral_rectangle",
                "visible_portion": "left ~60% of the handbag is visible; "
                "right ~40% is covered by a flat neutral card",
                "visible_fraction": visible,
                "expected_label": "handbag",
            },
        },
        "Partially covered object; expected label remains handbag. "
        "Pending human review.",
    )

    # --- Position variations for cell phone and scissors ---
    for label, slug in (("cell phone", "cell_phone"), ("scissors", "scissors")):
        for position, cx in (("left", 0.25), ("right", 0.75)):
            name = f"{slug}_{position}_640x480.png"
            canvas = _neutral(RESOLUTIONS["640x480"])
            _save(_paste_object(canvas, label, 0.30, (cx, 0.5)), name)
            add_fixture(
                f"{slug}-{position}-640x480",
                name,
                "640x480",
                label,
                "AI-generated source resized and composited on neutral "
                "background",
                {
                    "scene": "neutral background",
                    "position": position,
                    "lighting": "normal",
                    "occlusion": "none",
                },
                f"Off-center {label}; may be harder to detect. "
                "Pending human review.",
            )

    # --- Lighting variations for cell phone and scissors ---
    for label, slug in (("cell phone", "cell_phone"), ("scissors", "scissors")):
        for lighting_name, factor in (("dim", 0.55), ("bright", 1.3)):
            name = f"{slug}_{lighting_name}_640x480.png"
            canvas = _neutral(RESOLUTIONS["640x480"])
            canvas = _paste_object(canvas, label, 0.30, (0.5, 0.5))
            _save(_apply_lighting(canvas, factor), name)
            add_fixture(
                f"{slug}-{lighting_name}-640x480",
                name,
                "640x480",
                label,
                f"AI-generated source composited then brightness x{factor}",
                {
                    "scene": "neutral background",
                    "position": "center",
                    "lighting": lighting_name,
                    "occlusion": "none",
                },
                f"{lighting_name.capitalize()} lighting; may reduce detection. "
                "Pending human review.",
            )

    # --- Additional occlusion conditions ---
    name = "cell_phone_occluded_covered_640x480.png"
    canvas = _neutral(RESOLUTIONS["640x480"])
    canvas, visible = _covered_object(
        canvas, "cell phone", 0.30, (0.5, 0.5), cover_fraction=0.4
    )
    _save(canvas, name)
    add_fixture(
        "cell_phone-occluded-covered-640x480",
        name,
        "640x480",
        "cell phone",
        "AI-generated cell phone composited then partially covered by a "
        "neutral card",
        {
            "scene": "neutral background",
            "position": "center",
            "lighting": "normal",
            "occlusion": {
                "type": "covered_by_neutral_rectangle",
                "visible_portion": "left ~60% of the cell phone is visible; "
                "right ~40% is covered by a flat neutral card",
                "visible_fraction": visible,
                "expected_label": "cell phone",
            },
        },
        "Partially covered object; expected label remains cell phone. "
        "Pending human review.",
    )

    name = "scissors_occluded_offframe_640x480.png"
    canvas = _neutral(RESOLUTIONS["640x480"])
    _save(
        _paste_object(canvas, "scissors", 0.40, (1.02, 0.98)),
        name,
    )
    add_fixture(
        "scissors-occluded-offframe-640x480",
        name,
        "640x480",
        "scissors",
        "AI-generated scissors scaled and placed partly outside the frame",
        {
            "scene": "neutral background",
            "position": "bottom-right, partially outside frame",
            "lighting": "normal",
            "occlusion": {
                "type": "partial_off_frame",
                "visible_portion": "upper-left portion of the scissors "
                "inside the bottom-right frame corner; roughly 50% visible",
                "visible_fraction": 0.5,
                "expected_label": "scissors",
            },
        },
        "Partially off-frame object; expected label remains scissors. "
        "Pending human review.",
    )

    name = "scissors_occluded_covered_640x480.png"
    canvas = _neutral(RESOLUTIONS["640x480"])
    canvas, visible = _covered_object(
        canvas, "scissors", 0.30, (0.5, 0.5), cover_fraction=0.4
    )
    _save(canvas, name)
    add_fixture(
        "scissors-occluded-covered-640x480",
        name,
        "640x480",
        "scissors",
        "AI-generated scissors composited then partially covered by a "
        "neutral card",
        {
            "scene": "neutral background",
            "position": "center",
            "lighting": "normal",
            "occlusion": {
                "type": "covered_by_neutral_rectangle",
                "visible_portion": "left ~60% of the scissors is visible; "
                "right ~40% is covered by a flat neutral card",
                "visible_fraction": visible,
                "expected_label": "scissors",
            },
        },
        "Partially covered object; expected label remains scissors. "
        "Pending human review.",
    )

    # --- Person-present scenes with one prohibited object ---
    person_base = Image.open(PERSON_BASE).convert("RGB").resize(
        RESOLUTIONS["640x480"], Image.LANCZOS
    )
    for label in (
        "cell phone",
        "book",
        "remote",
        "scissors",
        "knife",
        "handbag",
        "backpack",
        "teddy bear",
    ):
        slug = label.replace(" ", "_")
        name = f"person_{slug}_640x480.png"
        canvas = person_base.copy()
        _paste_object(canvas, label, 0.26, (0.78, 0.78))
        _save(canvas, name)
        add_fixture(
            f"person-{slug}-640x480",
            name,
            "640x480",
            label,
            f"Existing synthetic rt6c frontal portrait with AI-generated "
            f"{label} composited at lower right",
            {
                "scene": "person present",
                "position": "lower-right foreground",
                "lighting": "normal",
                "occlusion": "none",
            },
            f"Person is present and not prohibited; expected prohibited "
            f"label is {label}. Person count may vary if the composited "
            "object hides part of the torso. Pending human review.",
        )

    # --- Additional small-scale variants ---
    for label in (
        "book",
        "remote",
        "knife",
        "handbag",
        "backpack",
        "teddy bear",
    ):
        slug = label.replace(" ", "_")
        resolutions = (
            ("640x480", "1024x1024")
            if label == "handbag"
            else ("640x480",)
        )
        for size_key in resolutions:
            size = RESOLUTIONS[size_key]
            name = f"{slug}_small_{size_key}.png"
            canvas = _neutral(size)
            _save(
                _paste_object(canvas, label, 0.20, (0.5, 0.5)),
                name,
            )
            add_fixture(
                f"{slug}-small-{size_key}",
                name,
                size_key,
                label,
                "AI-generated source resized to ~20% width and composited "
                "on neutral background",
                {
                    "scene": "neutral background",
                    "position": "center",
                    "lighting": "normal",
                    "occlusion": "none",
                    "scale": "small (~20% of frame width)",
                },
                f"Small {label}; may be missed by detector. "
                "Pending human review.",
            )

    # --- Additional multi-object combinations ---
    combos = (
        ("phone-handbag", ["cell phone", "handbag"]),
        ("book-remote", ["book", "remote"]),
        ("knife-teddy_bear", ["knife", "teddy bear"]),
        ("backpack-scissors", ["backpack", "scissors"]),
    )
    for combo_name, labels in combos:
        slug = combo_name.replace("-", "_")
        name = f"multi_object_{slug}_640x480.png"
        canvas = _neutral(RESOLUTIONS["640x480"])
        for index, label in enumerate(labels):
            cx = 0.30 if index == 0 else 0.70
            _paste_object(canvas, label, 0.26, (cx, 0.5))
        _save(canvas, name)
        entries.append(
            {
                "id": f"multi-object-{combo_name}-640x480",
                "file": name,
                "dimensions": {"width": 640, "height": 480},
                "generation_method": "Composite of two AI-generated prohibited "
                "objects on neutral background",
                "source_assets": [SOURCES[label] for label in labels],
                "expected_labels": list(labels),
                "expected_prohibited_labels": list(labels),
                "expected_counts": {label: 1 for label in labels},
                "conditions": {
                    "scene": "neutral background",
                    "scale": "medium (~26% of frame width each)",
                    "position": "two-object composite (left and right)",
                    "lighting": "normal",
                    "occlusion": "none",
                },
                "limitations": "Multiple prohibited objects; tests counting and "
                "event behavior. Pending human review.",
                "kind": "image",
                "negative": False,
                "human_review_status": "pending_human_review",
            }
        )

    return entries


def generate_sequences() -> list[dict]:
    entries: list[dict] = []
    specs = (
        (
            "seq-scissors-persistent",
            "scissors",
            [0, 1, 2, 3, 4],
            "Object visible in all 5 frames",
        ),
        (
            "seq-handbag-persistent",
            "handbag",
            [0, 1, 2, 3, 4],
            "Object visible in all 5 frames",
        ),
        (
            "seq-scissors-short-lived",
            "scissors",
            [1],
            "Object visible in frame 1 only (short-lived; skipped by "
            "every-2nd schedule)",
        ),
        (
            "seq-handbag-short-lived",
            "handbag",
            [1, 2],
            "Object visible in frames 1 and 2 only (short-lived, two frames)",
        ),
    )
    size = RESOLUTIONS["640x480"]
    for seq_id, label, visible_frames, description in specs:
        directory = f"sequences/{seq_id}"
        target = FIXTURE_DIR / directory
        target.mkdir(parents=True, exist_ok=True)
        for index in range(5):
            canvas = _neutral(size)
            if index in visible_frames:
                canvas = _paste_object(canvas, label, 0.30, (0.5, 0.5))
            canvas.save(target / f"frame_{index:03d}.png", "PNG")
        entries.append(
            {
                "id": seq_id,
                "directory": directory,
                "frames": 5,
                "frame_pattern": "frame_%03d.png",
                "resolution": "640x480",
                "dimensions": {"width": size[0], "height": size[1]},
                "object": label,
                "source_assets": [SOURCES[label]],
                "expected_prohibited_labels": [label],
                "visible_frames": visible_frames,
                "description": description,
                "conditions": {
                    "scene": "neutral background",
                    "scale": "medium (~30% of frame width)",
                    "position": "center",
                    "lighting": "normal",
                    "occlusion": "none",
                },
                "limitations": f"Uses AI-generated {label} image; detector "
                "recognition not guaranteed. Pending human review.",
                "human_review_status": "pending_human_review",
            }
        )

    return entries


def main() -> None:
    images = generate_images()
    sequences = generate_sequences()
    print(f"generated {len(images)} image fixtures")
    print(f"generated {len(sequences)} sequences")


if __name__ == "__main__":
    main()
