"""Monitoring report generation (HTML and PDF).

The report is built from stored monitoring events, the monitoring
session, and supervisor reviews. It contains:

- a violations summary by event type,
- an activity timeline (event times across the session),
- an activity heatmap (event types by time bucket),
- the event list with timestamps.

No new dependencies are used. The PDF is drawn with Pillow, which is
already required for frame validation.
"""

import html
import io
from collections import Counter
from datetime import datetime, timezone

EVENT_TYPE_ORDER = [
    "NO_FACE_DETECTED",
    "MULTIPLE_FACES",
    "HEAD_ORIENTATION_CHANGE",
    "EYE_MOVEMENT",
    "MOUTH_MOVEMENT",
    "PROHIBITED_OBJECT",
    "VOICE_DETECTED",
]

EVENT_LABELS = {
    "NO_FACE_DETECTED": "No face detected",
    "MULTIPLE_FACES": "Multiple faces",
    "HEAD_ORIENTATION_CHANGE": "Head orientation change",
    "EYE_MOVEMENT": "Eye movement",
    "MOUTH_MOVEMENT": "Mouth movement",
    "PROHIBITED_OBJECT": "Prohibited object",
    "VOICE_DETECTED": "Voice / whispering",
}

EVENT_COLORS = {
    "NO_FACE_DETECTED": "#ef4444",
    "MULTIPLE_FACES": "#dc2626",
    "HEAD_ORIENTATION_CHANGE": "#f97316",
    "EYE_MOVEMENT": "#eab308",
    "MOUTH_MOVEMENT": "#8b5cf6",
    "PROHIBITED_OBJECT": "#be123c",
    "VOICE_DETECTED": "#0ea5e9",
}

HEATMAP_BUCKETS = 12


def _utc(value):
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _fmt(value):
    value = _utc(value)
    if value is None:
        return "—"
    return value.strftime("%Y-%m-%d %H:%M:%S UTC")


def _event_label(event_type):
    return EVENT_LABELS.get(event_type, event_type)


def _event_color(event_type):
    return EVENT_COLORS.get(event_type, "#64748b")


