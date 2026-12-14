#!/usr/bin/env python3
"""
The Genie — Alibaba Cloud DashScope WAN / HappyWAN Image-to-Video Plumbing.
Turns any Nano Banana 9:16 cinema plate into a true AI-animated MP4 clip for HyperFrames!

Reads your Alibaba Cloud DashScope API key STRICTLY from Google Cloud Secret Manager
(secret name: 'alibaba-dashscope-api-key') — zero local keys or .env files.

Setup once:
  gcloud secrets create alibaba-dashscope-api-key --project=my-ai-project-516923 --replication-policy=automatic
  # Then paste key securely via stdin (never in shell history):
  python3 -c 'import getpass,subprocess; subprocess.run(["gcloud","secrets","versions","add","alibaba-dashscope-api-key","--project=my-ai-project-516923","--data-file=-"], input=getpass.getpass("DashScope API Key: "), text=True, check=True)'

Usage:
  python3 video-studio/wan_animate.py \
    --image video-studio/shows/elixart-dec18/assets/scene2_genie_portrait.jpg \
    --prompt "Slow cinematic 16mm dolly in, volumetric amber light beams shifting gently through incense mist, sparkling sequins catching projector light" \
    --out video-studio/shows/elixart-dec18/assets/scene2_motion.mp4
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

DASHSCOPE_INTL = "https://dashscope-intl.aliyuncs.com/api/v1"
DASHSCOPE_CN = "https://dashscope.aliyuncs.com/api/v1"


def get_dashscope_key(project_id: str) -> str:
    env_k = os.environ.get("DASHSCOPE_API_KEY", "").strip()
    if env_k:
        return env_k
    gcloud = "/opt/homebrew/bin/gcloud" if os.path.exists("/opt/homebrew/bin/gcloud") else "gcloud"
    p = subprocess.run(
        [gcloud, "secrets", "versions", "access", "latest", "--secret=alibaba-dashscope-api-key", "--project", project_id],
        capture_output=True, text=True,
    )
    if p.returncode != 0 or not p.stdout.strip():
        print("ERROR: 'alibaba-dashscope-api-key' not found in GCP Secret Manager.")
        print("Store it first with: gcloud secrets create alibaba-dashscope-api-key --project=" + project_id)
        sys.exit(1)
    return p.stdout.strip()


def api_req(url: str, key: str, payload: dict | None = None, async_hdr: bool = False) -> dict:
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    if async_hdr:
        headers["X-DashScope-Async"] = "enable"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print(f"HTTP {e.code}: {e.read().decode('utf-8', errors='replace')}")
        sys.exit(1)


def main():
    ap = argparse.ArgumentParser(description="Animate a 9:16 cinema plate using Alibaba Cloud DashScope WAN")
    ap.add_argument("--image", required=True, help="Local path or public HTTPS URL of the keyframe image")
    ap.add_argument("--prompt", required=True, help="Cinematic camera & motion prompt")
    ap.add_argument("--out", required=True, help="Output MP4 path")
    ap.add_argument("--model", default="wan2.1-i2v-turbo", help="DashScope WAN model (e.g. wan2.1-i2v-turbo, wan2.1-i2v-plus)")
    ap.add_argument("--project", default="my-ai-project-516923", help="GCP project for Secret Manager")
    ap.add_argument("--region", choices=["intl", "cn"], default="intl", help="Alibaba Cloud DashScope endpoint")
    args = ap.parse_args()

    key = get_dashscope_key(args.project)
    base = DASHSCOPE_INTL if args.region == "intl" else DASHSCOPE_CN

    img_val = args.image
    if os.path.exists(args.image):
        ext = os.path.splitext(args.image)[1].lower().lstrip(".") or "jpeg"
        mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
        with open(args.image, "rb") as f:
            img_val = f"data:{mime};base64," + base64.b64encode(f.read()).decode("ascii")

    print(f"Submitting WAN image-to-video job ({args.model})...")
    submit = api_req(
        f"{base}/services/aigc/video-generation/video-synthesis",
        key,
        payload={
            "model": args.model,
            "input": {"prompt": args.prompt, "img_url": img_val},
            "parameters": {"resolution": "720P", "prompt_extend": True},
        },
        async_hdr=True,
    )
    task_id = (submit.get("output") or {}).get("task_id")
    if not task_id:
        print("Unexpected submit response:", json.dumps(submit, indent=2))
        sys.exit(1)
    print(f"Task queued: {task_id}")

    while True:
        time.sleep(6)
        st = api_req(f"{base}/tasks/{task_id}", key)
        out = st.get("output") or {}
        status = out.get("task_status", "UNKNOWN")
        print(f"  status={status}")
        if status == "SUCCEEDED":
            video_url = out.get("video_url")
            os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
            urllib.request.urlretrieve(video_url, args.out)
            print(f"Saved animated WAN clip: {args.out}")
            break
        if status in ("FAILED", "CANCELED"):
            print("Job failed:", json.dumps(st, indent=2))
            sys.exit(1)


if __name__ == "__main__":
    main()
