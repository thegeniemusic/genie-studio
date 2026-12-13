#!/usr/bin/env python3
"""
Parses Apple Notes export (gmix_notes.txt) into GMix Studio's structured vault.json database:
  - sets (CMSE & Venue sets, lossless raw text + parsed song segments)
  - recipes (deduplicated Master G-Mix Repertoire with backing tracks, patches, lyrics, gig history)
  - patches (microKORG / hardware synth patch index ranked by real usage)
  - backlog (parsed from 'G-mixes to work on' & 'New songs to g-mix')
  - gigs (Business CRM pre-seeded from all 76 CMSE & Venue performances)
"""
import json
import os
import re
from collections import Counter, defaultdict
from datetime import datetime

RAW_PATH = "/Users/genielove/.gemini/antigravity-cli/brain/f953dfbe-fd67-4e78-a889-87b13198ca8a/scratch/gmix_notes.txt"
OUT_PATH = "/Users/genielove/GMixStudio/data/vault.json"

PATCH_RE = re.compile(r"\b([AB]-?\d{2})\s*([A-Za-z0-9’'&/\-\s]{2,28})?")
DIVIDER_RE = re.compile(r"^\s*[_—\-]{5,}\s*$")
LOOP_RE = re.compile(r"^(loop\s*\d|synth|lead|bass|pad|beat|drum|guitar|drop\s+[a-g]|capo|key|bpm)\b", re.I)

GENRE_KEYWORDS = {
    "Latin / Cumbia": ["cumbia", "celia", "buena vista", "mirlos", "bad bunny", "manu chao", "santana", "reggaeton", "latin", "sara hebe", "yaguaru", "tango", "salsa", "bachata", "maluma", "shakira", "selena"],
    "80s / New Wave": ["cure", "depeche", "smiths", "lauper", "new order", "talking heads", "tears for fears", "tainted love", "aha", "a-ha", "prince", "michael jackson", "billy jean", "billie jean", "blondie", "duran", "joy division", "police", "bowie"],
    "Rock / Alt": ["pink floyd", "radiohead", "foo fighters", "soundgarden", "nirvana", "beatles", "zeppelin", "hendrix", "sublime", "red hot", "pearl jam", "smashing", "strokes", "arctic", "beck", "weezer", "fleetwood"],
    "R&B / Soul / Funk": ["sade", "gambino", "redbone", "isley", "stevie", "marvin", "al green", "bill withers", "erykah", "d'angelo", "frank ocean", "anderson", "weeknd", "starboy", "amy winehouse", "curtis", "james brown", "funk", "soul"],
    "Electronic / Disco / House": ["daft punk", "satin jackets", "disclosure", "kaytranada", "chromeo", "parcels", "polo & pan", "rufus", "odesza", "justice", "santigold", "disco", "house", "techno", "trance"],
    "Reggae / World": ["bob marley", "marley", "reggae", "dub", "mayra andrade", "tribe called red", "afro", "burna", "wizkid", "fela"],
}


def parse_date(mod_str):
    # Example: Friday, September 11, 2026 at 6:29:58 PM
    clean = re.sub(r"\s+", " ", mod_str.replace("\u202f", " ")).strip()
    try:
        dt = datetime.strptime(clean, "%A, %B %d, %Y at %I:%M:%S %p")
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return "2025-01-01"


def infer_tags(text):
    low = text.lower()
    tags = []
    for tag, kws in GENRE_KEYWORDS.items():
        if any(kw in low for kw in kws):
            tags.append(tag)
    return tags or ["Hybrid G-Mix"]


def clean_client_name(title):
    t = title.strip()
    t = re.sub(r"^(An?|The)\s+", "", t, flags=re.I)
    t = re.sub(r"\b(CMSE|MSE)\b", "", t, flags=re.I)
    t = re.sub(r"\bg-?mix(ing)?(\s+set)?\*?\s*$", "", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" -–—*")
    return t or title.strip()


