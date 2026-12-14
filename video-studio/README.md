# The Genie — Reusable Tour & Show Video Studio (100% Real-Footage Template)

Permanent video & flyer production plumbing for all future Genie shows, tours, and music releases.

## Default Signature Template: `real-live-show` (Zero AI / Zero Cartoons)
Uses your **100% real pro photography (`@tagux`)**, **real live G-Mix performance clips** pulled via `@thegeniemusic` Instagram Graph API, your **Genie sunburst "G" symbol**, and **HyperFrames** deterministic 1080×1920 30fps rendering synced to your own G-Mix audio.

### Generate a Brand-New Tour Stop Reel + Matching 4:5 & 9:16 Flyers in 1 Command (~15s)
```bash
python3 /Users/genielove/GMixStudio/video-studio/render_tour_reel.py \
  --slug red-poppy-jan15 \
  --city "SAN FRANCISCO" --state "CA" \
  --venue "RED POPPY ARTHOUSE" --venue-handle "@REDPOPPYART" \
  --address "2698 FOLSOM ST" \
  --date "FRI JAN 15" --date-short "JAN 15" --day-eyebrow "THIS FRIDAY NIGHT" \
  --time "8 PM – 11 PM" --keyword "POPPY"
```
Outputs automatically to both `~/GMixStudio/exports/flyers/<slug>/` and iCloud `~/Documents/GMixStudio_Exports/<slug>/` (ready on iPhone/iPad!):
- `<slug>_REAL_Live_Reel_9x16.mp4` (`1080×1920`, `30fps`, `-14 LUFS` G-Mix audio)
- `<slug>_Brand_Flyer_4x5_1080x1350.png` (IG/FB Feed & Ads)
- `<slug>_Brand_Flyer_9x16_1080x1920.png` (IG/FB/TikTok/Snap Stories)

### Optional Plug-Ins (All Backed by GCP Secret Manager / ADC)
- **`ig_media_pull.py`** — Pull latest top-performing `@thegeniemusic` live Reels & photos via Instagram Graph API
- **`veo_animate.py`** — Optional Google Vertex AI Veo 3.1 image-to-video generator
- **`wan_animate.py`** — Optional Alibaba Cloud DashScope WAN / HappyWAN image-to-video generator
