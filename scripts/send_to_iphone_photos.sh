#!/usr/bin/env bash
# ==============================================================================
# The Genie — Mac -> iPhone Photo Gallery Auto-Sync ("To_iPhone_Photos")
# ==============================================================================
# Sends any photo or video directly into macOS Photos (album: "From Mac" +
# Recents) so iCloud Photos syncs it straight into your iPhone Photo Gallery.
#
# Automatically checks video/image compatibility:
#   - Converts .mkv/.webm/.flv or non-iPhone-friendly MP4/MOV streams into
#     iPhone-native H.264 (avc1 + yuv420p + faststart + AAC) before importing.
#   - Converts .webp/.tiff images to high-quality PNG/JPG before importing.
#
# Usage:
#   1. Drop files into ~/Desktop/To_iPhone_Photos  (auto-synced by LaunchAgent)
#   2. Or run manually from Terminal:
#        send-to-phone /path/to/video.mp4 [/path/to/photo.png ...]
# ==============================================================================
set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"

WATCH_DIR="${TO_IPHONE_DIR:-$HOME/To_iPhone_Photos}"
SYNCED_DIR="$WATCH_DIR/Synced"
LOG_FILE="$HOME/Library/Logs/to-iphone-photos.log"
ALBUM_NAME="From Mac"
LOCK_DIR="/tmp/to_iphone_photos.lock"

mkdir -p "$WATCH_DIR" "$SYNCED_DIR" "$(dirname "$LOG_FILE")"

log() {
  printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LOG_FILE"
}

notify() {
  local title="$1"
  local msg="$2"
  osascript -e "display notification \"${msg//\"/\\\"}\" with title \"${title//\"/\\\"}\"" 2>/dev/null || true
}

wait_until_stable() {
  local f="$1"
  local prev=-1
  local cur=0
  local i=0
  while (( i < 30 )); do
    [[ -f "$f" ]] || return 1
    cur=$(stat -f%z "$f" 2>/dev/null || echo 0)
    if (( cur > 0 && cur == prev )); then
      return 0
    fi
    prev=$cur
    sleep 1
    ((i++))
  done
  return 0
}

prepare_for_iphone() {
  local src="$1"
  local ext_lower
  ext_lower="$(printf '%s' "${src##*.}" | tr '[:upper:]' '[:lower:]')"
  local base_no_ext
  base_no_ext="$(basename "${src%.*}")"
  local tmp_dir="/tmp/to_iphone_prep"
  mkdir -p "$tmp_dir"

  case "$ext_lower" in
    jpg|jpeg|png|heic|gif)
      printf '%s\n' "$src"
      return 0
      ;;
    webp|tif|tiff|bmp)
      local out_img="$tmp_dir/${base_no_ext}.png"
      if command -v magick >/dev/null 2>&1; then
        magick "$src" "$out_img"
      else
        sips -s format png "$src" --out "$out_img" >/dev/null
      fi
      printf '%s\n' "$out_img"
      return 0
      ;;
    mp4|mov|m4v)
      # Check if already iPhone/QuickTime-friendly (h264/avc1 or hevc/hvc1 + yuv420p)
      local vinfo
      vinfo="$(ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,codec_tag_string,pix_fmt -of csv=p=0 "$src" 2>/dev/null || true)"
      if [[ "$vinfo" == "h264,avc1,yuv420p"* || "$vinfo" == "hevc,hvc1,yuv420p"* ]]; then
        printf '%s\n' "$src"
        return 0
      fi
      local out_mp4="$tmp_dir/${base_no_ext}_iphone.mp4"
      log "Transcoding '$src' ($vinfo) -> iPhone-native H.264 MP4..."
      ffmpeg -y -i "$src" \
        -c:v libx264 -preset fast -crf 17 -pix_fmt yuv420p -tag:v avc1 \
        -c:a aac -b:a 256k -ar 44100 \
        -movflags +faststart \
        "$out_mp4" >/dev/null 2>&1
      printf '%s\n' "$out_mp4"
      return 0
      ;;
    mkv|webm|flv|avi)
      local out_mp4="$tmp_dir/${base_no_ext}_iphone.mp4"
      log "Converting '$src' -> iPhone-native H.264 MP4..."
      ffmpeg -y -i "$src" \
        -c:v libx264 -preset fast -crf 17 -pix_fmt yuv420p -tag:v avc1 \
        -c:a aac -b:a 256k -ar 44100 \
        -movflags +faststart \
        "$out_mp4" >/dev/null 2>&1
      printf '%s\n' "$out_mp4"
      return 0
      ;;
    *)
      return 1
      ;;
  esac
}

import_into_photos() {
  local file_to_import="$1"
  osascript - "$file_to_import" "$ALBUM_NAME" <<'APPLESCRIPT'
on run argv
  set p to item 1 of argv
  set albumName to item 2 of argv
  set mediaFile to POSIX file p
  tell application "Photos"
    if not (exists album albumName) then
      make new album named albumName
    end if
    set targetAlbum to album albumName
    set importedItems to import {mediaFile} into targetAlbum skip check duplicates yes
    return (count of importedItems)
  end tell
end run
APPLESCRIPT
}

process_file() {
  local src="$1"
  local move_after="$2"
  local fname
  fname="$(basename "$src")"

  # Ignore hidden files, temp files, directories, and Synced/
  [[ -f "$src" ]] || return 0
  [[ "$fname" == .* || "$fname" == *.part || "$fname" == *.crdownload || "$fname" == *.tmp ]] && return 0

  wait_until_stable "$src" || return 0

  local ready_file
  if ! ready_file="$(prepare_for_iphone "$src")"; then
    log "Skipped unsupported file type: $fname"
    return 0
  fi

  log "Importing into Apple Photos ($ALBUM_NAME): $fname"
  local count
  if count="$(import_into_photos "$ready_file" 2>>"$LOG_FILE")"; then
    log "Imported OK ($count item): $fname"
    echo "[OK] Sent to iPhone Photos (album '$ALBUM_NAME'): $fname"
    notify "Synced to iPhone Photos" "$fname → album '$ALBUM_NAME'"
    if [[ "$ready_file" != "$src" ]]; then
      rm -f "$ready_file"
    fi
    if [[ "$move_after" == "1" ]]; then
      local dest="$SYNCED_DIR/$fname"
      if [[ -e "$dest" ]]; then
        dest="$SYNCED_DIR/$(date '+%Y%m%d_%H%M%S')_$fname"
      fi
      mv "$src" "$dest"
    fi
  else
    log "ERROR importing $fname"
    echo "[ERR] Failed importing $fname (see $LOG_FILE)" >&2
    return 1
  fi
}

# Mode A: Explicit file arguments -> CLI mode (do NOT move original file!)
if (( $# > 0 )); then
  for arg in "$@"; do
    abs_arg="$(cd "$(dirname "$arg")" && pwd)/$(basename "$arg")"
    process_file "$abs_arg" "0"
  done
  exit 0
fi

# Mode B: Watch folder mode -> acquire simple lock so overlapping events don't collide
if ! mkdir "$LOCK_DIR" 2>/dev/null; then
  exit 0
fi
trap 'rmdir "$LOCK_DIR" 2>/dev/null || true' EXIT

shopt -s nullglob
for f in "$WATCH_DIR"/*; do
  [[ -f "$f" ]] || continue
  process_file "$f" "1" || true
done