def extract_patches(lines):
    patches = []
    loops = []
    seen = set()
    for l in lines:
        s = l.strip()
        if not s:
            continue
        if LOOP_RE.match(s) or re.search(r"\b[AB]-?\d{2}\b", s):
            if len(s) < 90:
                loops.append(s)
        for m in PATCH_RE.finditer(s):
            code = m.group(1).replace("-", "").upper()
            desc = (m.group(2) or "").strip(" ,.-:()")
            # Stop desc before second patch code if on same line
            desc = re.split(r"\b[AB]-?\d{2}\b", desc)[0].strip(" ,.-:()")
            # Filter out false positives like A10 in lyrics if no synth word nearby
            if not re.match(r"^[AB][1-8][1-8]$", code):
                continue
            label = f"{code} {desc}".strip() if desc and len(desc) >= 3 else code
            if code not in seen:
                seen.add(code)
                patches.append(label)
    return patches, loops


def parse_segment(raw_seg):
    lines = [l.rstrip() for l in raw_seg.splitlines()]
    non_empty = [l.strip() for l in lines if l.strip()]
    if not non_empty:
        return None

    # Inspect first ~12 non-empty lines for patches/loops, backing track, and song title
    header_scan = non_empty[:14]
    patches, loops = extract_patches(header_scan)

    candidate_tracks = []
    lyric_start_idx = 0
    for i, l in enumerate(lines):
        s = l.strip()
        if not s:
            continue
        if len(candidate_tracks) < 3 and i < 20:
            if LOOP_RE.match(s) or re.search(r"\b[AB]-?\d{2}\b", s):
                lyric_start_idx = i + 1
                continue
            # Track line usually has "Artist - Title" or "(speed up)" / "(slow down)" / "(g-mix)"
            if ("-" in s or "–" in s or "speed up" in s.lower() or "slow down" in s.lower() or "g-mix" in s.lower()) and len(s) < 88:
                # Ignore chord lines or lyric hyphenated lines with lots of words
                if len(s.split()) <= 12 and not s.lower().startswith(("verse", "chorus", "[")):
                    candidate_tracks.append(s)
                    lyric_start_idx = i + 1
                    continue
        if len(candidate_tracks) >= 1 and len(s) > 0:
            break

    backing = ""
    vocal_song = ""
    tempo_cue = ""

    if len(candidate_tracks) >= 2:
        # Check if first has speed up / slow down or is paired backing
        backing = candidate_tracks[0]
        vocal_song = candidate_tracks[1]
    elif len(candidate_tracks) == 1:
        vocal_song = candidate_tracks[0]
    else:
        vocal_song = non_empty[0][:75]

    for src in (backing, vocal_song):
        if "speed up" in src.lower():
            tempo_cue = "Speed Up"
        elif "slow down" in src.lower():
            tempo_cue = "Slow Down"

    body_text = "\n".join(lines).strip()
    return {
        "title": vocal_song.strip(),
        "backing_track": backing.strip(),
        "tempo_cue": tempo_cue,
        "patches": patches,
        "loops": loops[:6],
        "notes_lyrics": body_text,
    }


