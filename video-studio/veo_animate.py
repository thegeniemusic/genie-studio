#!/usr/bin/env python3
"""
The Genie — Reusable Google Cloud Vertex AI Veo (3.1 / 3.0) Image-to-Video Plumbing.
Uses your authenticated gcloud / ADC credentials on your own GCP project — zero API keys!

Usage:
  python3 video-studio/veo_animate.py \
    --image video-studio/shows/elixart-dec18/assets/scene2_genie_portrait.jpg \
    --prompt "Slow 16mm cinema dolly-in, golden amber light shafts drifting through incense mist..." \
    --out video-studio/shows/elixart-dec18/assets/veo_scene2.mp4 \
    --duration 6 --aspect 9:16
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


def get_access_token() -> str:
    gcloud = "/opt/homebrew/bin/gcloud" if os.path.exists("/opt/homebrew/bin/gcloud") else "gcloud"
    return subprocess.check_output([gcloud, "auth", "print-access-token"], text=True).strip()


def http_post(url: str, token: str, payload: dict) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=utf-8",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        return {"_http_error": e.code, "error": raw}


def run_veo(project: str, location: str, model: str, image_path: str, prompt: str,
            aspect: str, duration: int, out_path: str, generate_audio: bool = False) -> bool:
    token = get_access_token()
    ext = os.path.splitext(image_path)[1].lower().lstrip(".")
    mime = "image/png" if ext == "png" else "image/jpeg"
    with open(image_path, "rb") as f:
        img_b64 = base64.b64encode(f.read()).decode("ascii")

    endpoint = (
        f"https://{location}-aiplatform.googleapis.com/v1/projects/{project}"
        f"/locations/{location}/publishers/google/models/{model}:predictLongRunning"
    )
    payload = {
        "instances": [
            {
                "prompt": prompt,
                "image": {"bytesBase64Encoded": img_b64, "mimeType": mime},
            }
        ],
        "parameters": {
            "aspectRatio": aspect,
            "durationSeconds": duration,
            "sampleCount": 1,
            "generateAudio": generate_audio,
            "personGeneration": "allow_adult",
        },
    }
    print(f"Submitting Vertex AI Veo job -> model={model}, duration={duration}s, aspect={aspect}...")
    res = http_post(endpoint, token, payload)
    if "_http_error" in res:
        print(f"  Model {model} returned HTTP {res['_http_error']}: {res['error'][:400]}")
        return False

    op_name = res.get("name")
    if not op_name:
        print("  Unexpected response:", json.dumps(res)[:400])
        return False
    print(f"  Operation queued: {op_name}")

    fetch_url = (
        f"https://{location}-aiplatform.googleapis.com/v1/projects/{project}"
        f"/locations/{location}/publishers/google/models/{model}:fetchPredictOperation"
    )
    for attempt in range(1, 60):
        time.sleep(8)
        token = get_access_token()
        st = http_post(fetch_url, token, {"operationName": op_name})
        if "_http_error" in st:
            print(f"  Poll error HTTP {st['_http_error']}: {st['error'][:300]}")
            return False
        if st.get("done"):
            if "error" in st:
                print("  Veo operation failed:", json.dumps(st["error"])[:500])
                return False
            resp = st.get("response") or {}
            videos = resp.get("videos") or resp.get("predictions") or []
            if not videos:
                print("  No videos in response:", json.dumps(resp)[:500])
                return False
            v0 = videos[0]
            b64_vid = v0.get("bytesBase64Encoded")
            gcs_uri = v0.get("gcsUri")
            os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
            if b64_vid:
                with open(out_path, "wb") as f:
                    f.write(base64.b64decode(b64_vid))
                print(f"  [OK] Saved Veo clip ({os.path.getsize(out_path)//1024} KB): {out_path}")
                return True
            if gcs_uri:
                subprocess.run(["gcloud", "storage", "cp", gcs_uri, out_path], check=True)
                print(f"  [OK] Downloaded Veo clip from {gcs_uri}: {out_path}")
                return True
            print("  Unknown video object keys:", list(v0.keys()))
            return False
        print(f"  polling Veo ({attempt * 8}s)...")
    print("  Timed out waiting for Veo.")
    return False


def main():
    ap = argparse.ArgumentParser(description="Animate a cinema plate using Google Vertex AI Veo")
    ap.add_argument("--image", required=True)
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--project", default="my-ai-project-516923")
    ap.add_argument("--location", default="us-central1")
    ap.add_argument("--model", default="veo-3.1-fast-generate-001")
    ap.add_argument("--duration", type=int, default=6)
    ap.add_argument("--aspect", default="9:16")
    ap.add_argument("--audio", action="store_true")
    args = ap.parse_args()

    candidates = [args.model, "veo-3.0-fast-generate-001", "veo-3.0-generate-001", "veo-2.0-generate-001"]
    seen = []
    for m in candidates:
        if m in seen:
            continue
        seen.append(m)
        if run_veo(args.project, args.location, m, args.image, args.prompt, args.aspect, args.duration, args.out, args.audio):
            return
    sys.exit(1)


if __name__ == "__main__":
    main()