def build_report_data(
    monitoring_session,
    events,
    reviews=None,
    participant=None,
    student_name=None,
    generated_at=None,
):
    """Build the plain data used by both report renderers."""
    generated = _utc(generated_at) or datetime.now(timezone.utc)
    events = sorted(
        list(events or []),
        key=lambda item: _utc(item.occurred_at) or generated,
    )
    reviews = list(reviews or [])

    counts = Counter(event.event_type for event in events)
    present_types = [
        name
        for name in EVENT_TYPE_ORDER
        if counts.get(name)
    ] + sorted(
        name
        for name in counts
        if name not in EVENT_TYPE_ORDER
    )

    occurred = [_utc(event.occurred_at) for event in events if event.occurred_at]
    started = _utc(getattr(monitoring_session, "started_at", None))
    ended = _utc(getattr(monitoring_session, "ended_at", None))
    created = _utc(getattr(monitoring_session, "created_at", None))
    start_time = started or (occurred[0] if occurred else created) or generated
    end_time = ended or (occurred[-1] if occurred else None)
    if end_time is None or end_time < start_time:
        end_time = max([generated, start_time])
    span_seconds = max(1.0, (end_time - start_time).total_seconds())

    timeline = []
    for event in events:
        occurred_at = _utc(event.occurred_at) or start_time
        offset = (occurred_at - start_time).total_seconds()
        offset = max(0.0, min(span_seconds, offset))
        timeline.append(
            {
                "event_type": event.event_type,
                "label": _event_label(event.event_type),
                "occurred_at": occurred_at,
                "offset_seconds": offset,
                "offset_ratio": offset / span_seconds,
                "description": event.description,
            }
        )

    # Heatmap rows: event type; columns: equal time buckets.
    bucket_seconds = span_seconds / HEATMAP_BUCKETS
    heatmap = {}
    for name in present_types:
        heatmap[name] = [0] * HEATMAP_BUCKETS
    for entry in timeline:
        bucket = int(entry["offset_seconds"] / bucket_seconds)
        bucket = max(0, min(HEATMAP_BUCKETS - 1, bucket))
        heatmap[entry["event_type"]][bucket] += 1

    buckets = []
    for index in range(HEATMAP_BUCKETS):
        bucket_start = start_time.timestamp() + index * bucket_seconds
        buckets.append(
            datetime.fromtimestamp(bucket_start, tz=timezone.utc)
            .strftime("%H:%M:%S")
        )

    return {
        "title": "AI Exam Monitoring Report",
        "generated_at": generated,
        "session": {
            "id": getattr(monitoring_session, "id", ""),
            "status": getattr(monitoring_session, "status", ""),
            "calibration_status": getattr(
                monitoring_session, "calibration_status", ""
            ),
            "started_at": started,
            "ended_at": ended,
        },
        "participant": {
            "id": getattr(participant, "id", None),
            "student_id": getattr(participant, "student_id", None),
            "student_name": student_name,
        },
        "events": [
            {
                "id": event.id,
                "event_type": event.event_type,
                "label": _event_label(event.event_type),
                "description": event.description,
                "confidence": event.confidence,
                "face_count": event.face_count,
                "occurred_at": _utc(event.occurred_at),
            }
            for event in events
        ],
        "violations": [
            {
                "event_type": name,
                "label": _event_label(name),
                "count": counts[name],
                "color": _event_color(name),
            }
            for name in present_types
        ],
        "total_events": len(events),
        "timeline": timeline,
        "timeline_span_seconds": span_seconds,
        "heatmap": {
            "rows": present_types,
            "labels": {name: _event_label(name) for name in present_types},
            "colors": {name: _event_color(name) for name in present_types},
            "values": heatmap,
            "buckets": buckets,
            "max": max(
                [1]
                + [value for row in heatmap.values() for value in row]
            ),
        },
        "reviews": [
            {
                "decision": review.decision,
                "notes": review.notes,
                "created_at": _utc(review.created_at),
                "monitoring_event_id": review.monitoring_event_id,
            }
            for review in reviews
        ],
    }


