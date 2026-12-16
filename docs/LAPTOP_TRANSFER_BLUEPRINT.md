# The Genie — Transferable Social Media, Ads MCP & Cloud Blueprint

> **Zero-Secret Document:** Contains public identifiers, URLs, architecture, scopes, and commands only. Every OAuth client secret, API key, and access token is stored strictly in **Google Cloud Secret Manager** (`my-ai-project-516923`).

---

## 1. Architecture Overview (Why Transferring to a New Laptop Takes ~10 Minutes)

Everything stateful lives in **your own Google Cloud project (`my-ai-project-516923`)** and **GitHub (`thegeniemusic/genie-studio`)** — nothing critical is locked to a single laptop:

```text
┌─────────────────────────────────────────────────────────────────────────┐
│ ANY MAC LAPTOP (Orca / Antigravity + GMix Studio)                       │
│  ├─ ~/.gemini/config/mcp_config.json                                    │
│  │   ├─ salsa            (mcp-remote -> https://cloud.salsas.io/mcp)    │
│  │   ├─ google-workspace (uvx workspace-mcp: Gmail + Drive)             │
│  │   ├─ meta-ads         (~/GMixStudio/mcp/meta_ads_mcp.py, stdio)      │
│  │   └─ tiktok-ads       (~/GMixStudio/mcp/tiktok_ads_mcp.py, stdio)    │
│  ├─ ~/.gemini/config/skills/social-media-setup/SKILL.md                 │
│  ├─ ~/.gmixstudio/marketing.json (ONLY project_id + service_url)        │
│  └─ /Applications/GMixStudio.app (rebuilt from Zig source in ~5s)       │
└──────────────────────────┬──────────────────────────────────────────────┘
                           │ gcloud auth (thegeniemusic@gmail.com)
                           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ GOOGLE CLOUD PROJECT: my-ai-project-516923 (us-west1, OpenTofu IaC)     │
│  ├─ Secret Manager (23 secrets — single vault for ALL platform tokens)  │
│  ├─ Cloud Run: genie-marketing-engine                                   │
│  │   └─ https://genie-marketing-engine-fqmwj3x4ba-uw.a.run.app          │
│  │       ├─ / & /rsvp       (Branded Genie VIP + Zip Code capture)      │
│  │       ├─ /webhook/meta   (IG/FB Comment-to-DM & Story replies)       │
│  │       ├─ /api/fans       (Geo-filtered Firestore fan query)          │
│  │       ├─ /api/campaigns, /api/upload-flyer, /api/publish             │
│  │       └─ /cron/tick      (Cloud Scheduler every 6h token refresh)    │
│  ├─ Firestore Native DB     (vip_fans, show_campaigns)                  │
│  ├─ GCS Public Bucket       (my-ai-project-516923-genie-flyers-744cdf)  │
│  └─ Vertex AI               (veo-3.1-fast-generate-001 image-to-video)  │
└─────────────────────────────────────────────────────────────────────────┘
```

### Private Local Data NOT in Public GitHub (Transfer via iCloud Drive / AirDrop)
Because `https://github.com/thegeniemusic/genie-studio` is a **public repo**, `.gitignore` intentionally excludes private gig data and heavy media:
- `~/GMixStudio/data/vault.json` (your 303+ GMix recipes & gig sets — copy via AirDrop/iCloud)
- `~/GMixStudio/media/` (downloaded MP3/WAV Media Crate tracks)
- `~/Documents/GMixStudio_Exports/` (already synced via **iCloud Drive Documents**, including `Elixart_Dec18_2026/09_TheGenie_Elixart_SilverSequin_Reel_HQ_Master.mp4`)

---

## 2. Google Stack (GCP, OpenTofu, Cloud Run, Vertex AI, Gmail & Drive MCP)

