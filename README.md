# Genie Studio (GMix Studio)

Native macOS performance studio & owned Google Cloud marketing automation engine for **The Genie**.

## What's Inside

- **Native macOS Desktop App (`src/`, Zig 0.17.1 + Cocoa/WebKit)** — Fast native studio for G-Mix live sets, Song/Tab lookup, Live Stage Mode (`⌘L`), Mobile Wi-Fi Stage Reader (`/mobile`), microKORG synth patch lab, Media Crate (`yt-dlp` + `ffmpeg`), Clients & Gigs CRM, and the `Promote & Auto-DM` control center.
- **OpenTofu Google Cloud Marketing Stack (`infra/gcp-marketing/`)** — Serverless, zero-SaaS infrastructure on your own GCP project:
  - **Cloud Run** (scales to 0) for 24/7 Meta Webhooks & `/rsvp` VIP landing page
  - **Firestore** for active show/release campaigns, Comment-to-DM rules, deduplication, and VIP fan capture
  - **Secret Manager** for Meta (Facebook/Instagram), TikTok, and Snapchat OAuth credentials
  - **Cloud Storage** public HTTPS bucket for show flyers (4:5 & 9:16)
  - **Cloud Scheduler** for automated OAuth token refreshes
- **Cloud Run Marketing Engine (`cloud/marketing-engine/`)** — Handles Instagram Ad/Reel/Post Comment-to-DM, Story reply auto-DMs, automatic VIP email capture, multi-platform publishing (Instagram, Facebook Page, TikTok, Snapchat), and the Genie-branded `/rsvp` page.
- **Scripts (`scripts/`)** — Local build & bundle (`build_and_bundle.sh`), flyer studio (`generate_flyer.py`), PDF exporter (`export_pdf.py`), OAuth 2.0 & Secret Manager setup wizard (`social_oauth_setup.py`), and one-command deployer (`deploy_marketing_engine.sh`).

## Quick Start

### Build the Native macOS App
```bash
./scripts/build_and_bundle.sh
```

### Deploy the Owned GCP Marketing Engine & Connect Social OAuth
See [`infra/gcp-marketing/SETUP_OAUTH.md`](infra/gcp-marketing/SETUP_OAUTH.md).

> **Security:** Local client/gig vaults (`data/`), media (`media/`), exports (`exports/`), OpenTofu state/tfvars, and all OAuth secrets are strictly gitignored. Secrets live exclusively in **Google Cloud Secret Manager**.
