#!/usr/bin/env python3
"""
The Genie — Multi-Platform OAuth 2.0 & GCP Secret Manager Setup Wizard.
Connects Meta (Facebook + Instagram), TikTok (PKCE), and Snapchat directly to
your own Google Cloud Secret Manager — zero third-party middleware, zero plaintext
tokens in git or workspace files.

Usage:
  python3 scripts/social_oauth_setup.py --project <PROJECT_ID> --init-keys
  python3 scripts/social_oauth_setup.py --project <PROJECT_ID> --meta
  python3 scripts/social_oauth_setup.py --project <PROJECT_ID> --tiktok
  python3 scripts/social_oauth_setup.py --project <PROJECT_ID> --snapchat
  python3 scripts/social_oauth_setup.py --project <PROJECT_ID> --status
"""
from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import http.server
import json
import os
import secrets
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

LOCAL_PORT = 8787
REDIRECT_BASE = f"http://localhost:{LOCAL_PORT}"
CONFIG_DIR = os.path.expanduser("~/.gmixstudio")
CONFIG_PATH = os.path.join(CONFIG_DIR, "marketing.json")
GRAPH_VERSION = "v22.0"


def load_local_config() -> dict:
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_local_config(updates: dict) -> None:
    os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)
    cfg = load_local_config()
    cfg.update({k: v for k, v in updates.items() if v is not None})
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    os.chmod(CONFIG_PATH, 0o600)


def gcp_secret_has_version(project_id: str, secret_id: str) -> bool:
    p = subprocess.run(
        [
            "gcloud", "secrets", "versions", "list", secret_id,
            "--project", project_id, "--filter", "state=ENABLED", "--format", "value(name)",
        ],
        capture_output=True, text=True,
    )
    return p.returncode == 0 and bool(p.stdout.strip())


def gcp_put_secret(project_id: str, secret_id: str, value: str) -> None:
    if not value:
        return
    p = subprocess.run(
        ["gcloud", "secrets", "versions", "add", secret_id, "--project", project_id, "--data-file=-"],
        input=value, text=True, capture_output=True,
    )
    if p.returncode != 0:
        print(f"ERROR storing secret '{secret_id}': {p.stderr.strip()}")
        sys.exit(1)
    print(f"  [OK] Stored '{secret_id}' securely in GCP Secret Manager.")


def http_json(url: str, method: str = "GET", data: dict | None = None, headers: dict | None = None) -> dict:
    hdrs = {"User-Agent": "GMixStudio-OAuth/1.0"}
    if headers:
        hdrs.update(headers)
    encoded = None
    if data is not None:
        encoded = urllib.parse.urlencode(data).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    req = urllib.request.Request(url, data=encoded, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            return {"_http_error": e.code, "body": json.loads(raw)}
        except Exception:
            return {"_http_error": e.code, "body": raw}


def wait_for_oauth_callback(expected_path: str, expected_state: str) -> dict:
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != expected_path:
                self.send_response(404)
                self.end_headers()
                return
            qs = urllib.parse.parse_qs(parsed.query)
            result["code"] = (qs.get("code") or [""])[0]
            result["state"] = (qs.get("state") or [""])[0]
            result["error"] = (qs.get("error") or [""])[0]
            result["error_description"] = (qs.get("error_description") or [""])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                b"<html><body style='background:#0E0F12;color:#F59E0B;font-family:-apple-system,sans-serif;text-align:center;padding:60px;'>"
                b"<h2>GMix Studio OAuth Received!</h2><p style='color:#E2E8F0;'>You can close this tab and return to your terminal.</p>"
                b"</body></html>"
            )

        def log_message(self, format, *args):
            return

    srv = http.server.HTTPServer(("127.0.0.1", LOCAL_PORT), Handler)
    srv.timeout = 300
    print(f"Waiting for browser callback on {REDIRECT_BASE}{expected_path} ...")
    while not result:
        srv.handle_request()
    srv.server_close()

    if result.get("error"):
        print(f"OAuth Error: {result['error']} — {result.get('error_description')}")
        sys.exit(1)
    if expected_state and result.get("state") != expected_state:
        print("OAuth state mismatch — aborting for security.")
        sys.exit(1)
    return result


