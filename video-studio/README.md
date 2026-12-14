# The Genie — Reusable Tour & Show Video Studio (HyperFrames + Nano Banana + WAN)

Permanent video production plumbing for all future Genie shows, tours, and music releases.

## Stack
1. **Visual Keyframes:** Nano Banana (`image-generator`) 9:16 cinema plates (16mm CineStill 800T / Stanley Donwood aesthetic)
2. **Optional AI Motion Clips:** Alibaba Cloud DashScope **WAN / HappyWAN** (`wan_animate.py`, reads `alibaba-dashscope-api-key` strictly from **GCP Secret Manager**)
3. **Deterministic Cinema Compositor:** **HyperFrames** (`heygen-com/hyperframes`) + **GSAP 3.15** + **FFmpeg** — frame-accurate 1080×1920 MP4 rendering synced to authentic Genie WAV/MP3 masters.

## Render Any Show Short
```bash
export PATH="$HOME/.nvm/versions/node/v26.13.1/bin:$PATH"
cd /Users/genielove/GMixStudio/video-studio/shows/elixart-dec18
hyperframes preview    # Live interactive timeline scrub in browser
hyperframes render --output /Users/genielove/GMixStudio/exports/flyers/Elixart_Dec18_2026/05_TheGenie_Elixart_ViralShort_9x16.mp4
```

## Reuse for Future Tour Stops
Duplicate `shows/elixart-dec18/` into `shows/<new-city-date>/`, swap `assets/` + `meta.json` + text in `index.html`, and run `hyperframes render`.