def _timeline_svg(data, width=900, row_height=34):
    timeline = data["timeline"]
    rows = data["violations"]
    height = max(90, 60 + len(rows) * row_height + 30)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" height="{height}" role="img" '
        'aria-label="Activity timeline">',
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="#f8fafc"/>',
    ]
    left = 190
    right = width - 20
    axis_y = height - 24
    parts.append(
        f'<line x1="{left}" y1="{axis_y}" x2="{right}" y2="{axis_y}" '
        'stroke="#94a3b8" stroke-width="1"/>'
    )
    for tick in range(5):
        x = left + (right - left) * tick / 4
        parts.append(
            f'<line x1="{x:.1f}" y1="14" x2="{x:.1f}" y2="{axis_y}" '
            'stroke="#e2e8f0" stroke-width="1"/>'
        )
        seconds = data["timeline_span_seconds"] * tick / 4
        parts.append(
            f'<text x="{x:.1f}" y="{axis_y + 16}" font-size="11" '
            f'fill="#475569" text-anchor="middle">{seconds:.0f}s</text>'
        )
    for index, row in enumerate(rows):
        y = 24 + index * row_height
        color = row["color"]
        parts.append(
            f'<text x="8" y="{y + 5}" font-size="12" fill="#0f172a">'
            f'{html.escape(row["label"])}</text>'
        )
        parts.append(
            f'<line x1="{left}" y1="{y}" x2="{right}" y2="{y}" '
            'stroke="#e2e8f0" stroke-width="1"/>'
        )
        for entry in timeline:
            if entry["event_type"] != row["event_type"]:
                continue
            x = left + (right - left) * entry["offset_ratio"]
            parts.append(
                f'<circle cx="{x:.1f}" cy="{y}" r="5" fill="{color}">'
                f'<title>{html.escape(entry["label"])} at '
                f'{_fmt(entry["occurred_at"])}</title></circle>'
            )
    if not rows:
        parts.append(
            f'<text x="{left}" y="42" font-size="13" fill="#475569">'
            'No events were recorded in this session.</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def _heatmap_html(data):
    heatmap = data["heatmap"]
    rows = heatmap["rows"]
    if not rows:
        return "<p>No events were recorded, so no heatmap is available.</p>"
    maximum = heatmap["max"]
    head = "".join(
        f"<th>{html.escape(bucket)}</th>" for bucket in heatmap["buckets"]
    )
    body = []
    for name in rows:
        cells = []
        for value in heatmap["values"][name]:
            ratio = value / maximum if maximum else 0
            opacity = 0.08 + 0.87 * ratio if value else 0.04
            cells.append(
                f'<td style="background:{heatmap["colors"][name]};'
                f'opacity:{opacity:.2f};color:#fff;text-align:center">'
                f'{value if value else ""}</td>'
            )
        body.append(
            f"<tr><th>{html.escape(heatmap['labels'][name])}</th>"
            + "".join(cells)
            + "</tr>"
        )
    return (
        '<table class="heatmap"><thead><tr><th>Event type</th>'
        + head
        + "</tr></thead><tbody>"
        + "".join(body)
        + "</tbody></table>"
    )


def render_report_html(data):
    """Return a standalone HTML report."""
    session = data["session"]
    participant = data["participant"]
    violations_rows = "".join(
        f"<tr><td><span class='dot' style='background:{row['color']}'></span>"
        f"{html.escape(row['label'])}</td>"
        f"<td class='num'>{row['count']}</td></tr>"
        for row in data["violations"]
    ) or "<tr><td colspan='2'>No events recorded.</td></tr>"

    event_rows_list = []
    for event in data["events"]:
        confidence = (
            ""
            if event["confidence"] is None
            else format(event["confidence"], ".2f")
        )
        faces = (
            ""
            if event["face_count"] is None
            else str(event["face_count"])
        )
        event_rows_list.append(
            "<tr>"
            f"<td>{html.escape(_fmt(event['occurred_at']))}</td>"
            f"<td>{html.escape(event['label'])}</td>"
            f"<td>{html.escape(event['description'])}</td>"
            f"<td class='num'>{confidence}</td>"
            f"<td class='num'>{faces}</td>"
            "</tr>"
        )
    event_rows = "".join(event_rows_list) or (
        "<tr><td colspan='5'>No events recorded.</td></tr>"
    )

    review_rows = "".join(
        "<tr>"
        f"<td>{html.escape(_fmt(review['created_at']))}</td>"
        f"<td>{html.escape(str(review['decision']))}</td>"
        f"<td>{html.escape(review['notes'] or '')}</td>"
        "</tr>"
        for review in data["reviews"]
    )

    student = participant.get("student_name") or participant.get("student_id") or "—"
    reviews_section = ""
    if data["reviews"]:
        reviews_section = (
            "<h2>Supervisor reviews</h2><table><thead><tr><th>Time</th>"
            "<th>Decision</th><th>Notes</th></tr></thead><tbody>"
            + review_rows
            + "</tbody></table>"
        )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(data['title'])} — {html.escape(session['id'])}</title>