def init_keys(project_id: str, service_url: str = "") -> None:
    print("\n=== Initializing Core Engine Keys in GCP Secret Manager ===")
    # Store ONLY non-secret endpoint metadata locally; ALL keys live strictly in GCP Secret Manager
    if service_url:
        save_local_config({"project_id": project_id, "service_url": service_url})
    else:
        save_local_config({"project_id": project_id})

    # Strip any legacy local key if present
    cfg = load_local_config()
    if "gmix_api_key" in cfg:
        cfg.pop("gmix_api_key", None)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        os.chmod(CONFIG_PATH, 0o600)

    if not gcp_secret_has_version(project_id, "gmix-api-key"):
        api_key = secrets.token_urlsafe(32)
        gcp_put_secret(project_id, "gmix-api-key", api_key)
    else:
        print("  [SKIP] gmix-api-key already exists in Secret Manager.")

    if not gcp_secret_has_version(project_id, "meta-webhook-verify-token"):
        verify_token = "genie_verify_" + secrets.token_hex(16)
        gcp_put_secret(project_id, "meta-webhook-verify-token", verify_token)
        print(f"  [INFO] Meta Webhook Verify Token created (copy to clipboard anytime via:")
        print(f"         gcloud secrets versions access latest --secret=meta-webhook-verify-token --project={project_id} | pbcopy)")
    else:
        print("  [SKIP] meta-webhook-verify-token already exists in Secret Manager.")


def setup_meta(project_id: str) -> None:
    print("\n=== Meta (Facebook + Instagram) OAuth 2.0 Setup ===")
    redirect_uri = f"{REDIRECT_BASE}/callback/meta"
    print("In your Meta Developer App (Facebook Login for Business -> Settings):")
    print(f"  Add Valid OAuth Redirect URI: {redirect_uri}\n")

    app_id = input("Meta App ID: ").strip()
    app_secret = getpass.getpass("Meta App Secret (hidden): ").strip()
    if not (app_id and app_secret):
        print("App ID and App Secret are required.")
        sys.exit(1)

    state = secrets.token_urlsafe(16)
    scopes = ",".join([
        "pages_show_list",
        "pages_read_engagement",
        "pages_manage_posts",
        "pages_messaging",
        "instagram_basic",
        "instagram_content_publish",
        "instagram_manage_comments",
        "instagram_manage_messages",
    ])
    auth_url = (
        f"https://www.facebook.com/{GRAPH_VERSION}/dialog/oauth?"
        + urllib.parse.urlencode({
            "client_id": app_id,
            "redirect_uri": redirect_uri,
            "state": state,
            "scope": scopes,
            "response_type": "code",
        })
    )
    print("\nOpening Meta OAuth consent in your browser...")
    webbrowser.open(auth_url)
    cb = wait_for_oauth_callback("/callback/meta", state)

    print("1/3 Exchanging authorization code for short-lived user token...")
    t1 = http_json(
        f"https://graph.facebook.com/{GRAPH_VERSION}/oauth/access_token?"
        + urllib.parse.urlencode({
            "client_id": app_id,
            "redirect_uri": redirect_uri,
            "client_secret": app_secret,
            "code": cb["code"],
        })
    )
    short_token = t1.get("access_token")
    if not short_token:
        print("ERROR exchanging code:", json.dumps(t1, indent=2))
        sys.exit(1)

    print("2/3 Upgrading to 60-day long-lived user token...")
    t2 = http_json(
        f"https://graph.facebook.com/{GRAPH_VERSION}/oauth/access_token?"
        + urllib.parse.urlencode({
            "grant_type": "fb_exchange_token",
            "client_id": app_id,
            "client_secret": app_secret,
            "fb_exchange_token": short_token,
        })
    )
    long_user_token = t2.get("access_token") or short_token

    print("3/3 Fetching never-expiring Page Access Token & linked Instagram Professional Account...")
    pages_res = http_json(
        f"https://graph.facebook.com/{GRAPH_VERSION}/me/accounts?"
        + urllib.parse.urlencode({
            "fields": "id,name,access_token,instagram_business_account{id,username,followers_count}",
            "access_token": long_user_token,
        })
    )
    pages = pages_res.get("data") or []
    if not pages:
        print("No Facebook Pages found on this account:", json.dumps(pages_res, indent=2))
        sys.exit(1)

    if len(pages) == 1:
        chosen = pages[0]
    else:
        print("\nSelect the Facebook Page to connect:")
        for idx, p in enumerate(pages, 1):
            ig = p.get("instagram_business_account") or {}
            ig_label = f" -> IG @{ig.get('username')}" if ig else " (no IG linked)"
            print(f"  [{idx}] {p.get('name')} (ID: {p.get('id')}){ig_label}")
        pick = int(input("Number: ").strip()) - 1
        chosen = pages[pick]

    page_id = chosen["id"]
    page_token = chosen["access_token"]
    ig = chosen.get("instagram_business_account") or {}
    ig_id = ig.get("id", "")

    print(f"\nConnected Page: {chosen.get('name')} (ID: {page_id})")
    if ig_id:
        print(f"Connected IG:   @{ig.get('username')} (ID: {ig_id})")
    else:
        print("WARNING: No Instagram Professional Account linked to this Page yet.")

    gcp_put_secret(project_id, "meta-app-id", app_id)
    gcp_put_secret(project_id, "meta-app-secret", app_secret)
    gcp_put_secret(project_id, "meta-page-access-token", page_token)
    gcp_put_secret(project_id, "meta-page-id", page_id)
    if ig_id:
        gcp_put_secret(project_id, "meta-ig-account-id", ig_id)
    print("\nMeta OAuth complete! Your Page + Instagram token is live in GCP Secret Manager.")


