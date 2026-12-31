#!/usr/bin/env python3
"""
Shared atomic state store, HEIC/image thumbnailer, and archiver for
The Genie Photo Organizer (shared between the localhost web gallery & MCP server).
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import struct
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DATA_ROOT = Path(os.environ.get("PHOTO_ORGANIZER_DIR", Path.home() / "Genie_Photo_Organizer"))
INBOX_DIR = DATA_ROOT / "inbox"
THUMBS_DIR = DATA_ROOT / "thumbs"
ARCHIVE_DIR = DATA_ROOT / "Archive"
STATE_PATH = DATA_ROOT / "state.json"
LOCK_PATH = DATA_ROOT / ".state.lock"

SUPPORTED_EXTS = {
    ".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".gif", ".tif", ".tiff", ".bmp",
    ".dng", ".cr2", ".cr3", ".nef", ".arw", ".raf", ".orf", ".rw2",
}
RAW_EXTS = {".dng", ".cr2", ".cr3", ".nef", ".arw", ".raf", ".orf", ".rw2"}


def ensure_dirs() -> None:
    INBOX_DIR.mkdir(parents=True, exist_ok=True)
    THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _default_state() -> dict[str, Any]:
    return {
        "version": 1,
        "updated_at": _now_iso(),
        "revision": 0,
        "archive_root": str(ARCHIVE_DIR),
        "photos": [],
        "archive_batches": [],
    }


def _read_state_unlocked() -> dict[str, Any]:
    ensure_dirs()
    if not STATE_PATH.exists():
        return _default_state()
    try:
        with open(STATE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or "photos" not in data:
            return _default_state()
        return data
    except Exception:
        return _default_state()


def _write_state_unlocked(state: dict[str, Any]) -> dict[str, Any]:
    ensure_dirs()
    state["updated_at"] = _now_iso()
    state["revision"] = int(state.get("revision", 0)) + 1
    tmp = STATE_PATH.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, STATE_PATH)
    return state


def load_state() -> dict[str, Any]:
    ensure_dirs()
    with open(LOCK_PATH, "a+", encoding="utf-8") as lf:
        fcntl.flock(lf, fcntl.LOCK_SH)
        try:
            return _read_state_unlocked()
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)


def mutate_state(fn) -> Any:
    ensure_dirs()
    with open(LOCK_PATH, "a+", encoding="utf-8") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try:
            state = _read_state_unlocked()
            res = fn(state)
            _write_state_unlocked(state)
            return res, state
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


ORIENT_TO_CW_DEG = {1: 0, 3: 180, 6: 90, 8: 270}


def read_tiff_orientation(path: Path) -> int:
    """Read TIFF/DNG IFD0 Tag 274 (Orientation): 1=0°, 3=180°, 6=90° CW, 8=270° CW."""
    try:
        with open(path, "rb") as f:
            hdr = f.read(65536)
        if len(hdr) < 16:
            return 1
        bo = "<" if hdr[:2] == b"II" else (">" if hdr[:2] == b"MM" else None)
        if not bo:
            return 1
        ifd_off = struct.unpack(bo + "I", hdr[4:8])[0]
        if ifd_off + 2 > len(hdr):
            return 1
        count = struct.unpack(bo + "H", hdr[ifd_off:ifd_off + 2])[0]
        pos = ifd_off + 2
        for _ in range(count):
            if pos + 12 > len(hdr):
                break
            tag, typ, cnt, val = struct.unpack(bo + "HHII", hdr[pos:pos + 12])
            if tag == 274:
                if typ == 3 and cnt == 1:
                    return struct.unpack(bo + "H", hdr[pos + 8:pos + 10])[0]
                return val
            pos += 12
    except Exception:
        return 1
    return 1


def rotate_photo(photo_id: str, delta_cw: int = 90) -> dict[str, Any]:
    """Rotate a photo's thumbnail by delta_cw (90, 180, 270) and record cumulative rotation."""
    delta = int(delta_cw) % 360
    if delta not in (0, 90, 180, 270):
        raise ValueError("delta_cw must be a multiple of 90")

    def _rot(state: dict[str, Any]):
        for p in state["photos"]:
            if p["id"] == photo_id:
                tpath = Path(p["thumb_path"])
                if delta and tpath.exists():
                    subprocess.run(["sips", "-r", str(delta), str(tpath)], capture_output=True, timeout=15, check=True)
                p["rotation"] = (int(p.get("rotation", 0)) + delta) % 360
                if delta in (90, 270):
                    w, h = int(p.get("width", 0)), int(p.get("height", 0))
                    p["width"], p["height"] = h, w
                w, h = int(p.get("width", 0)), int(p.get("height", 0))
                p["orientation"] = "portrait" if h > w else "landscape"
                p["thumb_v"] = int(p.get("thumb_v", 0)) + 1
                return p
        raise KeyError(f"Photo '{photo_id}' not found")

    photo, state = mutate_state(_rot)
    return {"photo": photo, "revision": state["revision"]}


