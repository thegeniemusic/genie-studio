---
name: social-media-setup
description: >-
  Use this skill when transferring The Genie's owned marketing engine and social
  media automation stack to a new Mac/laptop, or when setting up, auditing,
  re-authenticating, or troubleshooting Google Cloud (OpenTofu, Cloud Run,
  Secret Manager, Gmail/Drive MCP), Meta (Facebook + Instagram OAuth, Webhooks,
  owned meta-ads MCP), TikTok (Organic Login Kit/Content Posting PKCE + Marketing
  API v1.3 owned tiktok-ads MCP), and Snapchat (Business OAuth 2.0).
---

# Social Media & Marketing Stack Setup (`social-media-setup`)

Complete, zero-third-party-SaaS, zero-plaintext-secret runbook for deploying or transferring **The Genie's** (`thegeniemusic`) social media & paid-ads automation stack onto any macOS laptop.

- **Detailed Architecture, IDs, Scopes & Troubleshooting:** [references/blueprint.md](./references/blueprint.md)
- **One-Command New-Mac Bootstrap Script:** [scripts/bootstrap_new_mac.sh](./scripts/bootstrap_new_mac.sh)
- **GitHub Source of Truth:** `https://github.com/thegeniemusic/genie-studio`
- **GCP Project (Secret Manager & Cloud Run):** `my-ai-project-516923` (`us-west1`)

---

## Core Non-Negotiable Rules

1. **Zero Plaintext Secrets Anywhere:** Never write API keys, OAuth secrets, or tokens into git, Salsa, `.md` files, `.env` files, or OpenTofu state. **All 23 credentials live exclusively in GCP Secret Manager (`my-ai-project-516923`).**
2. **Zero Third-Party Paid SaaS:** No ManyChat, Make, Zapier, or Mailchimp — everything runs on owned GCP Cloud Run + Firestore + local stdio MCP servers (`meta-ads`, `tiktok-ads`).
3. **Brand Creative Rule:** Never generate cartoon or AI-animated visuals for The Genie; always force Meta AI creative overrides to `OPT_OUT` and use real camera footage + real photography.
4. **Salsa Cloud First:** Treat `salsa` MCP (`https://cloud.salsas.io/mcp`) as the primary source of truth for project state and progress.

---

## Workflow 1: Transfer Entire Stack to a New Mac (2 Ways — 5–10 Minutes)

This skill folder is **100% self-contained** (it bundles `mcp/meta_ads_mcp.py`, `mcp/tiktok_ads_mcp.py`, and `scripts/social_oauth_setup.py` with zero secrets inside).

### Option A: AirDrop the Portable Skill Zip (No Git Clone Required)
1. AirDrop `social-media-setup-portable.zip` (located in `~/Documents/GMixStudio_Exports/`) to the new Mac and double-click to unzip.
2. Run one command inside the unzipped folder:
   ```bash
   bash ./social-media-setup/scripts/bootstrap_new_mac.sh
   ```
   This installs the global skill + bundled `meta-ads` and `tiktok-ads` MCP servers straight into `~/.gemini/config/skills/social-media-setup/`, sets up the `uv` venv, authenticates `gcloud`, and wires `salsa`, `google-workspace`, `meta-ads`, and `tiktok-ads` into `~/.gemini/config/mcp_config.json`.

### Option B: Full GitHub Repo Clone (Also Installs GMix Studio App & Tour Video Studio)
```bash
git clone https://github.com/thegeniemusic/genie-studio.git ~/GMixStudio
bash ~/GMixStudio/skills/social-media-setup/scripts/bootstrap_new_mac.sh
```

What `bootstrap_new_mac.sh` automates:
1. Installs Homebrew packages (`uv`, `jq`, `gh`, `opentofu`, `yt-dlp`, `ffmpeg`, `imagemagick`, `gcloud-cli`, plus `zig` when inside `~/GMixStudio`).
2. Authenticates `gcloud auth login` + `gcloud auth application-default login` on `my-ai-project-516923`.
3. Installs this `social-media-setup` skill + bundled custom MCPs into `~/.gemini/config/skills/social-media-setup/`.
4. Builds the fast local Python MCP venv (`mcp`, `httpx`).
5. Reconstructs `~/.gemini/config/mcp_config.json` with:
   - `salsa` (`mcp-remote https://cloud.salsas.io/mcp`)
   - `meta-ads` (`meta_ads_mcp.py` — reads Secret Manager dynamically)
   - `tiktok-ads` (`tiktok_ads_mcp.py` — reads Secret Manager dynamically)
   - `google-workspace` (`uvx workspace-mcp --single-user --tools gmail drive` — pulls OAuth Client ID/Secret securely from GCP Secret Manager at bootstrap time so they never touch git or the zip!)
