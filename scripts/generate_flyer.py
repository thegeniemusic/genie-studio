#!/usr/bin/env python3
"""
Generates high-impact Genie-branded Show / Release Flyers:
  - 1080x1350 PNG (Instagram / Facebook 4:5 Feed)
  - 1080x1920 PNG (Instagram Story / Reel Cover / TikTok / Snapchat 9:16)
Saves to ~/GMixStudio/exports/flyers/ and returns paths as JSON.
"""
import base64
import json
import os
import re
import subprocess
import sys
from html import escape

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
HOME = os.path.expanduser("~")
FLYER_DIR = os.path.join(HOME, "GMixStudio", "exports", "flyers")
LOGO_PATH = os.path.join(HOME, "GMixStudio", "assets", "genie_symbol_amber.png")


def safe_slug(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", (text or "Genie_Show").strip())
    return s.strip("_")[:56] or "Genie_Show"


def load_logo_b64() -> str:
    try:
        with open(LOGO_PATH, "rb") as f:
            return base64.b64encode(f.read()).decode("ascii")
    except Exception:
        return ""


def build_flyer_html(payload: dict, width: int, height: int) -> str:
    title = escape(payload.get("title", "THE GENIE LIVE"))
    date_str = escape(payload.get("date", "UPCOMING SHOW"))
    venue = escape(payload.get("venue", "SAN FRANCISCO"))
    subtitle = escape(payload.get("subtitle", "G-MIX HYBRID LIVE SET · GUITAR · SYNTH · TURNTABLES"))
    cta = escape(payload.get("cta", "COMMENT 'SHOW' FOR AUTOMATED VIP INVITE & LINK"))
    logo_b64 = load_logo_b64()
    is_tall = height > 1500
    logo_sz = 340 if is_tall else 270
    title_sz = 92 if is_tall else 78
    pad_y = 140 if is_tall else 90

    return f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"/>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {width}px; height: {height}px; overflow: hidden;
    background: radial-gradient(circle at 50% 34%, #261E0F 0%, #101219 46%, #07080B 100%);
    color: #F8FAFC;
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Helvetica Neue", sans-serif;
    display: flex; flex-direction: column; justify-content: space-between; align-items: center;
    padding: {pad_y}px 76px;
    text-align: center;
    position: relative;
  }}
  .frame {{
    position: absolute; inset: 34px; border: 2px solid rgba(245,158,11,0.38);
    border-radius: 32px; pointer-events: none;
  }}
  .eyebrow {{
    font-size: 26px; font-weight: 800; letter-spacing: 8px; text-transform: uppercase;
    color: #F59E0B;
  }}
  .logo {{
    width: {logo_sz}px; height: {logo_sz}px; object-fit: contain;
    filter: drop-shadow(0 0 42px rgba(245,158,11,0.52));
    margin: 22px 0;
  }}
  .title {{
    font-size: {title_sz}px; font-weight: 900; line-height: 1.03; letter-spacing: -2px;
    background: linear-gradient(180deg, #FFFFFF 0%, #FDE68A 100%);
    -webkit-background-clip: text; -webkit-text-fill-color: transparent;
    max-width: 920px;
  }}
  .sub {{
    margin-top: 22px; font-size: 26px; font-weight: 600; letter-spacing: 3px;
    color: #CBD5E1; text-transform: uppercase;
  }}
  .pill-box {{
    margin-top: 34px; display: inline-flex; flex-direction: column; gap: 10px;
    background: rgba(20, 23, 32, 0.85); border: 2px solid rgba(245,158,11,0.55);
    padding: 26px 48px; border-radius: 22px;
  }}
  .date {{ font-size: 42px; font-weight: 900; color: #F59E0B; letter-spacing: 1px; }}
  .venue {{ font-size: 32px; font-weight: 700; color: #F8FAFC; }}
  .cta {{
    width: 100%; background: linear-gradient(135deg, #F59E0B, #D97706);
    color: #090A0E; font-size: 26px; font-weight: 900; letter-spacing: 1px;
    padding: 24px 32px; border-radius: 18px; text-transform: uppercase;
  }}
</style></head>
<body>
  <div class="frame"></div>
  <div class="eyebrow">THE GENIE PRESENTS</div>
  <div style="display:flex;flex-direction:column;align-items:center;">
    {f'<img class="logo" src="data:image/png;base64,{logo_b64}" />' if logo_b64 else ''}
    <div class="title">{title}</div>
    <div class="sub">{subtitle}</div>
    <div class="pill-box">
      <div class="date">{date_str}</div>
      <div class="venue">{venue}</div>
    </div>
  </div>
  <div class="cta">{cta}</div>
</body></html>"""


def render_png(html: str, width: int, height: int, out_path: str) -> None:
    tmp_html = f"/tmp/genie_flyer_{os.getpid()}_{width}x{height}.html"
    with open(tmp_html, "w", encoding="utf-8") as f:
        f.write(html)
    subprocess.run([
        CHROME, "--headless=new", "--disable-gpu", "--no-sandbox",
        "--hide-scrollbars", "--force-device-scale-factor=1",
        "--user-data-dir=/tmp/chrome-pdf-profile",
        f"--window-size={width},{height}",
        f"--screenshot={out_path}",
        f"file://{tmp_html}",
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def generate_flyers(payload: dict) -> dict:
    os.makedirs(FLYER_DIR, exist_ok=True)
    slug = safe_slug(payload.get("title", "Genie_Show"))
    feed_path = os.path.join(FLYER_DIR, f"{slug}_feed_1080x1350.png")
    story_path = os.path.join(FLYER_DIR, f"{slug}_story_1080x1920.png")
    render_png(build_flyer_html(payload, 1080, 1350), 1080, 1350, feed_path)
    render_png(build_flyer_html(payload, 1080, 1920), 1080, 1920, story_path)
    return {"ok": True, "feed_png": feed_path, "story_png": story_path}


def main():
    raw = sys.stdin.read().strip()
    payload = json.loads(raw) if raw else {}
    res = generate_flyers(payload)
    print(json.dumps(res))


if __name__ == "__main__":
    main()
