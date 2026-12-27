"""Local, non-production human-review gallery for RT-7C fixtures.

Run from the repository root or backend/:

    backend/.venv/bin/python backend/benchmarks/rt7c_review_server.py

Open the printed local URL in a browser. The server serves only the review
gallery, manifest metadata, fixture images, and the human-review records API.
It never runs object detection and never shows detector predictions.
"""

import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sys
from urllib.parse import unquote, urlparse

BENCHMARKS_DIR = Path(__file__).resolve().parent
if str(BENCHMARKS_DIR) not in sys.path:
    sys.path.insert(0, str(BENCHMARKS_DIR))

import rt7c_review_records as rr  # noqa: E402

GALLERY_HTML = BENCHMARKS_DIR / "rt7c_review_gallery.html"
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}


class ReviewHandler(BaseHTTPRequestHandler):
    server_version = "RT7CReview/1.0"

    def log_message(self, format, *args):  # noqa: A002
        print(
            f"[review] {self.address_string()} - {format % args}"
        )

    def _send_json(self, payload, status=200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, body: bytes, content_type: str, status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        parsed = urlparse(self.path)
        route = unquote(parsed.path)

        if route in ("/", "/index.html"):
            if not GALLERY_HTML.is_file():
                self._send_json({"error": "gallery HTML not found"}, 404)
                return
            self._send_bytes(
                GALLERY_HTML.read_bytes(),
                "text/html; charset=utf-8",
            )
            return

        if route == "/api/manifest":
            self._send_json(rr.load_manifest())
            return

        if route == "/api/reviews":
            manifest = rr.load_manifest()
            existing = (
                rr.load_records() if rr.REVIEW_RECORDS_PATH.is_file() else None
            )
            records = rr.ensure_review_records(manifest, existing)
            if existing is None or len(records["records"]) != len(
                existing.get("records", {})
            ):
                rr.save_records(records)
            self._send_json(records)
            return

        if route.startswith("/fixtures/"):
            relative = route[len("/fixtures/"):]
            candidate = (rr.FIXTURE_DIR / relative).resolve()
            try:
                candidate.relative_to(rr.FIXTURE_DIR.resolve())
            except ValueError:
                self._send_json({"error": "invalid fixture path"}, 400)
                return
            if (
                not candidate.is_file()
                or candidate.suffix.lower() not in IMAGE_SUFFIXES
            ):
                self._send_json({"error": "fixture image not found"}, 404)
                return
            content_type = (
                "image/png"
                if candidate.suffix.lower() == ".png"
                else "image/jpeg"
            )
            self._send_bytes(candidate.read_bytes(), content_type)
            return

        self._send_json({"error": "not found"}, 404)

    def do_POST(self):  # noqa: N802
        parsed = urlparse(self.path)
        route = unquote(parsed.path)
        if not route.startswith("/api/reviews/"):
            self._send_json({"error": "not found"}, 404)
            return
        entry_id = route[len("/api/reviews/"):].strip("/")
        if not entry_id:
            self._send_json({"error": "missing review id"}, 400)
            return

        length_header = self.headers.get("Content-Length", "0")
        try:
            length = int(length_header)
        except ValueError:
            self._send_json({"error": "invalid Content-Length"}, 400)
            return
        if length <= 0 or length > 1_000_000:
            self._send_json({"error": "invalid request body size"}, 400)
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._send_json({"error": "invalid JSON body"}, 400)
            return
        if not isinstance(payload, dict):
            self._send_json({"error": "JSON body must be an object"}, 400)
            return

        manifest = rr.load_manifest()
        existing = (
            rr.load_records() if rr.REVIEW_RECORDS_PATH.is_file() else None
        )
        records = rr.ensure_review_records(manifest, existing)
        try:
            updated = rr.apply_review_update(
                records, manifest, entry_id, payload
            )
        except ValueError as error:
            self._send_json({"error": str(error)}, 400)
            return
        rr.save_records(records)
        self._send_json({"record": updated})


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Serve the RT-7C human-review fixture gallery."
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    manifest = rr.load_manifest()
    existing = (
        rr.load_records() if rr.REVIEW_RECORDS_PATH.is_file() else None
    )
    records = rr.ensure_review_records(manifest, existing)
    if existing is None or len(records["records"]) != len(
        existing.get("records", {})
    ):
        rr.save_records(records)

    server = HTTPServer((args.host, args.port), ReviewHandler)
    print("RT-7C human-review gallery")
    print(f"Open: http://{args.host}:{args.port}/")
    print("Press Ctrl+C to stop. No detector predictions are shown.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped review gallery.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