def setup_meta_from_token(project_id: str) -> None:
    """Fast fallback: exchange a temporary User Access Token from Meta Graph API Explorer
    into a never-expiring Page Access Token + linked IG Business Account ID in Secret Manager."""
    print("\n=== Meta Setup via Graph API Explorer Token ===")
    app_id = input("Meta App ID [1147558734726412]: ").strip() or "1147558734726412"
    app_secret = getpass.getpass("Meta App Secret (hidden): ").strip()
    short_token = getpass.getpass("Temporary User Access Token from Graph API Explorer (hidden): ").strip()
    if not (app_id and app_secret and short_token):
        print("App ID, App Secret, and Token are required.")
        sys.exit(1)

    print("1/2 Upgrading to 60-day long-lived user token...")
    t2 = http_json(
        f"https://graph.facebook.com/{GRAPH_VERSION}/oauth/access_token?"
        + urllib.parse.urlencode({
            "grant_type": "fb_exchange_token",
            "client_id": app_id,
            "client_secret": app_secret,
            "fb_exchange_token": short_token,
        })
    )
    long_user_token = t2.get("access_token") or short_token

    print("2/2 Fetching never-expiring Page Access Token & linked Instagram Professional Account...")
    pages_res = http_json(
        f"https://graph.facebook.com/{GRAPH_VERSION}/me/accounts?"
        + urllib.parse.urlencode({
            "fields": "id,name,access_token,instagram_business_account{id,username,followers_count}",
            "access_token": long_user_token,
        })
    )
    pages = pages_res.get("data") or []
    if not pages:
        print("No Facebook Pages found on this token:", json.dumps(pages_res, indent=2))
        sys.exit(1)

    if len(pages) == 1:
        chosen = pages[0]
    else:
        print("\nSelect the Facebook Page to connect:")
        for idx, p in enumerate(pages, 1):
            ig = p.get("instagram_business_account") or {}
            ig_label = f" -> IG @{ig.get('username')}" if ig else " (no IG linked)"
            print(f"  [{idx}] {p.get('name')} (ID: {p.get('id')}){ig_label}")
        pick = int(input("Number: ").strip()) - 1
        chosen = pages[pick]

    page_id = chosen["id"]
    page_token = chosen["access_token"]
    ig = chosen.get("instagram_business_account") or {}
    ig_id = ig.get("id", "")

    print(f"\nConnected Page: {chosen.get('name')} (ID: {page_id})")
    if ig_id:
        print(f"Connected IG:   @{ig.get('username')} (ID: {ig_id})")
    else:
        print("WARNING: No Instagram Professional Account linked to this Page yet.")

    gcp_put_secret(project_id, "meta-app-id", app_id)
    gcp_put_secret(project_id, "meta-app-secret", app_secret)
    gcp_put_secret(project_id, "meta-page-access-token", page_token)
    gcp_put_secret(project_id, "meta-page-id", page_id)
    if ig_id:
        gcp_put_secret(project_id, "meta-ig-account-id", ig_id)
    print("\nMeta OAuth complete! Your never-expiring Page + Instagram token is live in GCP Secret Manager.")


