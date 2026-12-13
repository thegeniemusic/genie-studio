#!/usr/bin/env python3
"""
Automatic Song, Tablature, Sheet Music & Lyrics Lookup for GMix Studio.
Uses official/public JSON APIs (Songsterr, iTunes Search, LRCLIB) + verified deep links
for Ultimate Guitar, MuseScore, Musicnotes, and TuneBat.
"""
import json
import sys
import urllib.parse
import urllib.request

NOTE_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]


def midi_to_note(m):
    return NOTE_NAMES[m % 12]


def decode_tuning(midi_arr):
    if not midi_arr or len(midi_arr) < 4:
        return ""
    # Songsterr stores highest string first -> reverse to low-to-high (E A D G B E)
    low_to_high = [midi_to_note(m) for m in reversed(midi_arr)]
    s = " ".join(low_to_high)
    known = {
        "E A D G B E": "Standard (E A D G B E)",
        "D A D G B E": "Drop D (D A D G B E)",
        "Eb Ab Db Gb Bb Eb": "Half-Step Down (Eb Standard)",
        "D G C F A D": "D Standard (Whole Step Down)",
        "C G C F A D": "Drop C",
        "E A D G": "4-String Bass Standard (E A D G)",
        "D A D G": "4-String Bass Drop D",
    }
    return known.get(s, s)


def fetch_json(url, timeout=7):
    req = urllib.request.Request(url, headers={"User-Agent": "GMixStudio/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def clean_query(raw):
    # Strip speed/g-mix parentheticals so search matches canonical song
    import re
    q = re.sub(r"\((speed up|slow down|slow|latin g-mix|reggaeton g-mix|g-mix.*?)\)", "", raw, flags=re.I)
    q = q.replace("–", " ").replace("-", " ")
    q = re.sub(r"\s+", " ", q).strip()
    return q


def title_matches(query, candidate_title, candidate_artist=""):
    """Guard against fuzzy false-positive matches on obscure/unreleased tracks."""
    stop = {"the", "a", "an", "of", "in", "on", "to", "for", "and", "is", "my", "by", "ft", "feat"}
    q_words = {w for w in clean_query(query).lower().split() if len(w) > 2 and w not in stop}
    c_words = {w for w in clean_query(candidate_title + " " + candidate_artist).lower().split() if len(w) > 2 and w not in stop}
    if not q_words:
        return True
    overlap = len(q_words & c_words)
    # Require either >=2 overlapping content words or >=50% overlap on short queries
    return overlap >= 2 or (overlap >= 1 and len(q_words) <= 2)


def lookup(raw_query):
    query = clean_query(raw_query)
    q_enc = urllib.parse.quote(query)

    result = {
        "query": query,
        "exact_match": False,
        "artist": "",
        "title": raw_query,
        "album": "",
        "year": "",
        "genre": "",
        "duration": "",
        "tuning": "",
        "has_chords": False,
        "songsterr_id": None,
        "tracks": [],
        "lyrics": "",
        "links": {
            "songsterr_tab": f"https://www.songsterr.com/?pattern={q_enc}",
            "songsterr_chords": f"https://www.songsterr.com/?pattern={q_enc}",
            "ultimate_guitar": f"https://www.ultimate-guitar.com/search.php?search_type=title&value={q_enc}",
            "musescore": f"https://musescore.com/sheetmusic?text={q_enc}",
            "musicnotes": f"https://www.musicnotes.com/search/go?w={q_enc}",
            "tunebat": f"https://tunebat.com/Search?q={q_enc}",
        },
    }

    # 1. iTunes Search API (canonical metadata — only accept if title/artist actually match)
    try:
        it = fetch_json(f"https://itunes.apple.com/search?term={q_enc}&entity=song&limit=5")
        for top in it.get("results", []):
            if title_matches(query, top.get("trackName", ""), top.get("artistName", "")):
                result["exact_match"] = True
                result["artist"] = top.get("artistName", "")
                result["title"] = top.get("trackName", raw_query)
                result["album"] = top.get("collectionName", "")
                rel = top.get("releaseDate", "")
                result["year"] = rel[:4] if len(rel) >= 4 else ""
                result["genre"] = top.get("primaryGenreName", "")
                ms = top.get("trackTimeMillis") or 0
                if ms:
                    sec = ms // 1000
                    result["duration"] = f"{sec // 60}:{sec % 60:02d}"
                break
    except Exception:
        pass

    # 2. Songsterr Public API (exact interactive tabs, instrument tracks & guitar tuning!)
    try:
        st = fetch_json(f"https://www.songsterr.com/api/songs?pattern={q_enc}&size=5")
        if isinstance(st, list):
            for s0 in st:
                if not title_matches(query, s0.get("title", ""), s0.get("artist", "")):
                    continue
                result["exact_match"] = True
                sid = s0.get("songId")
                result["songsterr_id"] = sid
                result["has_chords"] = bool(s0.get("hasChords"))
                if not result["artist"]:
                    result["artist"] = s0.get("artist", "")
                if sid:
                    result["links"]["songsterr_tab"] = f"https://www.songsterr.com/a/wsa/song-tab-s{sid}"
                    result["links"]["songsterr_chords"] = f"https://www.songsterr.com/a/wsa/song-chords-s{sid}"
                tracks = []
                for tr in s0.get("tracks", [])[:10]:
                    inst = tr.get("instrument", "")
                    name = tr.get("name", "") or inst
                    tun = decode_tuning(tr.get("tuning"))
                    if not result["tuning"] and "guitar" in (inst + " " + name).lower() and tun:
                        result["tuning"] = tun
                    tracks.append({
                        "name": name,
                        "instrument": inst,
                        "tuning": tun,
                        "difficulty": tr.get("difficulty"),
                    })
                result["tracks"] = tracks
                break
    except Exception:
        pass

    # 3. LRCLIB Public API (clean full lyrics — verified match)
    try:
        lrc = fetch_json(f"https://lrclib.net/api/search?q={q_enc}")
        if isinstance(lrc, list):
            for item in lrc:
                if not title_matches(query, item.get("trackName", ""), item.get("artistName", "")):
                    continue
                pl = (item.get("plainLyrics") or "").strip()
                if len(pl) > 80:
                    result["lyrics"] = pl
                    break
    except Exception:
        pass

    return result


if __name__ == "__main__":
    raw = " ".join(sys.argv[1:]).strip() if len(sys.argv) > 1 else ""
    if not raw:
        raw = sys.stdin.read().strip()
    print(json.dumps(lookup(raw), ensure_ascii=False))
