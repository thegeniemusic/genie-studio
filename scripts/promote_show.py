#!/usr/bin/env python3
"""
GMix Studio Local Bridge for The Genie Cloud Run Marketing Engine.
Reads JSON action payload on stdin and prints JSON result on stdout.
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

CONFIG_PATH = os.path.expanduser("~/.gmixstudio/marketing.json")
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
import generate_flyer  # noqa: E402


def load_cfg() -> dict:
    if not os.path.exists(CONFIG_PATH):
        return {}
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def fetch_gmix_api_key(cfg: dict) -> str:
    """Fetches gmix-api-key directly from GCP Secret Manager (zero local secret storage)."""
    project_id = (cfg.get("project_id") or "").strip()
    if not project_id:
        return ""
    gcloud_bin = "/opt/homebrew/bin/gcloud" if os.path.exists("/opt/homebrew/bin/gcloud") else "gcloud"
    p = subprocess.run(
        [gcloud_bin, "secrets", "versions", "access", "latest", "--secret=gmix-api-key", "--project", project_id],
        capture_output=True, text=True, timeout=15,
    )
    return p.stdout.strip() if p.returncode == 0 else ""


def api_call(cfg: dict, method: str, path: str, body: dict | None = None) -> dict:
    base = (cfg.get("service_url") or "").rstrip("/")
    if not base:
        return {"ok": False, "not_deployed": True, "error": "Cloud Run engine not deployed yet. Run deploy_marketing_engine.sh first."}
    key = fetch_gmix_api_key(cfg)
    if not key:
        return {"ok": False, "error": "Could not read gmix-api-key from GCP Secret Manager. Ensure gcloud auth is active."}
    url = base + path
    headers = {"X-GMix-Key": key, "User-Agent": "GMixStudio/1.0"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            return {"ok": False, "status": e.code, "error": json.loads(raw)}
        except Exception:
            return {"ok": False, "status": e.code, "error": raw}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def main():
    raw = sys.stdin.read().strip()
    req = json.loads(raw) if raw else {"action": "status"}
    action = req.get("action", "status")
    cfg = load_cfg()

    if action == "status":
        if not cfg.get("service_url"):
            print(json.dumps({
                "ok": True,
                "deployed": False,
                "project_id": cfg.get("project_id", ""),
                "service_url": "",
                "rsvp_url": "",
                "platforms": {"meta_instagram": False, "meta_facebook": False, "tiktok": False, "snapchat": False},
                "counts": {"campaigns": 0, "vip_fans": 0, "automated_dms_logged": 0},
            }))
            return
        st = api_call(cfg, "GET", "/api/status")
        st["deployed"] = bool(st.get("ok"))
        st["service_url"] = cfg.get("service_url", "")
        st["rsvp_url"] = cfg.get("service_url", "").rstrip("/") + "/rsvp"
        st["project_id"] = cfg.get("project_id", "")
        print(json.dumps(st))
        return

    if action == "generate_flyer":
        res = generate_flyer.generate_flyers(req)
        if req.get("open_preview", True) and res.get("feed_png"):
            subprocess.Popen(["open", res["feed_png"]])
        print(json.dumps(res))
        return

    if action == "list_campaigns":
        print(json.dumps(api_call(cfg, "GET", "/api/campaigns")))
        return

    if action == "sync_campaign":
        print(json.dumps(api_call(cfg, "POST", "/api/campaigns", req.get("campaign") or req)))
        return

    if action == "list_fans":
        print(json.dumps(api_call(cfg, "GET", "/api/fans")))
        return

    if action == "publish":
        image_url = req.get("image_url", "")
        local_flyer = req.get("local_flyer", "")
        if not image_url and local_flyer and os.path.exists(local_flyer):
            with open(local_flyer, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("ascii")
            up = api_call(cfg, "POST", "/api/upload-flyer", {
                "filename": os.path.basename(local_flyer),
                "content_type": "image/png",
                "data_base64": b64,
            })
            if not up.get("ok"):
                print(json.dumps(up))
                return
            image_url = up.get("url", "")
        pub_payload = {
            "platforms": req.get("platforms") or ["instagram", "facebook"],
            "caption": req.get("caption", ""),
            "image_url": image_url,
            "video_url": req.get("video_url", ""),
            "campaign_id": req.get("campaign_id", ""),
        }
        out = api_call(cfg, "POST", "/api/publish", pub_payload)
        out["uploaded_image_url"] = image_url
        print(json.dumps(out))
        return

    print(json.dumps({"ok": False, "error": f"Unknown action: {action}"}))


if __name__ == "__main__":
    main()
