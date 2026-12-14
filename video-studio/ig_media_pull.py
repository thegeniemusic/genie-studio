#!/usr/bin/env python3
"""
The Genie — Reusable Instagram Graph API Media Puller (Zero Local Secrets).
Fetches top-performing @thegeniemusic live performance Reels & pro photos via
GCP Secret Manager so HyperFrames and the Band Flyer Studio always use real footage.

Usage:
  python3 video-studio/ig_media_pull.py --out video-studio/shows/elixart-live/assets/ig_cache --limit 25
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import urllib.parse
import urllib.request


def get_secret(project: str, name: str) -> str:
    gcloud = "/opt/homebrew/bin/gcloud" if os.path.exists("/opt/homebrew/bin/gcloud") else "gcloud"
    return subprocess.check_output(
        [gcloud, "secrets", "versions", "access", "latest", f"--secret={name}", "--project", project],
        text=True,
    ).strip()


def fetch_media(project: str, limit: int = 25) -> list[dict]:
    tok = get_secret(project, "meta-page-access-token")
    ig_id = get_secret(project, "meta-ig-account-id")
    url = f"https://graph.facebook.com/v22.0/{ig_id}/media?" + urllib.parse.urlencode({
        "fields": "id,caption,media_type,media_product_type,media_url,thumbnail_url,timestamp,like_count,comments_count,permalink",
        "limit": limit,
        "access_token": tok,
    })
    data = json.loads(urllib.request.urlopen(url, timeout=25).read().decode("utf-8"))
    return data.get("data", [])


def download_file(url: str, dest: str) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "GMixStudio-IGPull/1.0"})
    with urllib.request.urlopen(req, timeout=45) as r, open(dest, "wb") as f:
        f.write(r.read())


def main():
    ap = argparse.ArgumentParser(description="Pull top @thegeniemusic IG videos & photos via Graph API")
    ap.add_argument("--project", default="my-ai-project-516923")
    ap.add_argument("--out", required=True)
    ap.add_argument("--limit", type=int, default=25)
    ap.add_argument("--download-ids", default="", help="Comma-separated IG media IDs to download (blank = top 3 images + top 4 videos)")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    items = fetch_media(args.project, args.limit)
    items_sorted = sorted(items, key=lambda x: (x.get("like_count", 0) + 3 * x.get("comments_count", 0)), reverse=True)

    wanted = [s.strip() for s in args.download_ids.split(",") if s.strip()]
    saved = []

    if wanted:
        chosen = [it for it in items if it.get("id") in wanted]
    else:
        imgs = [it for it in items_sorted if it.get("media_type") in ("IMAGE", "CAROUSEL_ALBUM") and it.get("media_url")][:4]
        vids = [it for it in items_sorted if it.get("media_type") == "VIDEO" and it.get("media_url")][:5]
        chosen = imgs + vids

    for idx, it in enumerate(chosen, 1):
        mtype = it.get("media_type", "IMAGE")
        ext = "mp4" if mtype == "VIDEO" else "jpg"
        fname = f"ig_{idx:02d}_{mtype.lower()}_{it['id']}.{ext}"
        dest = os.path.join(args.out, fname)
        try:
            download_file(it["media_url"], dest)
            saved.append({
                "file": dest,
                "filename": fname,
                "id": it["id"],
                "media_type": mtype,
                "likes": it.get("like_count", 0),
                "comments": it.get("comments_count", 0),
                "caption": (it.get("caption") or "").replace("\n", " ")[:120],
                "permalink": it.get("permalink", ""),
            })
        except Exception as e:
            print(f"Warn: failed downloading {it['id']}: {e}")

    manifest = os.path.join(args.out, "manifest.json")
    with open(manifest, "w", encoding="utf-8") as f:
        json.dump(saved, f, indent=2)
    print(json.dumps({"ok": True, "count": len(saved), "manifest": manifest, "items": saved}, indent=2))


if __name__ == "__main__":
    main()
