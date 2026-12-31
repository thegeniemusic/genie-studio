#!/usr/bin/env python3
"""
The Genie — Local Photo Organizer & Archiver HTTP Server (127.0.0.1:8791).
Serves the interactive drag-and-drop checkbox HTML gallery and stays live-synced
with the `photo-organizer` MCP server via shared atomic state.json.
"""
from __future__ import annotations

import json
import mimetypes
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import store  # noqa: E402

HOST = os.environ.get("PHOTO_ORGANIZER_HOST", "127.0.0.1")
PORT = int(os.environ.get("PHOTO_ORGANIZER_PORT", "8791"))
HTML_PATH = HERE / "index.html"


class GalleryHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Quiet clean logging
        pass

    def _send_json(self, payload: dict, status: int = 200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            html = HTML_PATH.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(html)
            return

        if path == "/api/state":
            state = store.load_state()
            self._send_json(state)
            return

        if path.startswith("/thumb/"):
            pid = path.split("/thumb/", 1)[1].split("?")[0]
            if not pid.isalnum():
                self.send_error(400)
                return
            tpath = store.THUMBS_DIR / f"{pid}.jpg"
            if not tpath.exists():
                self.send_error(404)
                return
            data = tpath.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "public, max-age=3600")
            self.end_headers()
            self.wfile.write(data)
            return

        if path.startswith("/full/"):
            pid = path.split("/full/", 1)[1].split("?")[0]
            state = store.load_state()
            for p in state["photos"]:
                if p["id"] == pid:
                    fp = Path(p.get("archived_path") or p["stored_path"])
                    # For RAW/DNG, stream the full-res embedded camera JPEG preview directly (rotated if needed!)
                    if fp.suffix.lower() in store.RAW_EXTS and fp.exists():
                        emb = store.extract_raw_embedded_jpeg(fp)
                        if emb:
                            rot = int(p.get("rotation", 0)) % 360
                            if rot in (90, 180, 270):
                                import tempfile, subprocess
                                with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
                                    tf.write(emb)
                                    tname = tf.name
                                try:
                                    subprocess.run(["sips", "-r", str(rot), tname], capture_output=True, timeout=15, check=True)
                                    emb = Path(tname).read_bytes()
                                finally:
                                    try:
                                        os.remove(tname)
                                    except OSError:
                                        pass
                            self.send_response(200)
                            self.send_header("Content-Type", "image/jpeg")
                            self.send_header("Content-Length", str(len(emb)))
                            self.send_header("Cache-Control", "no-store")
                            self.end_headers()
                            self.wfile.write(emb)
                            return
                        fp = Path(p["thumb_path"])
                    # If HEIC/TIFF, serve JPEG thumbnail for browser compatibility
                    elif fp.suffix.lower() in (".heic", ".heif", ".tif", ".tiff"):
                        fp = Path(p["thumb_path"])
                    if not fp.exists():
                        self.send_error(404)
                        return
                    ctype = mimetypes.guess_type(str(fp))[0] or "application/octet-stream"
                    data = fp.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
            self.send_error(404)
            return

        self.send_error(404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            if path == "/api/upload":
                # Raw single-file upload via X-Filename header (fast, avoids multipart issues on Python 3.13+)
                from urllib.parse import unquote
                fname = unquote(self.headers.get("X-Filename", "photo.jpg"))
                src_path = unquote(self.headers.get("X-Source-Path", ""))
                folder_tag = unquote(self.headers.get("X-Folder-Tag", "")).strip()
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0:
                    self._send_json({"error": "Empty upload"}, 400)
                    return
                data = self.rfile.read(length)
                tags = [folder_tag] if folder_tag else None
                res = store.add_photo_bytes(fname, data, source_path=src_path, tags=tags)
                self._send_json({"ok": True, **res})
                return

            if path == "/api/toggle":
                body = self._read_json()
                pid = body.get("id")
                checked = body.get("checked")
                res = store.update_photo_meta(
                    pid,
                    checked=checked,
                    tags=body.get("tags"),
                    note=body.get("note"),
                    album=body.get("album"),
                )
                self._send_json({"ok": True, **res})
                return

            if path == "/api/select-batch":
                body = self._read_json()
                res = store.set_selection(
                    photo_ids=body.get("ids"),
                    checked=bool(body.get("checked", True)),
                    apply_all=bool(body.get("all", False)),
                )
                self._send_json({"ok": True, **res})
                return

            if path == "/api/reorder":
                body = self._read_json()
                res = store.reorder_photos(body.get("ids") or [])
                self._send_json({"ok": True, **res})
                return

            if path == "/api/rotate":
                body = self._read_json()
                res = store.rotate_photo(body["id"], int(body.get("delta", 90)))
                self._send_json({"ok": True, **res})
                return

            if path == "/api/archive":
                body = self._read_json()
                res = store.archive_selected(
                    album_name=body.get("album", ""),
                    photo_ids=body.get("ids"),
                    copy_only=bool(body.get("copy_only", False)),
                )
                self._send_json({"ok": True, **res})
                return

            if path == "/api/delete":
                body = self._read_json()
                res = store.delete_photos(
                    photo_ids=body.get("ids") or [],
                    delete_files=bool(body.get("delete_files", False)),
                )
                self._send_json({"ok": True, **res})
                return

            self.send_error(404)
        except Exception as e:
            self._send_json({"ok": False, "error": str(e)}, 400)


def main():
    store.ensure_dirs()
    srv = ThreadingHTTPServer((HOST, PORT), GalleryHandler)
    print(f"Genie Photo Organizer listening on http://{HOST}:{PORT}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