def setup_tiktok(project_id: str) -> None:
    print("\n=== TikTok OAuth 2.0 (PKCE) Setup ===")
    redirect_uri = f"{REDIRECT_BASE}/callback/tiktok"
    print("In your TikTok for Developers App (Login Kit + Content Posting API):")
    print(f"  Add Redirect URI: {redirect_uri}\n")

    client_key = input("TikTok Client Key: ").strip()
    client_secret = getpass.getpass("TikTok Client Secret (hidden): ").strip()
    if not (client_key and client_secret):
        print("Client Key and Client Secret are required.")
        sys.exit(1)

    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
    state = secrets.token_urlsafe(16)

    auth_url = (
        "https://www.tiktok.com/v2/auth/authorize/?"
        + urllib.parse.urlencode({
            "client_key": client_key,
            "scope": "user.info.basic,video.upload,video.publish",
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        })
    )
    print("\nOpening TikTok OAuth consent in your browser...")
    webbrowser.open(auth_url)
    cb = wait_for_oauth_callback("/callback/tiktok", state)

    res = http_json(
        "https://open.tiktokapis.com/v2/oauth/token/",
        method="POST",
        data={
            "client_key": client_key,
            "client_secret": client_secret,
            "code": cb["code"],
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
        },
    )
    refresh_token = res.get("refresh_token")
    if not refresh_token:
        print("ERROR exchanging TikTok code:", json.dumps(res, indent=2))
        sys.exit(1)

    gcp_put_secret(project_id, "tiktok-client-key", client_key)
    gcp_put_secret(project_id, "tiktok-client-secret", client_secret)
    gcp_put_secret(project_id, "tiktok-refresh-token", refresh_token)
    print("\nTikTok OAuth complete! Cloud Scheduler will auto-refresh your tokens every 6 hours.")


def setup_snapchat(project_id: str) -> None:
    print("\n=== Snapchat Business / Public Profile OAuth 2.0 Setup ===")
    redirect_uri = f"{REDIRECT_BASE}/callback/snapchat"
    print("In Snapchat Business Manager -> Business Details -> OAuth Apps:")
    print(f"  Add Redirect URI: {redirect_uri}\n")

    client_id = input("Snapchat OAuth Client ID: ").strip()
    client_secret = getpass.getpass("Snapchat OAuth Client Secret (hidden): ").strip()
    profile_id = input("Snapchat Public Profile ID (optional, press Enter to skip): ").strip()
    if not (client_id and client_secret):
        print("Client ID and Client Secret are required.")
        sys.exit(1)

    state = secrets.token_urlsafe(16)
    auth_url = (
        "https://accounts.snapchat.com/login/oauth2/authorize?"
        + urllib.parse.urlencode({
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "snapchat-marketing-api snapchat-profile-api",
            "state": state,
        })
    )
    print("\nOpening Snapchat OAuth consent in your browser...")
    webbrowser.open(auth_url)
    cb = wait_for_oauth_callback("/callback/snapchat", state)

    res = http_json(
        "https://accounts.snapchat.com/login/oauth2/access_token",
        method="POST",
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "code": cb["code"],
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        },
    )
    refresh_token = res.get("refresh_token")
    if not refresh_token:
        print("ERROR exchanging Snapchat code:", json.dumps(res, indent=2))
        sys.exit(1)

    gcp_put_secret(project_id, "snapchat-client-id", client_id)
    gcp_put_secret(project_id, "snapchat-client-secret", client_secret)
    gcp_put_secret(project_id, "snapchat-refresh-token", refresh_token)
    if profile_id:
        gcp_put_secret(project_id, "snapchat-profile-id", profile_id)
    print("\nSnapchat OAuth complete! Stored securely in GCP Secret Manager.")