<style>
  body {{ font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
         color: #0f172a; margin: 0; padding: 32px; background: #f8fafc; }}
  main {{ max-width: 1000px; margin: 0 auto; background: #fff; padding: 32px;
          border: 1px solid #e2e8f0; border-radius: 12px; }}
  h1 {{ margin: 0 0 4px; font-size: 24px; }}
  h2 {{ margin: 28px 0 10px; font-size: 16px; }}
  p.meta {{ color: #475569; font-size: 13px; margin: 4px 0; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
           gap: 10px 24px; margin: 18px 0; font-size: 13px; }}
  .grid div span {{ display: block; color: #64748b; font-size: 11px;
                    text-transform: uppercase; letter-spacing: .04em; }}
  .summary {{ display: flex; gap: 12px; flex-wrap: wrap; margin: 16px 0; }}
  .card {{ border: 1px solid #e2e8f0; border-radius: 10px; padding: 12px 16px;
           min-width: 120px; }}
  .card strong {{ display: block; font-size: 24px; }}
  .card span {{ font-size: 12px; color: #475569; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ border-bottom: 1px solid #e2e8f0; padding: 7px 8px;
            text-align: left; vertical-align: top; }}
  thead th {{ background: #f1f5f9; font-size: 12px; }}
  td.num, th.num {{ text-align: right; }}
  .dot {{ display: inline-block; width: 9px; height: 9px; border-radius: 50%;
          margin-right: 7px; }}
  .heatmap td, .heatmap th {{ text-align: center; padding: 6px 4px; }}
  .heatmap th:first-child {{ text-align: left; }}
  .note {{ margin-top: 28px; padding-top: 12px; border-top: 1px solid #e2e8f0;
           font-size: 12px; color: #64748b; }}
</style>
</head>
<body>
<main>
  <h1>{html.escape(data['title'])}</h1>
  <p class="meta">Generated {_fmt(data['generated_at'])}</p>
  <div class="grid">
    <div><span>Monitoring session</span>{html.escape(str(session['id']))}</div>
    <div><span>Student</span>{html.escape(str(student))}</div>
    <div><span>Status</span>{html.escape(str(session['status']))}</div>
    <div><span>Camera check</span>{html.escape(str(session['calibration_status']))}</div>
    <div><span>Started</span>{_fmt(session['started_at'])}</div>
    <div><span>Ended</span>{_fmt(session['ended_at'])}</div>
  </div>
  <div class="summary">
    <div class="card"><strong>{data['total_events']}</strong><span>Total events</span></div>
    <div class="card"><strong>{len(data['violations'])}</strong><span>Event types seen</span></div>
    <div class="card"><strong>{len(data['reviews'])}</strong><span>Supervisor reviews</span></div>
  </div>
  <h2>Violations summary</h2>
  <table><thead><tr><th>Event type</th><th class="num">Count</th></tr></thead>
  <tbody>{violations_rows}</tbody></table>
  <h2>Activity timeline</h2>
  {_timeline_svg(data)}
  <h2>Activity heatmap</h2>
  <p class="meta">Event counts by event type and time bucket.</p>
  {_heatmap_html(data)}
  <h2>Events</h2>
  <table><thead><tr><th>Time (UTC)</th><th>Type</th><th>Description</th>
  <th class="num">Confidence</th><th class="num">Faces</th></tr></thead>
  <tbody>{event_rows}</tbody></table>
  {reviews_section}
  <p class="note">Automated observations are not proof of misconduct.
  Supervisor review is a separate human process.</p>
</main>
</body>
</html>"""


# -- PDF rendering with Pillow -------------------------------------------

def _hex_to_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def _font(size):
    from PIL import ImageFont

    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # older Pillow
        return ImageFont.load_default()


def _pdf_color(value):
    return _hex_to_rgb(value)


def _wrap(draw, text, font, max_width):
    words = str(text).split()
    if not words:
        return [""]
    lines = []
    current = words[0]
    for word in words[1:]:
        candidate = current + " " + word
        if draw.textlength(candidate, font=font) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _draw_text(draw, xy, text, font, fill=(15, 23, 42), max_width=None):
    if max_width is None:
        draw.text(xy, str(text), font=font, fill=fill)
        return xy[1] + font.size + 6
    lines = _wrap(draw, text, font, max_width)
    y = xy[1]
    for line in lines:
        draw.text((xy[0], y), line, font=font, fill=fill)
        y += font.size + 6
    return y


def render_report_pdf(data):
    """Return PDF bytes drawn with Pillow (A4, 150 dpi)."""
    from PIL import Image, ImageDraw

    width, height = 1240, 1754
    margin = 70
    ink = (15, 23, 42)
    muted = (100, 116, 139)
    border = (226, 232, 240)
    title_font = _font(38)
    heading_font = _font(26)
    body_font = _font(20)
    small_font = _font(17)

    pages = []

    def new_page():
        image = Image.new("RGB", (width, height), (255, 255, 255))
        draw = ImageDraw.Draw(image)
        draw.rectangle(
            [0, 0, width, 14], fill=(30, 64, 175)
        )
        return image, draw

    def footer(draw, page_number):
        draw.line(
            [(margin, height - 58), (width - margin, height - 58)],
            fill=border,
            width=2,
        )
        draw.text(
            (margin, height - 46),
            "Automated observations are not proof of misconduct. "
            "Supervisor review is a separate human process.",
            font=small_font,
            fill=muted,
        )
        draw.text(
            (width - margin - 80, height - 46),
            f"Page {page_number}",
            font=small_font,
            fill=muted,
        )

    # Page 1: title, metadata, summary, violations.
    image, draw = new_page()
    y = margin
    y = _draw_text(draw, (margin, y), data["title"], title_font)
    y = _draw_text(
        draw,
        (margin, y),
        f"Generated {_fmt(data['generated_at'])}",
        small_font,
        muted,
    )
    y += 18
    session = data["session"]
    participant = data["participant"]
    student = participant.get("student_name") or participant.get("student_id") or "—"
    meta = [
        ("Monitoring session", str(session["id"])),
        ("Student", str(student)),
        ("Status", str(session["status"])),
        ("Camera check", str(session["calibration_status"])),
        ("Started", _fmt(session["started_at"])),
        ("Ended", _fmt(session["ended_at"])),
        ("Total events", str(data["total_events"])),
    ]
    for label, value in meta:
        y = _draw_text(draw, (margin, y), f"{label}: {value}", body_font)
        y += 4
    y += 18
    y = _draw_text(draw, (margin, y), "Violations summary", heading_font)
    y += 8
    draw.line([(margin, y), (width - margin, y)], fill=border, width=2)
    y += 14
    if data["violations"]:
        for row in data["violations"]:
            draw.ellipse(
                [margin, y + 4, margin + 16, y + 20],
                fill=_hex_to_rgb(row["color"]),
            )
            _draw_text(draw, (margin + 30, y), row["label"], body_font)
            draw.text(
                (width - margin - 70, y),
                str(row["count"]),
                font=body_font,
                fill=ink,
            )
            y += 34
    else:
        y = _draw_text(draw, (margin, y), "No events recorded.", body_font, muted)
    footer(draw, 1)
    pages.append(image)

    # Page 2: timeline and heatmap.
    image, draw = new_page()
    y = margin
    y = _draw_text(draw, (margin, y), "Activity timeline", heading_font)
    y += 10
    timeline = data["timeline"]
    rows = data["violations"]
    left = margin + 230
    right = width - margin
    axis_y = y + 40 + max(1, len(rows)) * 52
    draw.line([(left, axis_y), (right, axis_y)], fill=muted, width=2)
    for tick in range(5):
        x = left + (right - left) * tick / 4
        draw.line([(x, y), (x, axis_y)], fill=border, width=1)
        seconds = data["timeline_span_seconds"] * tick / 4
        draw.text(
            (x - 28, axis_y + 8),
            f"{seconds:.0f}s",
            font=small_font,
            fill=muted,
        )
    for index, row in enumerate(rows):
        row_y = y + 30 + index * 52
        _draw_text(draw, (margin, row_y - 12), row["label"], small_font)
        draw.line([(left, row_y), (right, row_y)], fill=border, width=1)
        color = _hex_to_rgb(row["color"])
        for entry in timeline:
            if entry["event_type"] != row["event_type"]:
                continue
            x = left + (right - left) * entry["offset_ratio"]
            draw.ellipse([x - 7, row_y - 7, x + 7, row_y + 7], fill=color)
    if not rows:
        draw.text(
            (left, y + 10),
            "No events were recorded in this session.",
            font=body_font,
            fill=muted,
        )
    y = axis_y + 70

    y = _draw_text(draw, (margin, y), "Activity heatmap", heading_font)
    y += 6
    y = _draw_text(
        draw,
        (margin, y),
        "Event counts by event type and time bucket.",
        small_font,
        muted,
    )
    y += 14
    heatmap = data["heatmap"]
    if heatmap["rows"]:
        label_width = 250
        cell_width = (width - 2 * margin - label_width) / len(
            heatmap["buckets"]
        )
        cell_height = 44
        for column, bucket in enumerate(heatmap["buckets"]):
            x = margin + label_width + column * cell_width
            draw.text(
                (x + 4, y),
                bucket,
                font=small_font,
                fill=muted,
            )
        y += 28
        maximum = heatmap["max"]
        for row_name in heatmap["rows"]:
            _draw_text(
                draw,
                (margin, y + 8),
                heatmap["labels"][row_name],
                small_font,
            )
            base = _hex_to_rgb(heatmap["colors"][row_name])
            for column, value in enumerate(
                heatmap["values"][row_name]
            ):
                x = margin + label_width + column * cell_width
                if value:
                    ratio = value / maximum if maximum else 0
                    color = tuple(
                        int(255 * (1 - ratio) + channel * ratio)
                        for channel in base
                    )
                    draw.rectangle(
                        [x + 2, y + 2, x + cell_width - 2, y + cell_height - 2],
                        fill=color,
                    )
                    draw.text(
                        (x + cell_width / 2 - 6, y + 9),
                        str(value),
                        font=small_font,
                        fill=(255, 255, 255) if ratio > 0.35 else ink,
                    )
                else:
                    draw.rectangle(
                        [x + 2, y + 2, x + cell_width - 2, y + cell_height - 2],
                        outline=border,
                        width=1,
                    )
            y += cell_height + 6
    else:
        y = _draw_text(
            draw, (margin, y), "No events recorded, so no heatmap is available.",
            body_font, muted,
        )
    footer(draw, 2)
    pages.append(image)

    # Event list pages.
    events = data["events"]
    rows_per_page = 34
    chunks = (
        [events[i:i + rows_per_page] for i in range(0, len(events), rows_per_page)]
        if events
        else [[]]
    )
    for page_index, chunk in enumerate(chunks, start=3):
        image, draw = new_page()
        y = margin
        y = _draw_text(draw, (margin, y), "Event list", heading_font)
        y += 12
        draw.line([(margin, y), (width - margin, y)], fill=border, width=2)
        y += 12
        if not chunk:
            y = _draw_text(draw, (margin, y), "No events recorded.", body_font, muted)
        for event in chunk:
            confidence = (
                "" if event["confidence"] is None
                else f" · confidence {event['confidence']:.2f}"
            )
            faces = (
                "" if event["face_count"] is None
                else f" · faces {event['face_count']}"
            )
            heading = (
                f"{_fmt(event['occurred_at'])} · {event['label']}"
                f"{confidence}{faces}"
            )
            y = _draw_text(draw, (margin, y), heading, small_font, ink)
            y = _draw_text(
                draw,
                (margin + 20, y),
                event["description"],
                small_font,
                muted,
                max_width=width - 2 * margin - 20,
            )
            y += 6
        footer(draw, page_index)
        pages.append(image)

    buffer = io.BytesIO()
    pages[0].save(
        buffer,
        format="PDF",
        save_all=True,
        append_images=pages[1:],
        resolution=150.0,
    )
    return buffer.getvalue()