def norm_key(s):
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def main():
    with open(RAW_PATH, "r", encoding="utf-8") as f:
        text = f.read()

    raw_blocks = [b for b in re.split(r"={40}\n(?=NOTE #)", text) if b.strip()]

    sets = []
    backlog = []
    gigs = []
    recipe_map = {}
    patch_counter = Counter()
    patch_names = defaultdict(Counter)
    patch_songs = defaultdict(set)

    for idx, block in enumerate(raw_blocks, start=1):
        lines = block.splitlines()
        hdr = lines[0]
        m_hdr = re.match(r"NOTE #(\d+) \| FOLDER: (.*?) \| TITLE: (.*?) \| MODIFIED: (.*)", hdr)
        if not m_hdr:
            continue
        note_num = int(m_hdr.group(1))
        folder = m_hdr.group(2).strip()
        title = m_hdr.group(3).strip()
        mod_str = m_hdr.group(4).strip()
        iso_date = parse_date(mod_str)
        body = "\n".join(lines[2:]).strip()

        # Backlog notes
        if "work on" in title.lower() or "new songs" in title.lower():
            tuning = ""
            for bl in body.splitlines():
                s = bl.strip()
                if not s or s.lower() in (title.lower(), "new songs to g-mix", "g-mixes to work on"):
                    continue
                if s.startswith("(") and s.endswith(")"):
                    tuning = s
                    continue
                backlog.append({
                    "id": f"bl_{len(backlog)+1}",
                    "song": s,
                    "source_note": title,
                    "tuning_cue": tuning,
                    "bpm": "",
                    "key": "",
                    "backing_idea": "",
                    "status": "Research",
                    "tags": infer_tags(s),
                })
                tuning = ""
            continue

        is_cmse = ("CMSE" in title.upper() or "MSE" in title.upper() or folder == "Crystal Mirror Space Experiences")
        category = "CMSE" if is_cmse else "Venue"
        client_name = clean_client_name(title)

        # Split body into song/mashup segments on ____ dividers
        raw_segs = []
        buf = []
        for l in body.splitlines():
            if DIVIDER_RE.match(l):
                if any(x.strip() for x in buf):
                    raw_segs.append("\n".join(buf))
                buf = []
            else:
                buf.append(l)
        if any(x.strip() for x in buf):
            raw_segs.append("\n".join(buf))

        segments = []
        for si, rs in enumerate(raw_segs):
            seg = parse_segment(rs)
            if not seg:
                continue
            # Skip pure header-only segment that just repeats note title
            if len(raw_segs) > 1 and norm_key(seg["title"]) == norm_key(title) and len(seg["notes_lyrics"].splitlines()) <= 3:
                continue
            seg_id = f"s{note_num}_g{si+1}"
            seg["id"] = seg_id
            segments.append(seg)

            # Count patches globally
            for pl in seg["patches"]:
                code = pl.split()[0]
                desc = " ".join(pl.split()[1:]).strip()
                patch_counter[code] += 1
                if desc:
                    patch_names[code][desc] += 1
                if seg["title"]:
                    patch_songs[code].add(seg["title"][:55])

            # Register into Master G-Mix Recipe Vault (filter out chord progressions & stray lyrics)
            is_chord_line = bool(re.match(r"^[A-G][#b]?(m|maj|min|dim|aug|sus|\d)*(\s*[-/]\s*[A-G][#b]?(m|maj|min|dim|aug|sus|\d)*)+(\s*\(x\d+\))?$", seg["title"].strip()))
            is_lyric_line = bool(re.match(r"^(and |but |oh |when |the sun|you |we |i |she |he |it )", seg["title"].strip(), re.I)) and (" - " not in seg["title"] and "- " not in seg["title"])
            is_set_header = "g-mix" in seg["title"].lower() and "set" in seg["title"].lower()
            has_dash = ("-" in seg["title"] or "–" in seg["title"] or bool(seg["backing_track"]))
            if has_dash and not is_chord_line and not is_lyric_line and not is_set_header and len(seg["title"]) >= 5 and norm_key(seg["title"]) != norm_key(title):
                # Clean backing track if it accidentally grabbed the set title
                bt_clean = seg["backing_track"]
                if "g-mix" in bt_clean.lower() and "set" in bt_clean.lower():
                    bt_clean = ""
                rk = norm_key(seg["title"])
                if rk not in recipe_map:
                    recipe_map[rk] = {
                        "id": f"rec_{len(recipe_map)+1}",
                        "title": seg["title"],
                        "backing_track": bt_clean,
                        "tempo_cue": seg["tempo_cue"],
                        "patches": list(seg["patches"]),
                        "loops": list(seg["loops"]),
                        "bpm": "",
                        "key": "",
                        "tags": infer_tags(seg["title"] + " " + bt_clean),
                        "notes_lyrics": seg["notes_lyrics"],
                        "used_in": [title],
                        "times_played": 1,
                        "last_played": iso_date,
                    }
                else:
                    rec = recipe_map[rk]
                    if title not in rec["used_in"]:
                        rec["used_in"].append(title)
                        rec["times_played"] += 1
                    if iso_date > rec["last_played"]:
                        rec["last_played"] = iso_date
                    if not rec["backing_track"] and bt_clean:
                        rec["backing_track"] = bt_clean
                    if not rec["tempo_cue"] and seg["tempo_cue"]:
                        rec["tempo_cue"] = seg["tempo_cue"]
                    for p in seg["patches"]:
                        if p not in rec["patches"]:
                            rec["patches"].append(p)
                    for lp in seg["loops"]:
                        if lp not in rec["loops"]:
                            rec["loops"].append(lp)
                    if len(seg["notes_lyrics"]) > len(rec["notes_lyrics"]):
                        rec["notes_lyrics"] = seg["notes_lyrics"]

        # Also catch any patch mentions anywhere in body
        for m in PATCH_RE.finditer(body):
            code = m.group(1).replace("-", "").upper()
            if re.match(r"^[AB][1-8][1-8]$", code):
                desc = (m.group(2) or "").strip(" ,.-:()")
                desc = re.split(r"\b[AB]-?\d{2}\b", desc)[0].strip(" ,.-:()")
                if code not in patch_counter:
                    patch_counter[code] += 1
                if desc and len(desc) >= 3:
                    patch_names[code][desc] += 1

        set_id = f"set_{note_num}"
        set_tags = infer_tags(title + " " + body[:1200])
        sets.append({
            "id": set_id,
            "title": title,
            "client_or_venue": client_name,
            "category": category,
            "date": iso_date,
            "apple_folder": folder,
            "tags": set_tags,
            "segment_count": len(segments),
            "segments": segments,
            "raw_text": body,
        })

        # Seed Business CRM Gig record
        gigs.append({
            "id": f"gig_{note_num}",
            "client": client_name,
            "gig_type": "CMSE Private Experience" if is_cmse else "Live Venue / Show",
            "date": iso_date,
            "status": "Completed",
            "fee": 0,
            "deposit_paid": False,
            "venue": "Crystal Mirror Space" if is_cmse else client_name,
            "linked_set_id": set_id,
            "client_vibe": ", ".join(set_tags),
            "notes": f"Imported from Apple Notes ({folder}) · {len(segments)} song blocks.",
        })

    # Sort newest first
    sets.sort(key=lambda x: x["date"], reverse=True)
    gigs.sort(key=lambda x: x["date"], reverse=True)
    recipes = sorted(recipe_map.values(), key=lambda x: (-x["times_played"], x["title"].lower()))

    patches = []
    for code, count in patch_counter.most_common():
        top_desc = patch_names[code].most_common(1)[0][0] if patch_names[code] else "Custom Synth Patch"
        patches.append({
            "code": code,
            "name": top_desc,
            "usage_count": count,
            "example_songs": sorted(list(patch_songs[code]))[:8],
        })

    vault = {
        "version": 1,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "stats": {
            "total_sets": len(sets),
            "cmse_sets": sum(1 for s in sets if s["category"] == "CMSE"),
            "venue_sets": sum(1 for s in sets if s["category"] == "Venue"),
            "total_recipes": len(recipes),
            "total_patches": len(patches),
            "total_backlog": len(backlog),
        },
        "sets": sets,
        "recipes": recipes,
        "patches": patches,
        "backlog": backlog,
        "gigs": gigs,
    }

    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(vault, f, indent=2, ensure_ascii=False)

    print("=== VAULT BUILT SUCCESSFULLY ===")
    for k, v in vault["stats"].items():
        print(f"  {k}: {v}")
    print("\nTop 10 Most-Played G-Mix Recipes:")
    for r in recipes[:10]:
        bt = f"  <--  {r['backing_track']}" if r["backing_track"] else ""
        print(f"  [{r['times_played']}x] {r['title']}{bt} | Patches: {', '.join(r['patches'][:3])}")
    print("\nTop 8 Synth Patches:")
    for p in patches[:8]:
        print(f"  {p['code']} {p['name']} ({p['usage_count']}x)")


if __name__ == "__main__":
    main()