### 2.1 Google Cloud Project & Deployed Resources
| Resource | Value |
| :--- | :--- |
| **Google Account** | `thegeniemusic@gmail.com` |
| **GCP Project ID** | `my-ai-project-516923` (Project Number `108708164290`, Name: `My AI Project`) |
| **Region** | `us-west1` |
| **IaC Source** | `~/GMixStudio/infra/gcp-marketing/` (`main.tf`, `variables.tf`, `outputs.tf`, `versions.tf`) |
| **Deploy Script** | `~/GMixStudio/scripts/deploy_marketing_engine.sh my-ai-project-516923 us-west1` |
| **Service Account** | `genie-marketing-bot@my-ai-project-516923.iam.gserviceaccount.com` |
| **Cloud Run Service** | `genie-marketing-engine` → `https://genie-marketing-engine-fqmwj3x4ba-uw.a.run.app` |
| **Public Flyers GCS Bucket** | `gs://my-ai-project-516923-genie-flyers-744cdf` |
| **Cloud Scheduler Job** | `genie-marketing-daily-tick` (`0 */6 * * *`, `us-west1`, `ENABLED`) |
| **Enabled GCP APIs** | `run`, `firestore`, `secretmanager`, `storage`, `cloudscheduler`, `artifactregistry`, `cloudbuild`, `iam`, `aiplatform` |

### 2.2 Complete GCP Secret Manager Inventory (23 Slots)
Every secret below is defined in `infra/gcp-marketing/main.tf` and stored strictly in GCP Secret Manager:

| Platform | Secret Name | Current Status | Purpose |
| :--- | :--- | :---: | :--- |
| **Core** | `gmix-api-key` | **SET** | Authenticates GMix Studio → Cloud Run (`X-GMix-Key`) |
| **Google MCP** | `google-workspace-oauth-client-id` | **SET** | Gmail/Drive `workspace-mcp` OAuth Client ID |
| **Google MCP** | `google-workspace-oauth-client-secret` | **SET** | Gmail/Drive `workspace-mcp` OAuth Client Secret |
| **Meta** | `meta-app-id` | **SET** | Meta App `1147558734726412` |
| **Meta** | `meta-app-secret` | **SET** | Meta App Secret (used to exchange long-lived tokens) |
| **Meta** | `meta-page-access-token` | **SET** | Never-expiring FB Page + IG token (`expires_at: 0`) |
| **Meta** | `meta-page-id` | **SET** | `64974114884` (`The Genie`) |
| **Meta** | `meta-ig-account-id` | **SET** | `17841400126577103` (`@thegeniemusic`) |
| **Meta** | `meta-webhook-verify-token` | **SET** | Handshake token for `/webhook/meta` |
| **Meta Ads** | `meta-ads-access-token` | **SET** | Never-expiring Marketing API token (`ads_management`, `ads_read`) |
| **Meta Ads** | `meta-ad-account-id` | **SET** | `act_41413501` (`Genie Love`) |
| **TikTok Organic** | `tiktok-client-key` | Slot Ready | `developers.tiktok.com` Login Kit + Content Posting API |
| **TikTok Organic** | `tiktok-client-secret` | Slot Ready | `developers.tiktok.com` App Secret |
| **TikTok Organic** | `tiktok-refresh-token` | Slot Ready | Auto-refreshed every 6h by Cloud Scheduler |
| **TikTok Ads** | `tiktok-ads-app-id` | Slot Ready | `business-api.tiktok.com` Marketing API App ID |
| **TikTok Ads** | `tiktok-ads-secret` | Slot Ready | `business-api.tiktok.com` App Secret |
| **TikTok Ads** | `tiktok-ads-access-token` | Slot Ready | Marketing API v1.3 `Access-Token` header |
| **TikTok Ads** | `tiktok-advertiser-id` | Slot Ready | Numeric `aadvid` from `ads.tiktok.com` |
| **Snapchat** | `snapchat-client-id` | Slot Ready | `business.snapchat.com` OAuth App Client ID |
| **Snapchat** | `snapchat-client-secret` | Slot Ready | `business.snapchat.com` OAuth App Secret |
| **Snapchat** | `snapchat-refresh-token` | Slot Ready | Auto-refreshed every 6h by Cloud Scheduler |
| **Snapchat** | `snapchat-profile-id` | Slot Ready | Snapchat Public Profile ID |
| **Alibaba WAN** | `alibaba-dashscope-api-key` | Slot Ready | DashScope WAN / HappyWAN (`video-studio/wan_animate.py`) |