def extract_raw_embedded_jpeg(src_path: Path) -> bytes | None:
    """Fast extraction of the largest embedded full-res JPEG preview inside DNG/RAW files."""
    try:
        data = src_path.read_bytes()
    except OSError:
        return None
    best_blob: bytes | None = None
    best_len = 0
    # Scan from the end first (Sigma/Adobe DNG typically puts the full-res preview near the tail)
    i = 0
    while True:
        start = data.find(b"\xff\xd8\xff", i)
        if start == -1:
            break
        end = data.find(b"\xff\xd9", start + 3)
        if end == -1:
            break
        size = (end + 2) - start
        if size > best_len and size > 10000:
            best_len = size
            best_blob = data[start:end + 2]
        i = start + 3
    return best_blob


def _generate_thumbnail(src_path: Path, photo_id: str) -> tuple[Path, int, int]:
    """Generate a fast browser-friendly JPEG thumbnail (handles DNG/RAW, HEIC, TIFF, WEBP, PNG, JPG)."""
    ensure_dirs()
    thumb_path = THUMBS_DIR / f"{photo_id}.jpg"
    width, height = 0, 0
    ext = src_path.suffix.lower()

    # Fast path for DNG/RAW: extract embedded camera JPEG preview first (~30ms vs 2.8s RAW demosaic!)
    if ext in RAW_EXTS:
        emb = extract_raw_embedded_jpeg(src_path)
        if emb:
            tmp_jpg = THUMBS_DIR / f".tmp_{photo_id}.jpg"
            try:
                tmp_jpg.write_bytes(emb)
                out = subprocess.run(
                    ["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(tmp_jpg)],
                    capture_output=True, text=True, timeout=10,
                )
                for line in out.stdout.splitlines():
                    if "pixelWidth:" in line:
                        width = int(line.split(":")[1].strip())
                    elif "pixelHeight:" in line:
                        height = int(line.split(":")[1].strip())
                subprocess.run(
                    ["sips", "-s", "format", "jpeg", "-s", "formatOptions", "80", "-Z", "720", str(tmp_jpg), "--out", str(thumb_path)],
                    capture_output=True, timeout=15, check=True,
                )
                rot_deg = ORIENT_TO_CW_DEG.get(read_tiff_orientation(src_path), 0)
                if rot_deg in (90, 180, 270) and thumb_path.exists():
                    subprocess.run(["sips", "-r", str(rot_deg), str(thumb_path)], capture_output=True, timeout=15, check=True)
                    if rot_deg in (90, 270) and width > height:
                        width, height = height, width
                if thumb_path.exists():
                    return thumb_path, width, height
            except Exception:
                pass
            finally:
                try:
                    tmp_jpg.unlink(missing_ok=True)
                except OSError:
                    pass

    # Try macOS native sips (handles HEIC, JPG, PNG, TIFF, DNG fallback)
    try:
        out = subprocess.run(
            ["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(src_path)],
            capture_output=True, text=True, timeout=15,
        )
        for line in out.stdout.splitlines():
            if "pixelWidth:" in line:
                width = int(line.split(":")[1].strip())
            elif "pixelHeight:" in line:
                height = int(line.split(":")[1].strip())
        subprocess.run(
            ["sips", "-s", "format", "jpeg", "-s", "formatOptions", "82", "-Z", "720", str(src_path), "--out", str(thumb_path)],
            capture_output=True, timeout=25, check=True,
        )
    except Exception:
        # Fallback to ImageMagick `magick` (handles webp/odd formats)
        if shutil.which("magick"):
            subprocess.run(
                ["magick", str(src_path), "-auto-orient", "-thumbnail", "720x720>", "-quality", "82", str(thumb_path)],
                capture_output=True, timeout=25,
            )
            ident = subprocess.run(
                ["magick", "identify", "-format", "%w %h", str(src_path)],
                capture_output=True, text=True, timeout=10,
            )
            parts = ident.stdout.strip().split()
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                width, height = int(parts[0]), int(parts[1])

    if not thumb_path.exists():
        shutil.copy2(src_path, thumb_path)

    return thumb_path, width, height


def prepare_linked_record(file_path: Path, tags: list[str] | None = None) -> dict[str, Any]:
    """Build a zero-copy photo record (keeps original on external SSD; stores only fast JPEG thumb on Mac)."""
    p = file_path.resolve()
    st = p.stat()
    # Fast deterministic ID from path + size + mtime (avoids hashing 25GB unnecessarily, unique per file)
    sig = f"link|{p}|{st.st_size}|{int(st.st_mtime)}".encode("utf-8")
    digest = hashlib.sha256(sig).hexdigest()
    photo_id = digest[:12]
    thumb_path = THUMBS_DIR / f"{photo_id}.jpg"
    width, height = 0, 0
    if not thumb_path.exists():
        thumb_path, width, height = _generate_thumbnail(p, photo_id)
    else:
        try:
            out = subprocess.run(
                ["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(thumb_path)],
                capture_output=True, text=True, timeout=5,
            )
            for line in out.stdout.splitlines():
                if "pixelWidth:" in line:
                    width = int(line.split(":")[1].strip())
                elif "pixelHeight:" in line:
                    height = int(line.split(":")[1].strip())
        except Exception:
            pass

    return {
        "id": photo_id,
        "filename": p.name,
        "stored_path": str(p),
        "thumb_path": str(thumb_path),
        "source_path": str(p),
        "external_link": True,
        "size_bytes": st.st_size,
        "width": width,
        "height": height,
        "sha256": digest,
        "checked": False,
        "status": "inbox",
        "album": "",
        "tags": list(tags or []),
        "note": "",
        "added_at": _now_iso(),
        "archived_at": None,
        "archived_path": None,
    }


def insert_batch_records(records: list[dict[str, Any]]) -> dict[str, Any]:
    def _insert(state: dict[str, Any]):
        existing = {p["id"] for p in state["photos"]}
        added = 0
        dupes = 0
        for rec in records:
            if rec["id"] in existing:
                dupes += 1
            else:
                state["photos"].append(rec)
                existing.add(rec["id"])
                added += 1
        return {"added": added, "duplicates": dupes, "total": len(state["photos"])}

    res, state = mutate_state(_insert)
    res["revision"] = state["revision"]
    return res


def add_photo_bytes(filename: str, data: bytes, source_path: str = "", tags: list[str] | None = None) -> dict[str, Any]:
    """Ingest a photo (deduplicated by SHA-256) into the organizer inbox + generate thumbnail."""
    ensure_dirs()
    safe_name = Path(filename).name.replace("/", "_").replace("\\", "_")
    ext = Path(safe_name).suffix.lower() or ".jpg"
    if ext not in SUPPORTED_EXTS:
        raise ValueError(f"Unsupported photo format '{ext}' for {safe_name}")

    digest = _sha256_bytes(data)
    photo_id = digest[:12]

    # Check deduplication before writing
    existing_state = load_state()
    for p in existing_state["photos"]:
        if p["id"] == photo_id:
            return {"photo": p, "duplicate": True}

    stored_name = f"{photo_id}_{safe_name}"
    stored_path = INBOX_DIR / stored_name
    with open(stored_path, "wb") as f:
        f.write(data)

    thumb_path, width, height = _generate_thumbnail(stored_path, photo_id)
    record = {
        "id": photo_id,
        "filename": safe_name,
        "stored_path": str(stored_path),
        "thumb_path": str(thumb_path),
        "source_path": source_path,
        "size_bytes": len(data),
        "width": width,
        "height": height,
        "sha256": digest,
        "checked": False,
        "status": "inbox",  # inbox | archived
        "album": "",
        "tags": list(tags or []),
        "note": "",
        "added_at": _now_iso(),
        "archived_at": None,
        "archived_path": None,
    }

    def _insert(state: dict[str, Any]):
        for p in state["photos"]:
            if p["id"] == photo_id:
                return {"photo": p, "duplicate": True}
        state["photos"].insert(0, record)
        return {"photo": record, "duplicate": False}

    res, _ = mutate_state(_insert)
    return res


def add_local_file(file_path: str, tags: list[str] | None = None) -> dict[str, Any]:
    p = Path(file_path).expanduser().resolve()
    if not p.is_file():
        raise FileNotFoundError(f"File not found: {p}")
    data = p.read_bytes()
    return add_photo_bytes(p.name, data, source_path=str(p), tags=tags)


def set_selection(photo_ids: list[str] | None, checked: bool, apply_all: bool = False) -> dict[str, Any]:
    id_set = set(photo_ids or [])

    def _update(state: dict[str, Any]):
        changed = []
        for p in state["photos"]:
            if apply_all or p["id"] in id_set:
                if p.get("status") != "archived" or p["id"] in id_set:
                    p["checked"] = bool(checked)
                    changed.append(p["id"])
        return {"updated_ids": changed, "checked": bool(checked), "count": len(changed)}

    res, state = mutate_state(_update)
    res["revision"] = state["revision"]
    return res


def update_photo_meta(
    photo_id: str,
    *,
    checked: bool | None = None,
    tags: list[str] | None = None,
    note: str | None = None,
    album: str | None = None,
) -> dict[str, Any]:
    def _update(state: dict[str, Any]):
        for p in state["photos"]:
            if p["id"] == photo_id:
                if checked is not None:
                    p["checked"] = bool(checked)
                if tags is not None:
                    p["tags"] = [t.strip() for t in tags if t.strip()]
                if note is not None:
                    p["note"] = note
                if album is not None:
                    p["album"] = album.strip()
                return p
        raise KeyError(f"Photo '{photo_id}' not found")

    photo, state = mutate_state(_update)
    return {"photo": photo, "revision": state["revision"]}


def reorder_photos(ordered_ids: list[str]) -> dict[str, Any]:
    def _update(state: dict[str, Any]):
        by_id = {p["id"]: p for p in state["photos"]}
        new_list = [by_id[i] for i in ordered_ids if i in by_id]
        seen = set(ordered_ids)
        new_list.extend([p for p in state["photos"] if p["id"] not in seen])
        state["photos"] = new_list
        return {"count": len(new_list)}

    res, state = mutate_state(_update)
    res["revision"] = state["revision"]
    return res


def archive_selected(
    album_name: str = "",
    photo_ids: list[str] | None = None,
    copy_only: bool = False,
    export_jpg_for_raw: bool = True,
) -> dict[str, Any]:
    """Archive checked photos (or explicit photo_ids) into ~/Genie_Photo_Organizer/Archive/<folder>/.
    For RAW/DNG files, copies the RAW master into RAW/ and exports an upright full-res ready-to-share JPG into JPG/.
    """
    ensure_dirs()
    stamp = datetime.now().strftime("%Y-%m-%d")
    clean_album = "".join(c if (c.isalnum() or c in "-_ ") else "_" for c in album_name).strip().replace(" ", "_")
    folder_name = f"{stamp}_{clean_album}" if clean_album else f"{stamp}_Archive"
    dest_dir = ARCHIVE_DIR / folder_name
    dest_dir.mkdir(parents=True, exist_ok=True)
    id_set = set(photo_ids or [])

    def _archive(state: dict[str, Any]):
        archived_items = []
        for p in state["photos"]:
            target_match = (p["id"] in id_set) if id_set else (p.get("checked") and p.get("status") != "archived")
            if not target_match:
                continue
            src = Path(p.get("archived_path") or p["stored_path"])
            if not src.exists():
                continue

            is_raw = src.suffix.lower() in RAW_EXTS
            target_raw_dir = (dest_dir / "RAW") if (is_raw and export_jpg_for_raw) else dest_dir
            target_raw_dir.mkdir(parents=True, exist_ok=True)

            dest = target_raw_dir / p["filename"]
            if dest.exists():
                dest = target_raw_dir / f"{p['id']}_{p['filename']}"
            if copy_only or p.get("external_link"):
                # Always COPY off external hard drives so the original SSD stays untouched!
                shutil.copy2(src, dest)
            else:
                shutil.move(str(src), str(dest))
                p["stored_path"] = str(dest)

            jpg_dest_str = None
            if is_raw and export_jpg_for_raw:
                jpg_dir = dest_dir / "JPG"
                jpg_dir.mkdir(parents=True, exist_ok=True)
                jpg_name = Path(p["filename"]).stem + ".jpg"
                jpg_dest = jpg_dir / jpg_name
                if jpg_dest.exists():
                    jpg_dest = jpg_dir / f"{p['id']}_{jpg_name}"
                emb = extract_raw_embedded_jpeg(src)
                if emb:
                    jpg_dest.write_bytes(emb)
                else:
                    subprocess.run(
                        ["sips", "-s", "format", "jpeg", "-s", "formatOptions", "92", str(src), "--out", str(jpg_dest)],
                        capture_output=True, timeout=30, check=False,
                    )
                rot = int(p.get("rotation", 0)) % 360
                if rot in (90, 180, 270) and jpg_dest.exists():
                    subprocess.run(["sips", "-r", str(rot), str(jpg_dest)], capture_output=True, timeout=20, check=False)
                if jpg_dest.exists():
                    jpg_dest_str = str(jpg_dest)

            p["status"] = "archived"
            p["checked"] = False
            p["album"] = album_name or folder_name
            p["archived_at"] = _now_iso()
            p["archived_path"] = str(dest)
            if jpg_dest_str:
                p["archived_jpg_path"] = jpg_dest_str
            archived_items.append({
                "id": p["id"],
                "filename": p["filename"],
                "archived_path": str(dest),
                "archived_jpg_path": jpg_dest_str,
                "tags": p.get("tags", []),
                "note": p.get("note", ""),
            })

        batch = {
            "folder": str(dest_dir),
            "album": album_name or folder_name,
            "archived_at": _now_iso(),
            "count": len(archived_items),
            "items": archived_items,
        }
        if archived_items:
            state.setdefault("archive_batches", []).insert(0, batch)
            manifest = dest_dir / "archive_manifest.json"
            with open(manifest, "w", encoding="utf-8") as mf:
                json.dump(batch, mf, indent=2)
        return batch

    batch, state = mutate_state(_archive)
    batch["revision"] = state["revision"]
    return batch


def delete_photos(photo_ids: list[str], delete_files: bool = False) -> dict[str, Any]:
    id_set = set(photo_ids)

    def _delete(state: dict[str, Any]):
        kept = []
        removed = []
        for p in state["photos"]:
            if p["id"] in id_set:
                removed.append(p["id"])
                if delete_files:
                    for key in ("stored_path", "thumb_path"):
                        fp = p.get(key)
                        if fp and os.path.exists(fp):
                            try:
                                os.remove(fp)
                            except OSError:
                                pass
            else:
                kept.append(p)
        state["photos"] = kept
        return {"removed_ids": removed, "count": len(removed)}

    res, state = mutate_state(_delete)
    res["revision"] = state["revision"]
    return res
