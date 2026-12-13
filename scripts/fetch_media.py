#!/usr/bin/env python3
"""
Local Media Converter & Crate Manager for GMix Studio.
Uses local open-source yt-dlp + ffmpeg (no third-party ad sites) to convert
public media URLs to MP3 (320k), WAV (studio), or MP4 (up to 1080p) inside ~/GMixStudio/media/.
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime

HOME = os.path.expanduser("~")
MEDIA_DIR = os.path.join(HOME, "GMixStudio", "media")
YT_DLP = "/opt/homebrew/bin/yt-dlp"
FFMPEG_DIR = "/opt/homebrew/bin"


def list_media():
    os.makedirs(MEDIA_DIR, exist_ok=True)
    items = []
    for name in os.listdir(MEDIA_DIR):
        if name.startswith("."):
            continue
        fp = os.path.join(MEDIA_DIR, name)
        if not os.path.isfile(fp):
            continue
        ext = os.path.splitext(name)[1].lower().lstrip(".")
        if ext not in ("mp3", "wav", "mp4", "m4a", "aiff", "flac", "webm"):
            continue
        st = os.stat(fp)
        items.append({
            "filename": name,
            "ext": ext,
            "size_mb": round(st.st_size / (1024 * 1024), 2),
            "modified": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
            "mtime": st.st_mtime,
            "path": fp,
        })
    items.sort(key=lambda x: -x["mtime"])
    for it in items:
        it.pop("mtime", None)
    return items


def fetch_media(payload):
    os.makedirs(MEDIA_DIR, exist_ok=True)
    url = (payload.get("url") or "").strip()
    fmt = (payload.get("format") or "mp3").lower().strip()
    custom_name = (payload.get("custom_name") or "").strip()

    if not (url.startswith("https://") or url.startswith("http://")):
        return {"ok": False, "error": "Please paste a valid http:// or https:// URL."}
    if not os.path.exists(YT_DLP):
        return {"ok": False, "error": "yt-dlp not found at /opt/homebrew/bin/yt-dlp."}

    if custom_name:
        safe = re.sub(r"[^A-Za-z0-9._\- ]+", "", custom_name).strip()[:80]
        out_tmpl = os.path.join(MEDIA_DIR, f"{safe}.%(ext)s")
    else:
        out_tmpl = os.path.join(MEDIA_DIR, "%(title).90s.%(ext)s")

    env = os.environ.copy()
    env["PATH"] = f"/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:{env.get('PATH', '')}"

    base_cmd = [
        YT_DLP,
        "--no-playlist",
        "--ffmpeg-location", FFMPEG_DIR,
        "--restrict-filenames",
        "--print", "after_move:filepath",
        "-o", out_tmpl,
    ]

    if fmt == "mp3":
        cmd = base_cmd + [
            "-x", "--audio-format", "mp3", "--audio-quality", "0",
            "--embed-metadata",
            url,
        ]
    elif fmt == "wav":
        cmd = base_cmd + [
            "-x", "--audio-format", "wav",
            url,
        ]
    elif fmt == "mp4":
        cmd = base_cmd + [
            "-f", "bestvideo[ext=mp4][height<=1080]+bestaudio[ext=m4a]/bestvideo[height<=1080]+bestaudio/best[ext=mp4]/best",
            "--merge-output-format", "mp4",
            url,
        ]
    else:
        return {"ok": False, "error": f"Unsupported format: {fmt}"}

    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=300)
    if proc.returncode != 0:
        err_lines = [l.strip() for l in proc.stderr.splitlines() if "ERROR:" in l]
        err_msg = err_lines[-1] if err_lines else (proc.stderr.strip()[-260:] or "Download/conversion failed.")
        return {"ok": False, "error": err_msg}

    out_lines = [l.strip() for l in proc.stdout.splitlines() if l.strip()]
    final_path = out_lines[-1] if out_lines else ""
    if not final_path or not os.path.exists(final_path):
        # Fallback: pick newest file in MEDIA_DIR
        all_files = list_media()
        if all_files:
            final_path = all_files[0]["path"]

    fname = os.path.basename(final_path) if final_path else ""
    sz = round(os.path.getsize(final_path) / (1024 * 1024), 2) if (final_path and os.path.exists(final_path)) else 0
    return {
        "ok": True,
        "filename": fname,
        "path": final_path,
        "format": fmt,
        "size_mb": sz,
    }


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "fetch"
    if mode == "list":
        print(json.dumps({"items": list_media()}, ensure_ascii=False))
        return
    if mode == "delete":
        fname = os.path.basename(sys.stdin.read().strip())
        if fname and not fname.startswith("."):
            fp = os.path.join(MEDIA_DIR, fname)
            if os.path.isfile(fp):
                os.remove(fp)
                print(json.dumps({"ok": True}))
                return
        print(json.dumps({"ok": False, "error": "File not found"}))
        return

    raw = sys.stdin.read()
    payload = json.loads(raw) if raw.strip() else {}
    print(json.dumps(fetch_media(payload), ensure_ascii=False))


if __name__ == "__main__":
    main()