def gcp_get_secret(project_id: str, secret_id: str) -> str:
    p = subprocess.run(
        ["gcloud", "secrets", "versions", "access", "latest", "--secret", secret_id, "--project", project_id],
        capture_output=True, text=True,
    )
    return p.stdout.strip() if p.returncode == 0 else ""


def setup_meta_ads_token(project_id: str) -> None:
    print("\n=== Meta Marketing API (Ads MCP) Secret Setup ===")
    print("Paste a Marketing API Access Token (from Meta App -> Marketing API -> Tools, or Business System User).")
    print("Permissions needed: ads_management, ads_read (optional: pages_manage_ads, instagram_basic)\n")
    raw_token = getpass.getpass("Meta Marketing API Token (hidden): ").strip()
    if not raw_token:
        print("ERROR: Empty token.")
        sys.exit(1)

    acct_default = gcp_get_secret(project_id, "meta-ad-account-id") or "act_41413501"
    acct = input(f"Ad Account ID [{acct_default}]: ").strip() or acct_default
    if not acct.startswith("act_"):
        acct = f"act_{acct}"

    # Try extending to a long-lived 60-day token if this isn't already a never-expiring System User token
    token_to_store = raw_token
    app_id = gcp_get_secret(project_id, "meta-app-id")
    app_secret = gcp_get_secret(project_id, "meta-app-secret")
    if app_id and app_secret:
        ext = http_json(
            f"https://graph.facebook.com/{GRAPH_VERSION}/oauth/access_token?"
            + urllib.parse.urlencode({
                "grant_type": "fb_exchange_token",
                "client_id": app_id,
                "client_secret": app_secret,
                "fb_exchange_token": raw_token,
            })
        )
        if ext.get("access_token"):
            token_to_store = ext["access_token"]
            print("  [OK] Token extended (long-lived / never-expiring).")

    # Verify ad account access right away
    check = http_json(
        f"https://graph.facebook.com/{GRAPH_VERSION}/{acct}?"
        + urllib.parse.urlencode({
            "fields": "id,name,account_status,currency",
            "access_token": token_to_store,
        })
    )
    if check.get("_http_error") or "error" in check:
        print("WARNING: Could not verify ad account yet:", json.dumps(check, indent=2))
    else:
        print(f"  [OK] Verified Ad Account: {check.get('name')} ({check.get('id')}) [{check.get('currency')}]")

    gcp_put_secret(project_id, "meta-ads-access-token", token_to_store)
    gcp_put_secret(project_id, "meta-ad-account-id", acct)
    print("\nMeta Ads MCP token stored securely in GCP Secret Manager! Restart/reload MCP in Orca to use it.")


def setup_tiktok_ads_token(project_id: str) -> None:
    print("\n=== TikTok Marketing API (TikTok Ads MCP) Secret Setup ===")
    print("From https://business-api.tiktok.com/portal/ (App Details -> Advertiser Auth / Access Token):")
    app_id = input("TikTok Marketing App ID (optional, press Enter to skip): ").strip()
    app_secret = getpass.getpass("TikTok Marketing App Secret (optional, hidden): ").strip() if app_id else ""
    token = getpass.getpass("TikTok Marketing API Access-Token (hidden): ").strip()
    if not token:
        print("ERROR: Empty token.")
        sys.exit(1)
    adv_default = gcp_get_secret(project_id, "tiktok-advertiser-id")
    prompt = f"TikTok Advertiser ID [{adv_default}]: " if adv_default else "TikTok Advertiser ID (numeric aadvid from ads.tiktok.com URL): "
    adv_id = input(prompt).strip() or adv_default
    if not adv_id:
        print("ERROR: Advertiser ID is required.")
        sys.exit(1)

    # Verify advertiser access right away
    check = http_json(
        "https://business-api.tiktok.com/open_api/v1.3/advertiser/info/?"
        + urllib.parse.urlencode({
            "advertiser_ids": json.dumps([adv_id]),
            "fields": json.dumps(["advertiser_id", "name", "status", "currency"]),
        }),
        headers={"Access-Token": token},
    )
    if check.get("_http_error") or check.get("code", 0) != 0:
        print("WARNING: Could not verify TikTok Advertiser yet:", json.dumps(check, indent=2))
    else:
        accts = (check.get("data") or {}).get("list") or []
        if accts:
            a = accts[0]
            print(f"  [OK] Verified TikTok Advertiser: {a.get('name')} ({a.get('advertiser_id')}) [{a.get('currency')}]")

    if app_id:
        gcp_put_secret(project_id, "tiktok-ads-app-id", app_id)
    if app_secret:
        gcp_put_secret(project_id, "tiktok-ads-secret", app_secret)
    gcp_put_secret(project_id, "tiktok-ads-access-token", token)
    gcp_put_secret(project_id, "tiktok-advertiser-id", adv_id)
    print("\nTikTok Ads MCP token stored securely in GCP Secret Manager!")