6. Writes `~/.gmixstudio/marketing.json` (only `project_id` + `service_url`, zero keys).
7. Rebuilds `/Applications/GMixStudio.app` if running from a full `~/GMixStudio` clone.

---

## Workflow 2: Connect or Refresh Individual Platforms

Read [references/blueprint.md](./references/blueprint.md) for exact portal URLs, required permissions, and known platform gotchas before running any of the wizards below:

| Platform | Command | Secret Manager Keys Updated |
| :--- | :--- | :--- |
| **Status Audit (All)** | `python3 ~/GMixStudio/scripts/social_oauth_setup.py --project my-ai-project-516923 --status` | Read-only check of all secrets + Cloud Run `/health` |
| **Google Cloud Stack** | `~/GMixStudio/scripts/deploy_marketing_engine.sh my-ai-project-516923 us-west1` | Deploys OpenTofu + Cloud Run + Firestore + Scheduler + GCS |
| **Meta Page + IG (Never-Expiring)** | `python3 ~/GMixStudio/scripts/social_oauth_setup.py --project my-ai-project-516923 --meta-token` | `meta-app-id`, `meta-app-secret`, `meta-page-access-token`, `meta-page-id`, `meta-ig-account-id` |
| **Meta Paid Ads MCP (`act_41413501`)** | `python3 ~/GMixStudio/scripts/social_oauth_setup.py --project my-ai-project-516923 --meta-ads-token` | `meta-ads-access-token`, `meta-ad-account-id` |
| **TikTok Organic (PKCE Inbox)** | `python3 ~/GMixStudio/scripts/social_oauth_setup.py --project my-ai-project-516923 --tiktok` | `tiktok-client-key`, `tiktok-client-secret`, `tiktok-refresh-token` |
| **TikTok Paid Ads MCP (v1.3)** | `python3 ~/GMixStudio/scripts/social_oauth_setup.py --project my-ai-project-516923 --tiktok-ads-token` | `tiktok-ads-app-id`, `tiktok-ads-secret`, `tiktok-ads-access-token`, `tiktok-advertiser-id` |
| **Snapchat Business OAuth** | `python3 ~/GMixStudio/scripts/social_oauth_setup.py --project my-ai-project-516923 --snapchat` | `snapchat-client-id`, `snapchat-client-secret`, `snapchat-refresh-token`, `snapchat-profile-id` |

---

## Workflow 3: Post-Setup Verification Checklist

Always run these 4 checks after transferring to a new Mac or refreshing a token:

1. **GCP Secrets & Cloud Run Health:**
   ```bash
   python3 ~/GMixStudio/scripts/social_oauth_setup.py --project my-ai-project-516923 --status
   ```
   Confirm `meta_instagram: true`, `meta_facebook: true`, and HTTP 200 on `https://genie-marketing-engine-fqmwj3x4ba-uw.a.run.app/health`.
2. **Meta Ads MCP Live Test:**
   ```bash
   ~/GMixStudio/mcp/.venv/bin/python -c "import sys,json; sys.path.insert(0,'/Users/$(whoami)/GMixStudio/mcp'); import meta_ads_mcp; print(json.dumps(meta_ads_mcp.meta_ads_status(), indent=2))"
   ```
   Confirm `"connected": true`, `"token_is_valid": true`, and `"account_status": 1`.
3. **TikTok Ads MCP Live Test:**
   ```bash
   ~/GMixStudio/mcp/.venv/bin/python -c "import sys,json; sys.path.insert(0,'/Users/$(whoami)/GMixStudio/mcp'); import tiktok_ads_mcp; print(json.dumps(tiktok_ads_mcp.tiktok_ads_status(), indent=2))"
   ```
4. **Salsa & Google Workspace OAuth Trigger (First Session Only):**
   - Open a fresh Orca/Antigravity session.
   - `salsa` (`mcp-remote`) and `google-workspace` (`workspace-mcp`) will pop a 1-click Chrome OAuth consent screen for `thegeniemusic@gmail.com` on first call; approve both (~15 seconds total).
   - *(Note: Google Cloud Testing-mode OAuth refresh tokens expire every ~7 days — simply re-approve in Chrome when prompted.)*