### 2.3 Gmail & Google Drive MCP (`google-workspace`)
- **Command:** `/opt/homebrew/bin/uvx workspace-mcp --single-user --tools gmail drive`
- **Account:** `thegeniemusic@gmail.com`
- **OAuth App:** Personal Google Cloud Desktop OAuth Client (stored in GCP Secret Manager under `google-workspace-oauth-client-id` & `google-workspace-oauth-client-secret`; reconstructed automatically by `bootstrap_new_mac.sh`).
- **Allowed Local Dirs:** `$HOME/Documents:$HOME/Downloads:$HOME/Desktop`
- **Known Gotcha:** Google Cloud Testing-mode OAuth apps expire refresh tokens every **~7 days**. When an agent reports expired auth, click the popped Chrome consent link (~10 seconds) to refresh.

---

## 3. Meta Stack (Facebook + Instagram + Owned `meta-ads` MCP)

### 3.1 Live Account & App Identifiers
| Entity | Identifier / URL |
| :--- | :--- |
| **Meta Developer App** | `Genie Studio Promo` · App ID: `1147558734726412` |
| **Meta Business Portfolio** | `thegeniemusic` · Business ID: `1892224764157178` |
| **Meta App Dashboard** | `https://developers.facebook.com/apps/1147558734726412/use_cases/?business_id=1892224764157178` |
| **Facebook Page** | `The Genie` · Page ID: `64974114884` |
| **Instagram Professional Account** | `@thegeniemusic` · IG User ID: `17841400126577103` |
| **Meta Ad Account** | `Genie Love` · Ad Account ID: `act_41413501` |
| **Ads Manager URL** | `https://adsmanager.facebook.com/adsmanager/manage/ads?act=41413501` |

### 3.2 Two Separate Meta Tokens (Why Both Exist)
1. **Page + IG Content/DM Token (`meta-page-access-token`, never expires):**
   - Powers Cloud Run (`/webhook/meta`, IG Graph media pull `video-studio/ig_media_pull.py`, organic posting, and Comment-to-DM).
   - **Active scopes:** `business_management`, `instagram_basic`, `pages_manage_metadata`, `pages_messaging`, `pages_show_list`, `public_profile`, `whatsapp_business_messaging`.
   - **To unlock full auto-posting & live IG Comment-to-DM:** In Meta App → **Use cases** → Customize *Manage everything on your Page* & *Manage messaging & content on Instagram* → add `pages_manage_posts`, `instagram_content_publish`, `instagram_manage_comments`, `instagram_manage_messages` → generate token in Graph API Explorer → run:
     ```bash
     python3 ~/GMixStudio/scripts/social_oauth_setup.py --project my-ai-project-516923 --meta-token
     ```
     *(Why `--meta-token` instead of `--meta` browser OAuth? Meta Business Login rejects raw scope strings with `Invalid Scopes` or `Can't load URL` unless a Business Login `config_id` + App Domain is pre-configured. Graph API Explorer + `--meta-token` bypasses that cleanly and automatically upgrades your token into a **never-expiring Page token**!)*