def check_status(project_id: str) -> None:
    secrets_list = [
        "gmix-api-key",
        "meta-app-id",
        "meta-app-secret",
        "meta-page-access-token",
        "meta-page-id",
        "meta-ig-account-id",
        "meta-webhook-verify-token",
        "meta-ads-access-token",
        "meta-ad-account-id",
        "tiktok-client-key",
        "tiktok-client-secret",
        "tiktok-refresh-token",
        "tiktok-ads-app-id",
        "tiktok-ads-secret",
        "tiktok-ads-access-token",
        "tiktok-advertiser-id",
        "snapchat-client-id",
        "snapchat-client-secret",
        "snapchat-refresh-token",
        "snapchat-profile-id",
    ]
    print(f"\n=== GCP Secret Manager Status ({project_id}) ===")
    for s in secrets_list:
        ok = gcp_secret_has_version(project_id, s)
        print(f"  {'[SET]    ' if ok else '[MISSING]'} {s}")

    cfg = load_local_config()
    if cfg.get("service_url"):
        print(f"\n=== Live Cloud Run Health ({cfg['service_url']}) ===")
        print(json.dumps(http_json(cfg["service_url"].rstrip("/") + "/health"), indent=2))


def main():
    ap = argparse.ArgumentParser(description="Genie Marketing Engine OAuth & Secret Manager Wizard")
    ap.add_argument("--project", required=True, help="Google Cloud Project ID")
    ap.add_argument("--service-url", default="", help="Cloud Run base URL (saved locally)")
    ap.add_argument("--init-keys", action="store_true", help="Initialize gmix-api-key & webhook verify token")
    ap.add_argument("--meta", action="store_true", help="Connect Facebook + Instagram via browser OAuth")
    ap.add_argument("--meta-token", action="store_true", help="Connect Meta via Graph API Explorer token (auto-upgrades to never-expiring Page token)")
    ap.add_argument("--meta-ads-token", action="store_true", help="Store Meta Marketing API token (ads_management) for the local Meta Ads MCP server")
    ap.add_argument("--tiktok", action="store_true", help="Connect TikTok OAuth (PKCE)")
    ap.add_argument("--tiktok-ads-token", action="store_true", help="Store TikTok Marketing API Access-Token & Advertiser ID for the local TikTok Ads MCP server")
    ap.add_argument("--snapchat", action="store_true", help="Connect Snapchat OAuth")
    ap.add_argument("--status", action="store_true", help="Check Secret Manager & Cloud Run status")
    args = ap.parse_args()

    if args.init_keys:
        init_keys(args.project, args.service_url)
    if args.meta:
        setup_meta(args.project)
    if args.meta_token:
        setup_meta_from_token(args.project)
    if args.meta_ads_token:
        setup_meta_ads_token(args.project)
    if args.tiktok:
        setup_tiktok(args.project)
    if args.tiktok_ads_token:
        setup_tiktok_ads_token(args.project)
    if args.snapchat:
        setup_snapchat(args.project)
    if args.status or not any([args.init_keys, args.meta, args.meta_token, args.meta_ads_token, args.tiktok, args.tiktok_ads_token, args.snapchat]):
        check_status(args.project)


if __name__ == "__main__":
    main()
