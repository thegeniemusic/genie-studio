#!/usr/bin/env python3
"""
The Genie — Photo Organizer & Archive MCP Server (Stdio / MCPServer).
Connects Antigravity / Orca directly to the live localhost HTML Photo Gallery
(http://127.0.0.1:8791) via shared atomic state in ~/Documents/Genie_Photo_Organizer/state.json.
Any change made by the user in Chrome (drag-drop, checkboxes, notes, reordering)
is instantly visible to MCP tools, and any change made by MCP tools updates the
open HTML page live in real time.
"""
from __future__ import annotations

import os
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

PHOTO_ORG_DIR = Path(__file__).resolve().parent.parent / "photo-organizer"
sys.path.insert(0, str(PHOTO_ORG_DIR))

import store  # noqa: E402

GALLERY_URL = os.environ.get("PHOTO_ORGANIZER_URL", "http://127.0.0.1:8791")
mcp = MCPServer("photo-organizer")


def _server_alive() -> bool:
    try:
        with urllib.request.urlopen(f"{GALLERY_URL}/api/state", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


@mcp.tool()
def gallery_status() -> dict[str, Any]:
    """Check the live HTML Photo Organizer gallery URL, server status, and photo/checkbox counts."""
    state = store.load_state()
    photos = state.get("photos") or []
    inbox = [p for p in photos if p.get("status") != "archived"]
    checked = [p for p in photos if p.get("checked")]
    archived = [p for p in photos if p.get("status") == "archived"]
    return {
        "gallery_url": GALLERY_URL,
        "server_running": _server_alive(),
        "data_root": str(store.DATA_ROOT),
        "archive_root": str(store.ARCHIVE_DIR),
        "revision": state.get("revision", 0),
        "updated_at": state.get("updated_at"),
        "counts": {
            "total": len(photos),
            "inbox": len(inbox),
            "checked": len(checked),
            "checked_ready_to_archive": len([p for p in checked if p.get("status") != "archived"]),
            "archived": len(archived),
        },
        "recent_archive_batches": (state.get("archive_batches") or [])[:5],
    }


@mcp.tool()
def list_photos(
    checked_only: bool = False,
    status: str = "all",
    tag: str = "",
    search: str = "",
) -> dict[str, Any]:
    """List photos in the live HTML gallery, including checkbox state, file paths, tags, notes, and archive status.

    Args:
        checked_only: If True, return only photos currently checked by the user (or AI).
        status: Filter by 'inbox', 'archived', or 'all' (default 'all').
        tag: Optional tag filter (case-insensitive).
        search: Optional substring search across filename, note, album, and tags.
    """
    state = store.load_state()
    photos = state.get("photos") or []
    st = status.strip().lower()
    t = tag.strip().lower()
    q = search.strip().lower()

    out = []
    for p in photos:
        if checked_only and not p.get("checked"):
            continue
        if st == "inbox" and p.get("status") == "archived":
            continue
        if st == "archived" and p.get("status") != "archived":
            continue
        if t and t not in [x.lower() for x in (p.get("tags") or [])]:
            continue
        if q:
            hay = " ".join([p.get("filename", ""), p.get("note", ""), p.get("album", ""), *(p.get("tags") or [])]).lower()
            if q not in hay:
                continue
        out.append({
            "id": p["id"],
            "filename": p["filename"],
            "checked": p.get("checked", False),
            "status": p.get("status", "inbox"),
            "album": p.get("album", ""),
            "tags": p.get("tags", []),
            "note": p.get("note", ""),
            "width": p.get("width", 0),
            "height": p.get("height", 0),
            "size_bytes": p.get("size_bytes", 0),
            "stored_path": p.get("stored_path"),
            "archived_path": p.get("archived_path"),
            "added_at": p.get("added_at"),
        })

    return {
        "gallery_url": GALLERY_URL,
        "revision": state.get("revision", 0),
        "count": len(out),
        "photos": out,
    }


@mcp.tool()
def set_photo_selection(
    photo_ids: list[str] | None = None,
    checked: bool = True,
    apply_all: bool = False,
) -> dict[str, Any]:
    """Check or uncheck photos in the live HTML gallery (updates the user's open browser automatically).

    Args:
        photo_ids: List of photo IDs to check/uncheck.
        checked: True to check for archiving, False to uncheck.
        apply_all: If True, applies to all inbox photos.
    """
    return store.set_selection(photo_ids=photo_ids, checked=checked, apply_all=apply_all)


@mcp.tool()
def tag_photo(
    photo_id: str,
    tags: list[str] | None = None,
    note: str | None = None,
    album: str | None = None,
    checked: bool | None = None,
) -> dict[str, Any]:
    """Update tags, note, album name, or checkbox state on a photo (syncs live to the HTML gallery)."""
    return store.update_photo_meta(
        photo_id=photo_id,
        checked=checked,
        tags=tags,
        note=note,
        album=album,
    )


@mcp.tool()
def add_local_photos(
    paths: list[str],
    tags: list[str] | None = None,
    recursive: bool = False,
) -> dict[str, Any]:
    """Import local photo files or entire folders from this Mac directly into the live HTML gallery.

    Args:
        paths: List of local file paths and/or directory paths.
        tags: Optional tags to apply to imported photos.
        recursive: If a path is a directory, scan subdirectories too when True.
    """
    added = []
    duplicates = []
    errors = []

    file_list: list[Path] = []
    for raw in paths:
        p = Path(raw).expanduser().resolve()
        if p.is_file():
            file_list.append(p)
        elif p.is_dir():
            iterator = p.rglob("*") if recursive else p.iterdir()
            for child in sorted(iterator):
                if child.is_file() and child.suffix.lower() in store.SUPPORTED_EXTS and not child.name.startswith("."):
                    file_list.append(child)
        else:
            errors.append(f"Path not found: {raw}")

    for fp in file_list:
        try:
            res = store.add_local_file(str(fp), tags=tags)
            if res.get("duplicate"):
                duplicates.append(res["photo"]["id"])
            else:
                added.append({"id": res["photo"]["id"], "filename": res["photo"]["filename"]})
        except Exception as e:
            errors.append(f"{fp.name}: {e}")

    return {
        "added_count": len(added),
        "duplicate_count": len(duplicates),
        "added": added,
        "errors": errors,
        "gallery_url": GALLERY_URL,
    }


@mcp.tool()
def archive_selected_photos(
    album_name: str = "",
    photo_ids: list[str] | None = None,
    copy_only: bool = False,
) -> dict[str, Any]:
    """Archive all currently checked photos (or explicit photo_ids) into ~/Documents/Genie_Photo_Organizer/Archive/.

    Args:
        album_name: Optional subfolder label (e.g. 'Elixart_Dec18', 'Press_Shots').
        photo_ids: Optional explicit list of IDs; omit to archive every photo currently checked in the gallery.
        copy_only: If True, copy files to Archive while leaving inbox files intact; default moves cleanly into Archive.
    """
    return store.archive_selected(album_name=album_name, photo_ids=photo_ids, copy_only=copy_only)


@mcp.tool()
def remove_photos(photo_ids: list[str], delete_files: bool = False) -> dict[str, Any]:
    """Remove photos from the gallery list (set delete_files=True to also delete stored inbox copies)."""
    return store.delete_photos(photo_ids=photo_ids, delete_files=delete_files)


@mcp.tool()
def open_gallery() -> dict[str, Any]:
    """Open the live HTML Photo Organizer gallery (http://127.0.0.1:8791) in Google Chrome."""
    alive = _server_alive()
    subprocess.run(["open", "-a", "Google Chrome", GALLERY_URL], check=False)
    return {"opened": GALLERY_URL, "server_running": alive}


if __name__ == "__main__":
    mcp.run(transport="stdio")