2. **Marketing API Ads Token (`meta-ads-access-token`, never expires):**
   - Powers the local owned **`meta-ads` MCP server** (`~/GMixStudio/mcp/meta_ads_mcp.py`).
   - **Setup path:** Meta App → **Use cases → Add use cases → Create & manage ads with Marketing API** → **Customize → Tools** (left sidebar) → check `ads_management` + `ads_read` → **Get Token** → run:
     ```bash
     python3 ~/GMixStudio/scripts/social_oauth_setup.py --project my-ai-project-516923 --meta-ads-token
     ```
   - **No App Review needed** for your own Ad Account (`act_41413501`) — Meta's Marketing API Development Access allows full campaign/adset/creative/video creation on up to 5 of your own accounts immediately.
   - **Why we built an owned local `meta-ads` MCP instead of Meta's remote `https://mcp.facebook.com/ads`:** Meta's remote endpoint returns HTTP 400 `Dynamic registration is not available for this client` for localhost MCP CLI clients. Our owned `meta_ads_mcp.py` uses `Authorization: Bearer` headers (zero token logging), enforces strict Lifetime budgets + auto end-dates + strict zip presets (`nevada-city`, `sf-bay`, `sacramento`, `tahoe`, `santa-cruz`), and forces **ALL 10 Meta AI creative enhancements/translations to `OPT_OUT`**.

### 3.3 Meta Webhooks Configuration (Real-Time Comment-to-DM & Story Replies)
- **Callback URL:** `https://genie-marketing-engine-fqmwj3x4ba-uw.a.run.app/webhook/meta`
- **Verify Token:** fetch via `gcloud secrets versions access latest --secret=meta-webhook-verify-token --project=my-ai-project-516923`
- **Instagram Object Subscriptions:** `comments`, `messages`, `messaging_postbacks`
- **Page Object Subscriptions:** `messages`, `messaging_postbacks`, `feed`
- **Meta API Privacy Reality:** Meta does NOT expose follower lists, user zip codes, or a `new_follower` webhook. Geo-targeting uses paid ads + Comment-to-DM / RSVP zip capture into your own Firestore database (`vip_fans`).

---

## 4. TikTok Stack (Organic PKCE + Ads Manager + Owned `tiktok-ads` MCP)

TikTok splits Organic Posting and Paid Ads across **two separate developer portals**:

### 4.1 Organic Posting API (Videos → TikTok Inbox Drafts)
- **Portal:** `https://developers.tiktok.com/`
- **TikTok Account:** `Genie Love 415` (`thegeniemusic@gmail.com`)
- **Products:** **Login Kit** + **Content Posting API**
- **Redirect URI:** `http://localhost:8787/callback/tiktok`
- **Scopes:** `user.info.basic`, `video.upload`, `video.publish`
- **Wizard Command:**
  ```bash
  python3 ~/GMixStudio/scripts/social_oauth_setup.py --project my-ai-project-516923 --tiktok
  ```
- **Platform Rules:** `video.upload` sends vertical MP4 clips straight to your TikTok Inbox immediately; direct auto-publish requires a TikTok app audit. No open organic Comment-to-DM webhook (put `https://genie-marketing-engine-fqmwj3x4ba-uw.a.run.app` in your TikTok bio).

