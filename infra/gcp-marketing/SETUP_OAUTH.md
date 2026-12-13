# The Genie — Owned Marketing Engine Setup & OAuth Guide
*(Zero third-party SaaS: OpenTofu + Google Cloud + Meta + TikTok + Snapchat + GMix Studio)*

---

## Step 1: Authenticate Google Cloud & Deploy with OpenTofu (3 minutes)

```bash
# 1. Sign into Google Cloud in Chrome (use thegeniemusic@gmail.com)
gcloud auth login
gcloud auth application-default login

# 2. List your existing GCP projects (pick one or create a new one in Console)
gcloud projects list

# 3. Deploy the full stack (Cloud Run + Firestore + Secret Manager + GCS + Cloud Scheduler)
/Users/genielove/GMixStudio/scripts/deploy_marketing_engine.sh YOUR_GCP_PROJECT_ID us-west1
```

This prints your live **Cloud Run URL**, **Meta Webhook URL**, and **Genie VIP `/rsvp` Page URL**, and automatically generates `gmix-api-key` + `meta-webhook-verify-token` in **GCP Secret Manager**.

---

## Step 2: Meta (Facebook + Instagram) OAuth & Live Webhooks

1. Open **Meta for Developers**: `https://developers.facebook.com/apps/`
2. Click **Create App** → **Other** → **Business** → name it `GMix Studio Promo`.
3. Add products to your app:
   - **Facebook Login for Business** → Settings → Valid OAuth Redirect URIs → add:
     ```
     http://localhost:8787/callback/meta
     ```
   - **Instagram** (Instagram API with Facebook Login / Messaging)
   - **Webhooks**
4. Copy **App ID** and **App Secret** (App Settings → Basic) and run:
   ```bash
   python3 /Users/genielove/GMixStudio/scripts/social_oauth_setup.py --project YOUR_GCP_PROJECT_ID --meta
   ```
   - Exchanges your OAuth login into a **never-expiring Facebook Page + Instagram Access Token** and stores it directly in **GCP Secret Manager**.
5. **Connect Real-Time Comment-to-DM & Story Reply Webhooks** (Meta App → **Webhooks**):
   - Callback URL: `https://<YOUR_CLOUD_RUN_URL>/webhook/meta`
   - Verify Token: fetch safely via:
     ```bash
     gcloud secrets versions access latest --secret=meta-webhook-verify-token --project=YOUR_GCP_PROJECT_ID
     ```
   - Subscribe **Instagram** object to: `comments`, `messages`, `messaging_postbacks`
   - Subscribe **Page** object to: `messages`, `messaging_postbacks`, `feed`

---

## Step 3: TikTok OAuth 2.0 (PKCE) Setup

1. Open **TikTok for Developers**: `https://developers.tiktok.com/`
2. Create an app and enable **Login Kit** + **Content Posting API**.
3. Under **Login Kit → Redirect URI**, add:
   ```
   http://localhost:8787/callback/tiktok
   ```
4. Request scopes: `user.info.basic`, `video.upload`, `video.publish`
   *(Note: `video.upload` sends vertical MP4 clips straight to your TikTok Inbox Drafts immediately; direct auto-publish requires submitting a TikTok app audit. TikTok does not offer open organic Comment-to-DM webhooks — put your live Cloud Run `/rsvp` link in your TikTok bio!)*
5. Run:
   ```bash
   python3 /Users/genielove/GMixStudio/scripts/social_oauth_setup.py --project YOUR_GCP_PROJECT_ID --tiktok
   ```
   Cloud Scheduler refreshes your TikTok OAuth token automatically every 6 hours.

---

## Step 4: Snapchat Business / Public Profile OAuth 2.0 Setup

1. Open **Snapchat Business Manager**: `https://business.snapchat.com/`
2. Go to **Business Details → OAuth Apps → Create OAuth App**.
3. Add Redirect URI:
   ```
   http://localhost:8787/callback/snapchat
   ```
4. Run:
   ```bash
   python3 /Users/genielove/GMixStudio/scripts/social_oauth_setup.py --project YOUR_GCP_PROJECT_ID --snapchat
   ```
   *(Note: Snapchat does **not** have a DM automation API, and Public Profile Story posting requires Snap to allowlist your Client ID via Snap Business Support. Meanwhile, GMix Studio generates ready-to-drop 9:16 1080×1920 vertical flyers + your live `/rsvp` link sticker!)*

---

## Verify Everything Anytime

```bash
python3 /Users/genielove/GMixStudio/scripts/social_oauth_setup.py --project YOUR_GCP_PROJECT_ID --status
```
