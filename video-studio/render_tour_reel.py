#!/usr/bin/env python3
"""
The Genie — 1-Command Tour Show Reel + Brand Band Flyer Generator (100% Real Footage Template).
Zero AI/cartoon visuals: uses your real pro photography, real live G-Mix stage clips,
your Genie sunburst symbol, and HyperFrames deterministic 1080x1920 30fps rendering.

Example:
  python3 video-studio/render_tour_reel.py \
    --slug red-poppy-jan15 \
    --city "SAN FRANCISCO" --state "CA" \
    --venue "RED POPPY ARTHOUSE" --venue-handle "@REDPOPPYART" \
    --address "2698 FOLSOM ST" \
    --date "FRI JAN 15" --date-short "JAN 15" --day-eyebrow "THIS FRIDAY NIGHT" \
    --time "8 PM – 11 PM" --keyword "POPPY"
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
from html import escape

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
STUDIO = os.path.join(ROOT, "video-studio")
TMPL_DIR = os.path.join(STUDIO, "templates", "real-live-show")
DEFAULT_ASSETS = os.path.join(STUDIO, "shows", "elixart-real-live", "assets")
LOGO_GOLD = os.path.join(ROOT, "assets", "genie_symbol_amber.png")
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
EXPORTS_ROOT = os.path.join(ROOT, "exports", "flyers")
ICLOUD_ROOT = os.path.expanduser("~/Documents/GMixStudio_Exports")
NODE26_BIN = os.path.expanduser("~/.nvm/versions/node/v26.13.1/bin")


def b64(path: str) -> str:
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("ascii")


def render_brand_flyer(cfg: dict, portrait_path: str, w: int, h: int, out_png: str) -> None:
    tall = h > 1500
    pad_top = 150 if tall else 64
    pad_bot = 190 if tall else 64
    title_sz = 136 if tall else 122
    logo_sz = 124 if tall else 108
    city_line = f"{cfg['city']}, {cfg['state']}" if cfg.get("state") else cfg["city"]
    handles = f"{cfg['artist_handle']} × {cfg['venue_handle']}" if cfg.get("venue_handle") else cfg["artist_handle"]

    html = f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"/><style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {w}px; height: {h}px; overflow: hidden;
    background: #040507; color: #F5F1E8;
    font-family: "Helvetica Neue", -apple-system, BlinkMacSystemFont, sans-serif;
    position: relative;
  }}
  .hero-photo {{
    position: absolute; inset: 0; width: 100%; height: 100%;
    object-fit: cover; object-position: 50% 18%;
    filter: contrast(1.16) brightness(0.92);
  }}
  .grade {{
    position: absolute; inset: 0;
    background:
      radial-gradient(circle at 50% 28%, rgba(245,158,11,0.14) 0%, transparent 52%),
      linear-gradient(180deg, rgba(4,5,7,0.62) 0%, rgba(4,5,7,0.08) 22%, rgba(4,5,7,0.12) 48%, rgba(4,5,7,0.88) 76%, rgba(4,5,7,0.98) 100%);
  }}
  .grain {{
    position: absolute; inset: 0; opacity: 0.14; pointer-events: none;
    background-image: radial-gradient(rgba(255,245,220,0.28) 0.7px, transparent 0.7px);
    background-size: 5px 5px; mix-blend-mode: overlay;
  }}
  .frame {{ position: absolute; inset: 34px; border: 1.5px solid rgba(245,158,11,0.38); pointer-events: none; }}
  .wrap {{
    position: relative; z-index: 10; width: 100%; height: 100%;
    display: flex; flex-direction: column; justify-content: space-between;
    padding: {pad_top}px 68px {pad_bot}px 68px;
  }}
  .top-bar {{
    display: flex; align-items: center; justify-content: space-between;
    border-top: 2px solid rgba(245,241,232,0.25); border-bottom: 2px solid rgba(245,241,232,0.25);
    padding: 14px 4px; font-family: "Courier New", ui-monospace, monospace;
    font-size: 22px; font-weight: 700; letter-spacing: 4px; text-transform: uppercase; color: #FDE68A;
  }}
  .bot {{ display: flex; flex-direction: column; align-items: center; text-align: center; }}
  .logo-glow {{
    width: {logo_sz}px; height: {logo_sz}px; object-fit: contain;
    filter: drop-shadow(0 0 28px rgba(245,158,11,0.75)); margin-bottom: 14px;
  }}
  .kicker {{
    font-family: "Courier New", ui-monospace, monospace; font-size: 24px; font-weight: 700;
    letter-spacing: 7px; text-transform: uppercase; color: #F59E0B; margin-bottom: 8px;
  }}
  .title {{
    font-size: {title_sz}px; font-weight: 900; line-height: 0.88; letter-spacing: -4px;
    text-transform: uppercase; color: #F7F3EA; text-shadow: 0 14px 44px rgba(0,0,0,0.9);
  }}
  .sub {{
    margin-top: 16px; font-family: "Courier New", ui-monospace, monospace;
    font-size: 23px; font-weight: 700; letter-spacing: 5px; text-transform: uppercase;
    color: rgba(245,241,232,0.88);
  }}
  .date-row {{
    margin-top: 26px; width: 100%; display: flex; align-items: stretch; justify-content: center;
    border: 2px solid rgba(245,158,11,0.75); background: rgba(8,9,13,0.84);
  }}
  .d-cell {{
    flex: 1; padding: 18px 14px; display: flex; flex-direction: column; justify-content: center;
    border-right: 1px solid rgba(245,158,11,0.35);
  }}
  .d-cell:last-child {{ border-right: none; }}
  .d-lbl {{
    font-family: "Courier New", ui-monospace, monospace; font-size: 16px; letter-spacing: 3px;
    color: #F59E0B; text-transform: uppercase; font-weight: 700;
  }}
  .d-val {{ font-size: 30px; font-weight: 900; letter-spacing: 0.5px; color: #FFFFFF; margin-top: 4px; }}
  .cta {{
    margin-top: 22px; width: 100%;
    background: linear-gradient(135deg, #F59E0B 0%, #D97706 100%);
    color: #07080B; font-size: 24px; font-weight: 900; letter-spacing: 2.2px;
    padding: 18px 20px; text-transform: uppercase;
  }}
  .handles {{
    margin-top: 14px; font-family: "Courier New", ui-monospace, monospace;
    font-size: 20px; font-weight: 700; letter-spacing: 3.5px;
    color: rgba(245,241,232,0.72); text-transform: uppercase;
  }}
</style></head><body>
  <img class="hero-photo" src="data:image/jpeg;base64,{b64(portrait_path)}" />
  <div class="grade"></div><div class="grain"></div><div class="frame"></div>
  <div class="wrap">
    <div class="top-bar"><span>{escape(city_line)}</span><span>LIVE AT {escape(cfg['venue'])}</span></div>
    <div class="bot">
      <img class="logo-glow" src="data:image/png;base64,{b64(LOGO_GOLD)}" />
      <div class="kicker">{escape(cfg['venue_tagline'])}</div>
      <div class="title">{escape(cfg['artist'])}</div>
      <div class="sub">{escape(cfg['rig_line'])} · {escape(cfg['set_label'])}</div>
      <div class="date-row">
        <div class="d-cell"><div class="d-lbl">DATE</div><div class="d-val">{escape(cfg['date'])}</div></div>
        <div class="d-cell"><div class="d-lbl">TIME</div><div class="d-val">{escape(cfg['time'])}</div></div>
        <div class="d-cell"><div class="d-lbl">VENUE</div><div class="d-val">{escape(cfg['venue'])}</div></div>
      </div>
      <div class="cta">COMMENT "{escape(cfg['keyword'])}" FOR VIP INVITE · {escape(cfg['address'])}</div>
      <div class="handles">{escape(handles)}</div>
    </div>
  </div>
</body></html>"""

    tmp = f"/tmp/tour_flyer_{w}x{h}.html"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(html)
    subprocess.run([
        CHROME, "--headless=new", "--disable-gpu", "--no-sandbox",
        "--hide-scrollbars", "--force-device-scale-factor=1",
        "--user-data-dir=/tmp/chrome-pdf-profile",
        f"--window-size={w},{h}", f"--screenshot={out_png}", f"file://{tmp}",
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def prep_clip(src: str, dest: str, start: float, duration: float) -> None:
    subprocess.run([
        "ffmpeg", "-y", "-ss", str(start), "-t", str(duration), "-i", src, "-an",
        "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,eq=contrast=1.08:saturation=0.95",
        "-c:v", "libx264", "-g", "30", "-keyint_min", "30", "-pix_fmt", "yuv420p", "-crf", "17", dest,
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def prep_audio(src: str, dest: str, start: float = 0.0) -> None:
    subprocess.run([
        "ffmpeg", "-y", "-ss", str(start), "-t", "18.0", "-i", src, "-vn",
        "-af", "afade=t=in:st=0:d=0.5,afade=t=out:st=16.6:d=1.4,loudnorm=I=-14:TP=-1.5:LRA=9",
        "-c:a", "libmp3lame", "-b:a", "320k", dest,
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    ap = argparse.ArgumentParser(description="Render a 100% real-footage Genie Tour Reel + Brand Band Flyers")
    ap.add_argument("--config", help="Optional JSON show config file")
    ap.add_argument("--slug", default="", help="Folder slug (e.g. red-poppy-jan15)")
    ap.add_argument("--city", default="SAN FRANCISCO")
    ap.add_argument("--state", default="CA")
    ap.add_argument("--venue", default="LIVE VENUE")
    ap.add_argument("--venue-handle", default="")
    ap.add_argument("--venue-tagline", default="ONE NIGHT ONLY · LIVE PERFORMANCE")
    ap.add_argument("--address", default="")
    ap.add_argument("--date", default="FRI NIGHT")
    ap.add_argument("--date-short", default="")
    ap.add_argument("--day-eyebrow", default="THIS FRIDAY NIGHT")
    ap.add_argument("--time", default="8 PM – 12 AM")
    ap.add_argument("--keyword", default="SHOW")
    ap.add_argument("--portrait", default=os.path.join(DEFAULT_ASSETS, "tagux_portrait.jpg"))
    ap.add_argument("--clip1", default=os.path.join(DEFAULT_ASSETS, "live_bvsc.mp4"))
    ap.add_argument("--clip2", default=os.path.join(DEFAULT_ASSETS, "live_cure.mp4"))
    ap.add_argument("--clip3", default=os.path.join(DEFAULT_ASSETS, "live_sade.mp4"))
    ap.add_argument("--audio", default=os.path.join(DEFAULT_ASSETS, "soundtrack_gmix.mp3"))
    ap.add_argument("--audio-start", type=float, default=0.0)
    ap.add_argument("--no-open", action="store_true", help="Do not auto-open QuickTime after render")
    args = ap.parse_args()

    cfg = {
        "artist": "THE GENIE",
        "artist_handle": "@THEGENIEMUSIC",
        "city": args.city,
        "state": args.state,
        "venue": args.venue,
        "venue_handle": args.venue_handle,
        "venue_tagline": args.venue_tagline,
        "address": args.address,
        "date": args.date,
        "date_short": args.date_short or args.date,
        "day_eyebrow": args.day_eyebrow,
        "time": args.time,
        "keyword": args.keyword,
        "rig_line": "GUITAR · SYNTH · TURNTABLES",
        "set_label": "G-MIX LIVE",
        "set_sub": "RAW HYBRID PERFORMANCE",
    }
    if args.config:
        with open(args.config, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))

    slug = args.slug or cfg.get("slug") or re.sub(r"[^a-z0-9-]+", "-", f"{cfg['venue']}-{cfg['date']}".lower()).strip("-")
    show_dir = os.path.join(STUDIO, "shows", slug)
    assets_dir = os.path.join(show_dir, "assets")
    export_dir = os.path.join(EXPORTS_ROOT, slug)
    icloud_dir = os.path.join(ICLOUD_ROOT, slug)
    os.makedirs(assets_dir, exist_ok=True)
    os.makedirs(export_dir, exist_ok=True)
    os.makedirs(icloud_dir, exist_ok=True)

    # 1. Stage brand portrait, logo, 3 real live clips, and audio
    shutil.copy2(args.portrait, os.path.join(assets_dir, "portrait.jpg"))
    shutil.copy2(LOGO_GOLD, os.path.join(assets_dir, "genie_symbol_amber.png"))

    for idx, (src, dur) in enumerate([(args.clip1, 4.2), (args.clip2, 4.2), (args.clip3, 4.0)], 1):
        dst = os.path.join(assets_dir, f"clip{idx}.mp4")
        if os.path.dirname(os.path.abspath(src)) == os.path.abspath(DEFAULT_ASSETS):
            shutil.copy2(src, dst)
        else:
            prep_clip(src, dst, 2.0, dur)

    audio_dst = os.path.join(assets_dir, "soundtrack_gmix.mp3")
    if os.path.abspath(args.audio) == os.path.abspath(os.path.join(DEFAULT_ASSETS, "soundtrack_gmix.mp3")) and args.audio_start == 0.0:
        shutil.copy2(args.audio, audio_dst)
    else:
        prep_audio(args.audio, audio_dst, args.audio_start)

    # 2. Generate matching 4:5 Feed & 9:16 Story Brand Band Flyers + End-Card JPG
    flyer_4x5 = os.path.join(export_dir, f"{slug}_Brand_Flyer_4x5_1080x1350.png")
    flyer_9x16 = os.path.join(export_dir, f"{slug}_Brand_Flyer_9x16_1080x1920.png")
    render_brand_flyer(cfg, os.path.join(assets_dir, "portrait.jpg"), 1080, 1350, flyer_4x5)
    render_brand_flyer(cfg, os.path.join(assets_dir, "portrait.jpg"), 1080, 1920, flyer_9x16)
    subprocess.run(["magick", flyer_4x5, "-quality", "92", os.path.join(assets_dir, "brand_band_flyer.jpg")], check=True)

    # 3. Populate HyperFrames template
    shutil.copy2(os.path.join(TMPL_DIR, "hyperframes.json"), os.path.join(show_dir, "hyperframes.json"))
    with open(os.path.join(TMPL_DIR, "index.html.tmpl"), "r", encoding="utf-8") as f:
        html = f.read()

    handles = f"{cfg['artist_handle']} × {cfg['venue_handle']}" if cfg.get("venue_handle") else cfg["artist_handle"]
    repl = {
        "{{ARTIST}}": escape(cfg["artist"]),
        "{{CITY}}": escape(cfg["city"]),
        "{{VENUE}}": escape(cfg["venue"]),
        "{{ADDRESS}}": escape(cfg["address"]),
        "{{DATE}}": escape(cfg["date"]),
        "{{DATE_SHORT}}": escape(cfg["date_short"]),
        "{{DAY_EYEBROW}}": escape(cfg["day_eyebrow"]),
        "{{TIME}}": escape(cfg["time"]),
        "{{RIG_LINE}}": escape(cfg["rig_line"]),
        "{{SET_LABEL}}": escape(cfg["set_label"]),
        "{{SET_SUB}}": escape(cfg["set_sub"]),
        "{{FINAL_HANDLE_LINE}}": escape(f'COMMENT "{cfg["keyword"]}" · {handles}'),
    }
    for k, v in repl.items():
        html = html.replace(k, v)
    with open(os.path.join(show_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(html)
    with open(os.path.join(show_dir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)

    # 4. Render 1080x1920 30fps MP4 with HyperFrames
    out_mp4 = os.path.join(export_dir, f"{slug}_REAL_Live_Reel_9x16.mp4")
    env = os.environ.copy()
    if os.path.isdir(NODE26_BIN):
        env["PATH"] = NODE26_BIN + ":" + env.get("PATH", "")
    subprocess.run(["hyperframes", "render", "--output", out_mp4, "--fps", "30"], cwd=show_dir, env=env, check=True)

    # 5. Sync all outputs to iCloud
    for fpath in (flyer_4x5, flyer_9x16, out_mp4):
        shutil.copy2(fpath, icloud_dir)

    if not args.no_open:
        subprocess.Popen(["open", "-a", "QuickTime Player", out_mp4])

    print(json.dumps({
        "ok": True,
        "slug": slug,
        "reel_mp4": out_mp4,
        "flyer_4x5": flyer_4x5,
        "flyer_9x16": flyer_9x16,
        "icloud_dir": icloud_dir,
    }, indent=2))


if __name__ == "__main__":
    main()