### 4.2 Paid Ads — TikTok Ads Manager & Marketing API v1.3 (`tiktok-ads` MCP)
- **Ads Manager Portal:** `https://ads.tiktok.com/i18n/login` (sign in with TikTok `Genie Love 415` so you can also boost organic posts as **Spark Ads**; copy numeric `aadvid=` from the URL).
- **Marketing API Developer Portal:** `https://business-api.tiktok.com/portal/`
  - Click **My Apps → Create New** (describe strictly as an *internal tool solely for managing The Genie's own TikTok Ads account*).
  - **Requested Scopes:** `Ad Account Management`, `Campaign Management`, `Reporting`, `Creative Management`.
  - **Approval timeline:** ~1–7 business days (unlike Meta's instant access).
- **Wizard Command (once approved):**
  ```bash
  python3 ~/GMixStudio/scripts/social_oauth_setup.py --project my-ai-project-516923 --tiktok-ads-token
  ```
- **Owned MCP Server:** `~/GMixStudio/mcp/tiktok_ads_mcp.py` (7 tools: `list_zip_presets`, `tiktok_ads_status`, `list_campaigns`, `get_ad_insights`, `set_campaign_status`, `upload_ad_video` with auto MD5 `video_signature`, and `launch_show_ad`).
- **Critical TikTok Ads Budget & Geo Rules:**
  - **Minimum Budget:** Strict **$20/day minimum per Ad Group** (`budget_mode=BUDGET_MODE_TOTAL` must be `>= $20 × scheduled days`; e.g., Thu–Fri 2-day blitz = `$40`, Fri-only = `$20`). For `<$20` multi-day spend, use in-app **TikTok Promote** on your phone.
  - **Zip Targeting:** Supports 5-digit US postal codes (`zipcode_ids` resolved via `/tool/targeting/search/`).

---

## 5. Snapchat Stack (Business OAuth 2.0 + Public Profile Story Prep)

- **Portal:** `https://business.snapchat.com/`
- **Setup Path:** **Business Details → OAuth Apps → Create OAuth App**
- **Redirect URI:** `http://localhost:8787/callback/snapchat`
- **Scopes:** `snapchat-marketing-api`, `snapchat-profile-api`
- **Wizard Command:**
  ```bash
  python3 ~/GMixStudio/scripts/social_oauth_setup.py --project my-ai-project-516923 --snapchat
  ```
- **Platform Reality:**
  - Snapchat has **no DM automation API**.
  - Public Profile Story posting API requires Snap Business Support to allowlist your OAuth Client ID.
  - Cloud Scheduler (`/cron/tick`) refreshes `snapchat-refresh-token` automatically every 6 hours once connected.
  - Meanwhile, GMix Studio & `video-studio` output exact 9:16 `1080×1920` vertical Reels & flyers paired with your live `/rsvp` link sticker.

---

## 6. Saved Tour Zip-Code Presets (Shared Across `meta-ads` & `tiktok-ads` MCP)

| Preset Key | Region Covered | 5-Digit US Zip Codes |
| :--- | :--- | :--- |
| `nevada-city` | Nevada City, Grass Valley, Cedar Ridge, Penn Valley, Rough & Ready, North San Juan, Auburn, Colfax | `95959, 95945, 95924, 95949, 95946, 95975, 95960, 95603, 95602, 95713` |
| `sf-bay` | SF + Oakland + Berkeley + Marin | `94102, 94103, 94107, 94110, 94114, 94117, 94122, 94607, 94609, 94610, 94611, 94612, 94702, 94703, 94704, 94705, 94901, 94941, 94965` |
| `sacramento` | Midtown/Downtown Sacramento + Davis | `95811, 95814, 95816, 95817, 95818, 95819, 95616, 95618` |
| `tahoe` | Truckee + North/South Lake Tahoe | `96161, 96145, 96146, 96143, 96148, 96150` |
| `santa-cruz` | Santa Cruz + Capitola + Felton | `95060, 95062, 95065, 95010, 95018, 95003` |

---

## 7. Salsa Cloud MCP & Local Tooling Reference

- **Salsa Cloud MCP (`salsa`):** `https://cloud.salsas.io/mcp` via `npx -y mcp-remote https://cloud.salsas.io/mcp` (Team `GENIE` ID `e74a15e0-892d-4a8f-9b0d-1765eeb67ffa`; OAuth cached locally in `~/.mcp-auth/`).
- **Tour Video Studio:** `~/GMixStudio/video-studio/` (`render_tour_reel.py`, `ig_media_pull.py`, `veo_animate.py`, `wan_animate.py`) powered by **HyperFrames** (`npm i -g hyperframes` on Node 22/26+).
- **GMix Studio App:** `/Applications/GMixStudio.app` rebuilt on any Mac via `~/GMixStudio/scripts/build_and_bundle.sh`.
