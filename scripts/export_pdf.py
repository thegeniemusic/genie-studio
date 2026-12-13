#!/usr/bin/env python3
"""
Generates clean, high-contrast printable PDFs for individual G-Mix Song Sheets or Full Sets.
Saves locally to ~/GMixStudio/exports/ AND copies to ~/Documents/GMixStudio_Exports/ (iCloud Drive)
so every PDF syncs automatically to iPhone/iPad Files app, and opens in macOS Preview.
"""
import base64
import json
import os
import re
import shutil
import subprocess
import sys
from html import escape

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
HOME = os.path.expanduser("~")
LOCAL_EXP = os.path.join(HOME, "GMixStudio", "exports")
ICLOUD_EXP = os.path.join(HOME, "Documents", "GMixStudio_Exports")
BRAND_SYMBOL_PATH = os.path.join(HOME, "GMixStudio", "assets", "genie_symbol_black.png")


def load_brand_logo_uri():
    try:
        with open(BRAND_SYMBOL_PATH, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")
        return f"data:image/png;base64,{b64}"
    except Exception:
        return ""

CHORD_LINE_RE = re.compile(
    r"^\s*([A-G][#b]?(?:m|maj|min|dim|aug|sus|add)?\d*(?:/[A-G][#b]?)?(?:\s+|\s*[-|]\s*|$)){2,}$"
)
TAB_LINE_RE = re.compile(r"^\s*[eBGDAE]\|[-0-9hpb/\\~x\s|]{4,}")
SECTION_RE = re.compile(r"^\s*\[.+\]\s*$")


def format_chart_html(raw_text):
    out = []
    for line in (raw_text or "").splitlines():
        e = escape(line)
        if SECTION_RE.match(line):
            out.append(f'<div class="sec-line">{e}</div>')
        elif TAB_LINE_RE.match(line):
            out.append(f'<div class="tab-line">{e}</div>')
        elif CHORD_LINE_RE.match(line) and len(line.strip()) < 72:
            out.append(f'<div class="chord-line">{e}</div>')
        else:
            out.append(f'<div class="lyr-line">{e if e else "&nbsp;"}</div>')
    return "".join(out)


def safe_filename(name):
    s = re.sub(r"[^A-Za-z0-9._\- ]+", "", name or "GMix_Sheet").strip()
    s = re.sub(r"\s+", "_", s)[:64]
    return s or "GMix_Sheet"


def build_html(payload):
    mode = payload.get("mode", "song")  # "song" or "set"
    title = payload.get("title", "GMix Performance Sheet")
    subtitle = payload.get("subtitle", "")
    items = payload.get("items", [])
    logo_uri = load_brand_logo_uri()
    logo_html = f'<img class="sh-logo" src="{logo_uri}" alt="The Genie" />' if logo_uri else ""

    blocks_html = []
    for idx, it in enumerate(items, 1):
        patches = it.get("patches") or []
        tracks = it.get("tracks") or []
        meta_pills = []
        if it.get("bpm"):
            meta_pills.append(f'<span class="pill">BPM: {escape(str(it["bpm"]))}</span>')
        if it.get("key"):
            meta_pills.append(f'<span class="pill">Key: {escape(str(it["key"]))}</span>')
        if it.get("tuning"):
            meta_pills.append(f'<span class="pill">Tuning: {escape(str(it["tuning"]))}</span>')
        if it.get("tempo_cue"):
            meta_pills.append(f'<span class="pill pill-amber">{escape(str(it["tempo_cue"]).upper())}</span>')
        if it.get("duration"):
            meta_pills.append(f'<span class="pill">{escape(str(it["duration"]))}</span>')

        patch_html = "".join(f'<span class="pill pill-amber">{escape(p)}</span>' for p in patches)
        tracks_html = ""
        if tracks:
            t_list = " · ".join(f'{escape(t.get("name",""))} ({escape(t.get("tuning",""))})' for t in tracks[:5])
            tracks_html = f'<div class="tracks-bar"><strong>Tab Instruments:</strong> {t_list}</div>'

        links = it.get("links") or {}
        links_html = ""
        if links.get("songsterr_tab"):
            links_html = (
                f'<div class="links-bar">Interactive Tab: {escape(links.get("songsterr_tab",""))} '
                f'&nbsp;|&nbsp; Sheet Music: {escape(links.get("musescore",""))}</div>'
            )

        brk = ' style="page-break-before: always;"' if (mode == "set" and idx > 1) else ""
        blocks_html.append(f'''
        <article class="song-sheet"{brk}>
          <div class="sheet-head">
            <div class="sh-text">
              <div class="sh-eyebrow">THE GENIE · GMIX STUDIO PERFORMANCE &amp; TAB SHEET {f"({idx}/{len(items)})" if len(items)>1 else ""}</div>
              <h1>{escape(it.get("title", title))}</h1>
              {f'<div class="backing">↳ Backing / Mashup: {escape(it["backing_track"])}</div>' if it.get("backing_track") else ""}
            </div>
            {logo_html}
          </div>
          <div class="pills-row">{"".join(meta_pills)} {patch_html}</div>
          {tracks_html}
          <div class="chart-body">{format_chart_html(it.get("notes_lyrics", ""))}</div>
          {links_html}
        </article>''')

    return f'''<!DOCTYPE html>
<html><head><meta charset="UTF-8"/><title>{escape(title)}</title>
<style>
  @page {{ size: 8.5in 11in; margin: 0.45in 0.52in; }}
  * {{ box-sizing: border-box; -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }}
  body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, sans-serif; color: #111827; font-size: 9.5pt; }}
  .sheet-head {{ display: flex; align-items: center; justify-content: space-between; gap: 14px; border-bottom: 2px solid #111827; padding-bottom: 8px; margin-bottom: 10px; }}
  .sh-text {{ min-width: 0; flex: 1; }}
  .sh-logo {{ width: 44px; height: 44px; object-fit: contain; flex-shrink: 0; }}
  .sh-eyebrow {{ font-size: 7.5pt; letter-spacing: 0.9px; font-weight: 700; color: #6B7280; }}
  h1 {{ font-size: 18pt; margin: 2px 0 3px 0; color: #0F172A; }}
  .backing {{ font-size: 10.5pt; font-weight: 700; color: #B45309; }}
  .pills-row {{ display: flex; flex-wrap: wrap; gap: 5px; margin-bottom: 8px; }}
  .pill {{ font-family: ui-monospace, Menlo, monospace; font-size: 8pt; font-weight: 700; padding: 2px 7px; border-radius: 4px; border: 1px solid #CBD5E1; background: #F8FAFC; color: #1E293B; }}
  .pill-amber {{ background: #FEF3C7; border-color: #D97706; color: #92400E; }}
  .tracks-bar {{ font-size: 8pt; color: #334155; background: #F1F5F9; padding: 5px 8px; border-radius: 4px; margin-bottom: 10px; }}
  .chart-body {{ font-family: ui-monospace, "SF Mono", Menlo, monospace; font-size: 9pt; line-height: 1.32; }}
  .sec-line {{ font-weight: 800; color: #0F172A; margin-top: 9px; margin-bottom: 2px; border-left: 3px solid #D97706; padding-left: 6px; }}
  .chord-line {{ font-weight: 800; color: #B45309; white-space: pre-wrap; margin-top: 3px; }}
  .lyr-line {{ white-space: pre-wrap; }}
  .tab-line {{ font-size: 8.2pt; color: #0F2942; font-weight: 600; white-space: pre; line-height: 1.18; }}
  .links-bar {{ margin-top: 14px; padding-top: 6px; border-top: 1px solid #E2E8F0; font-size: 7.4pt; color: #64748B; word-break: break-all; }}
</style></head><body>{"".join(blocks_html)}</body></html>'''


def main():
    raw = sys.stdin.read()
    payload = json.loads(raw)
    fname = safe_filename(payload.get("title", "GMix_Sheet")) + ".pdf"

    os.makedirs(LOCAL_EXP, exist_ok=True)
    tmp_html = f"/tmp/gmix_pdf_{os.getpid()}.html"
    local_pdf = os.path.join(LOCAL_EXP, fname)

    with open(tmp_html, "w", encoding="utf-8") as f:
        f.write(build_html(payload))

    subprocess.run([
        CHROME, "--headless=new", "--disable-gpu", "--no-sandbox",
        "--user-data-dir=/tmp/chrome-pdf-profile",
        "--no-pdf-header-footer",
        f"--print-to-pdf={local_pdf}",
        f"file://{tmp_html}",
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    icloud_pdf = ""
    try:
        os.makedirs(ICLOUD_EXP, exist_ok=True)
        icloud_pdf = os.path.join(ICLOUD_EXP, fname)
        shutil.copy2(local_pdf, icloud_pdf)
    except Exception:
        icloud_pdf = ""

    if payload.get("open_preview", True):
        subprocess.Popen(["open", local_pdf])

    print(json.dumps({
        "ok": True,
        "local_pdf": local_pdf,
        "icloud_pdf": icloud_pdf,
        "filename": fname,
    }))


if __name__ == "__main__":
    main()
