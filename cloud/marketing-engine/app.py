#!/usr/bin/env python3
"""
The Genie — GMix Studio Marketing Engine (Google Cloud Run)
100% Owned Infrastructure: Meta (IG + FB) Webhooks & Publisher, TikTok Content Posting,
Snapchat Public Profile Publisher, Automated VIP Email Capture, and Genie RSVP Page.
"""
import base64
import hashlib
import hmac
import os
import re
import time
import uuid
from datetime import datetime, timezone
from html import escape
from typing import Any, Dict, List, Optional

import httpx
from fastapi import FastAPI, Form, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from google.cloud import firestore, secretmanager, storage

PROJECT_ID = os.environ.get("GCP_PROJECT_ID", "")
FLYERS_BUCKET = os.environ.get("FLYERS_BUCKET", "")
BRAND_NAME = os.environ.get("BRAND_NAME", "The Genie")
GRAPH_VERSION = "v22.0"
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_VERSION}"

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
ZIP_RE = re.compile(r"\b(\d{5})\b")

app = FastAPI(title="The Genie Marketing Engine", version="1.0.0")

_db: Optional[firestore.Client] = None
_sm: Optional[secretmanager.SecretManagerServiceClient] = None
_gcs: Optional[storage.Client] = None
_secret_cache: Dict[str, tuple[str, float]] = {}
_LOGO_B64: str = ""

try:
    with open(os.path.join(os.path.dirname(__file__), "genie_symbol_amber.png"), "rb") as _f:
        _LOGO_B64 = base64.b64encode(_f.read()).decode("ascii")
except Exception:
    _LOGO_B64 = ""


def get_db() -> firestore.Client:
    global _db
    if _db is None:
        _db = firestore.Client(project=PROJECT_ID or None)
    return _db


def get_sm() -> secretmanager.SecretManagerServiceClient:
    global _sm
    if _sm is None:
        _sm = secretmanager.SecretManagerServiceClient()
    return _sm


def get_gcs() -> storage.Client:
    global _gcs
    if _gcs is None:
        _gcs = storage.Client(project=PROJECT_ID or None)
    return _gcs


def get_secret(secret_id: str, ttl: int = 60) -> str:
    env_override = os.environ.get(secret_id.upper().replace("-", "_"), "")
    if env_override:
        return env_override
    now = time.time()
    cached = _secret_cache.get(secret_id)
    if cached and (now - cached[1]) < ttl:
        return cached[0]
    if not PROJECT_ID:
        return ""
    name = f"projects/{PROJECT_ID}/secrets/{secret_id}/versions/latest"
    try:
        resp = get_sm().access_secret_version(request={"name": name})
        val = resp.payload.data.decode("utf-8").strip()
    except Exception:
        val = ""
    _secret_cache[secret_id] = (val, now)
    return val


def put_secret_version(secret_id: str, value: str) -> None:
    if not PROJECT_ID or not value:
        return
    parent = f"projects/{PROJECT_ID}/secrets/{secret_id}"
    get_sm().add_secret_version(
        request={"parent": parent, "payload": {"data": value.encode("utf-8")}}
    )
    _secret_cache[secret_id] = (value, time.time())


def require_gmix_key(x_gmix_key: Optional[str]) -> None:
    expected = get_secret("gmix-api-key")
    if not expected:
        raise HTTPException(status_code=503, detail="gmix-api-key not configured in Secret Manager yet")
    if not x_gmix_key or not hmac.compare_digest(x_gmix_key, expected):
        raise HTTPException(status_code=401, detail="Invalid X-GMix-Key")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Health & Status
# ---------------------------------------------------------------------------

@app.get("/health")
def health():
    return {
        "ok": True,
        "brand": BRAND_NAME,
        "platforms": {
            "meta_instagram": bool(get_secret("meta-page-access-token") and get_secret("meta-ig-account-id")),
            "meta_facebook": bool(get_secret("meta-page-access-token") and get_secret("meta-page-id")),
            "tiktok": bool(get_secret("tiktok-client-key") and get_secret("tiktok-refresh-token")),
            "snapchat": bool(get_secret("snapchat-client-id") and get_secret("snapchat-refresh-token")),
        },
        "time": now_iso(),
    }


@app.get("/api/status")
def api_status(x_gmix_key: Optional[str] = Header(default=None)):
    require_gmix_key(x_gmix_key)
    db = get_db()
    campaigns = list(db.collection("campaigns").stream())
    fans = list(db.collection("vip_fans").stream())
    dms = list(db.collection("dm_log").limit(500).stream())
    return {
        "ok": True,
        "brand": BRAND_NAME,
        "flyers_bucket": FLYERS_BUCKET,
        "platforms": {
            "meta_instagram": bool(get_secret("meta-page-access-token") and get_secret("meta-ig-account-id")),
            "meta_facebook": bool(get_secret("meta-page-access-token") and get_secret("meta-page-id")),
            "tiktok": bool(get_secret("tiktok-client-key") and get_secret("tiktok-refresh-token")),
            "snapchat": bool(get_secret("snapchat-client-id") and get_secret("snapchat-refresh-token")),
        },
        "counts": {
            "campaigns": len(campaigns),
            "vip_fans": len(fans),
            "automated_dms_logged": len(dms),
        },
    }


# ---------------------------------------------------------------------------
# Campaign Matching & Meta Send Helpers
# ---------------------------------------------------------------------------

def get_active_campaigns() -> List[Dict[str, Any]]:
    db = get_db()
    docs = db.collection("campaigns").where("active", "==", True).stream()
    items = []
    for d in docs:
        obj = d.to_dict() or {}
        obj["id"] = d.id
        items.append(obj)
    items.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
    return items


def match_campaign_for_text(text: str, media_id: str = "") -> Optional[Dict[str, Any]]:
    txt = (text or "").strip().lower()
    campaigns = get_active_campaigns()
    if not campaigns:
        return None
    # 1. Exact media_id match first (e.g., specific Ad or Reel)
    if media_id:
        for c in campaigns:
            if media_id in (c.get("media_ids") or []):
                kws = [k.strip().lower() for k in (c.get("keywords") or []) if k.strip()]
                if not kws or "*" in kws or any(k in txt for k in kws):
                    return c
    # 2. Keyword match across active campaigns
    for c in campaigns:
        kws = [k.strip().lower() for k in (c.get("keywords") or []) if k.strip()]
        if any(k != "*" and k in txt for k in kws):
            return c
    # 3. Default catch-all campaign (if configured with is_default=True)
    for c in campaigns:
        if c.get("is_default"):
            return c
    return None


def build_dm_reply(campaign: Optional[Dict[str, Any]], base_url: str) -> str:
    rsvp_url = (campaign or {}).get("rsvp_url") or f"{base_url}/rsvp"
    if campaign and campaign.get("dm_message"):
        msg = campaign["dm_message"]
        if "{rsvp_url}" in msg:
            msg = msg.replace("{rsvp_url}", rsvp_url)
        elif rsvp_url not in msg:
            msg = f"{msg}\n\nRSVP / Details: {rsvp_url}"
        return msg
    return (
        f"Hey! Thanks for connecting with {BRAND_NAME}!\n"
        f"Grab upcoming show invites, guestlist & new music drops here: {rsvp_url}\n\n"
        f"Want me to send you VIP invites before the next show or release? "
        f"Just reply with your email address right here!"
    )


async def send_meta_dm(recipient: Dict[str, str], text: str) -> Dict[str, Any]:
    token = get_secret("meta-page-access-token")
    ig_id = get_secret("meta-ig-account-id")
    if not token:
        return {"ok": False, "error": "meta-page-access-token missing"}
    target = f"{ig_id}/messages" if ("comment_id" in recipient and ig_id) else "me/messages"
    url = f"{GRAPH_BASE}/{target}"
    payload = {"recipient": recipient, "message": {"text": text[:980]}}
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(url, params={"access_token": token}, json=payload)
        try:
            body = r.json()
        except Exception:
            body = {"raw": r.text}
        return {"ok": r.status_code < 300, "status": r.status_code, "body": body}


def record_vip_fan(email: str, source: str, extra: Optional[Dict[str, Any]] = None) -> None:
    db = get_db()
    doc_id = hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()[:24]
    data = {
        "email": email.strip().lower(),
        "source": source,
        "updated_at": now_iso(),
    }
    if extra:
        data.update({k: v for k, v in extra.items() if v})
    ref = db.collection("vip_fans").document(doc_id)
    if not ref.get().exists:
        data["created_at"] = now_iso()
    ref.set(data, merge=True)


# ---------------------------------------------------------------------------
# Meta Webhooks (Instagram Ads/Reels Comments + Story Replies + DMs + FB)
# ---------------------------------------------------------------------------

@app.get("/webhook/meta")
def meta_webhook_verify(
    hub_mode: str = Query(default="", alias="hub.mode"),
    hub_verify_token: str = Query(default="", alias="hub.verify_token"),
    hub_challenge: str = Query(default="", alias="hub.challenge"),
):
    expected = get_secret("meta-webhook-verify-token")
    if hub_mode == "subscribe" and expected and hmac.compare_digest(hub_verify_token, expected):
        return PlainTextResponse(content=hub_challenge, status_code=200)
    raise HTTPException(status_code=403, detail="Webhook verification failed")


def verify_meta_signature(raw_body: bytes, sig_header: Optional[str]) -> bool:
    app_secret = get_secret("meta-app-secret")
    if not app_secret:
        return True  # Allow testing before secret is provisioned
    if not sig_header or not sig_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig_header)


@app.post("/webhook/meta")
async def meta_webhook_receive(
    request: Request,
    x_hub_signature_256: Optional[str] = Header(default=None),
):
    raw_body = await request.body()
    if not verify_meta_signature(raw_body, x_hub_signature_256):
        raise HTTPException(status_code=403, detail="Invalid X-Hub-Signature-256")

    data = await request.json()
    base_url = str(request.base_url).rstrip("/").replace("http://", "https://")
    obj_type = data.get("object", "")
    db = get_db()
    actions = []

    for entry in data.get("entry", []):
        # 1. Instagram Comments on Organic Posts, Reels, and Paid Ads
        for change in entry.get("changes", []):
            if change.get("field") != "comments":
                continue
            val = change.get("value") or {}
            comment_id = val.get("id", "")
            text = val.get("text", "")
            sender = val.get("from") or {}
            sender_id = sender.get("id", "")
            username = sender.get("username", "")
            media_id = (val.get("media") or {}).get("id", "")

            # Skip self-comments
            if sender_id and sender_id == get_secret("meta-ig-account-id"):
                continue
            if not comment_id:
                continue

            # Deduplicate per comment_id
            log_ref = db.collection("dm_log").document(f"cmt_{comment_id}")
            if log_ref.get().exists:
                continue

            campaign = match_campaign_for_text(text, media_id=media_id)
            if not campaign:
                continue

            reply_text = build_dm_reply(campaign, base_url)
            res = await send_meta_dm({"comment_id": comment_id}, reply_text)
            log_ref.set({
                "type": "comment_to_dm",
                "comment_id": comment_id,
                "media_id": media_id,
                "sender_id": sender_id,
                "username": username,
                "comment_text": text,
                "campaign_id": campaign.get("id"),
                "ok": res.get("ok"),
                "response": res.get("body"),
                "created_at": now_iso(),
            })
            actions.append({"type": "comment_to_dm", "comment_id": comment_id, "ok": res.get("ok")})

        # 2. Direct Messages, Story Replies, Story Reactions & Click-to-DM Ads
        for evt in entry.get("messaging", []):
            msg = evt.get("message") or {}
            if msg.get("is_echo"):
                continue
            sender_id = (evt.get("sender") or {}).get("id", "")
            mid = msg.get("mid", "")
            text = msg.get("text", "")
            is_story_reply = bool((msg.get("reply_to") or {}).get("story"))
            referral = evt.get("referral") or (evt.get("postback") or {}).get("referral") or {}
            ad_id = referral.get("ad_id", "")

            if not sender_id or not mid:
                continue

            log_ref = db.collection("dm_log").document(f"msg_{mid[:40]}")
            if log_ref.get().exists:
                continue

            # A. Automatic VIP Email (+ optional 5-digit Zip Code) Capture inside DMs!
            email_match = EMAIL_RE.search(text or "")
            if email_match:
                email = email_match.group(0)
                zip_match = ZIP_RE.search(text or "")
                zip_code = zip_match.group(1) if zip_match else ""
                record_vip_fan(
                    email=email,
                    source=f"{obj_type}_dm",
                    extra={"sender_id": sender_id, "ad_id": ad_id, "zip_code": zip_code},
                )
                confirm = (
                    f"You're locked in on {BRAND_NAME}'s VIP list ({email})! "
                    f"You'll get first dibs on upcoming shows, secret sets, and new music drops."
                )
                res = await send_meta_dm({"id": sender_id}, confirm)
                log_ref.set({
                    "type": "vip_email_capture",
                    "sender_id": sender_id,
                    "email": email,
                    "ok": res.get("ok"),
                    "created_at": now_iso(),
                })
                actions.append({"type": "vip_email_capture", "ok": res.get("ok")})
                continue

            # B. Keyword / Story Reply / Click-to-DM Ad auto-reply
            campaign = match_campaign_for_text(text)
            if not campaign and (is_story_reply or ad_id):
                active = get_active_campaigns()
                campaign = active[0] if active else None

            if campaign or is_story_reply or ad_id:
                reply_text = build_dm_reply(campaign, base_url)
                res = await send_meta_dm({"id": sender_id}, reply_text)
                log_ref.set({
                    "type": "story_or_dm_reply" if is_story_reply else "dm_auto_reply",
                    "sender_id": sender_id,
                    "ad_id": ad_id,
                    "text": text,
                    "campaign_id": (campaign or {}).get("id"),
                    "ok": res.get("ok"),
                    "response": res.get("body"),
                    "created_at": now_iso(),
                })
                actions.append({"type": "dm_auto_reply", "ok": res.get("ok")})

    return {"ok": True, "actions": actions}


# ---------------------------------------------------------------------------
# Branded Genie VIP & Show RSVP Page (Universal link for IG/TikTok/Snap/FB)
# ---------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
def root_page(saved: int = 0):
    return rsvp_page(saved=saved)


@app.get("/rsvp", response_class=HTMLResponse)
def rsvp_page(saved: int = 0):
    campaigns = get_active_campaigns()
    shows_html = ""
    for c in campaigns[:6]:
        title = escape(c.get("title", "Upcoming Show"))
        date_str = escape(c.get("date", ""))
        venue = escape(c.get("venue", ""))
        tix = c.get("ticket_url", "")
        flyer = c.get("flyer_url", "")
        shows_html += f"""
        <div class="card">
          {f'<img class="flyer" src="{escape(flyer)}" alt="{title}" />' if flyer else ''}
          <div class="meta">{date_str}{(' · ' + venue) if venue else ''}</div>
          <h3>{title}</h3>
          <p>{escape(c.get('description', ''))}</p>
          {f'<a class="btn-outline" href="{escape(tix)}" target="_blank" rel="noopener">Tickets / Info ↗</a>' if tix else ''}
        </div>
        """
    if not shows_html:
        shows_html = '<div class="card"><h3>Next Show &amp; Music Drops Coming Soon</h3><p>Join the VIP list below to get invited first.</p></div>'

    logo_img = f'<img class="logo" src="data:image/png;base64,{_LOGO_B64}" alt="{escape(BRAND_NAME)}" />' if _LOGO_B64 else ""
    banner = '<div class="ok-banner">You are on the VIP list! Watch your inbox for invites &amp; new drops.</div>' if saved else ""

    return f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>{escape(BRAND_NAME)} — Shows, VIP Invites &amp; New Music</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: #0B0C10; color: #F1F5F9; font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", sans-serif; line-height: 1.5; padding: 24px 16px 60px; }}
  .wrap {{ max-width: 520px; margin: 0 auto; }}
  .hero {{ text-align: center; margin-bottom: 24px; }}
  .logo {{ width: 78px; height: 78px; object-fit: contain; filter: drop-shadow(0 0 14px rgba(245,158,11,0.45)); margin-bottom: 10px; }}
  h1 {{ font-size: 26px; letter-spacing: -0.4px; }}
  .sub {{ color: #F59E0B; font-size: 12px; font-weight: 700; letter-spacing: 1.4px; text-transform: uppercase; margin-top: 4px; }}
  .card {{ background: #141720; border: 1px solid #262B38; border-radius: 14px; padding: 18px; margin-bottom: 14px; }}
  .flyer {{ width: 100%; border-radius: 10px; margin-bottom: 12px; display: block; }}
  .meta {{ font-size: 12px; font-weight: 700; color: #F59E0B; text-transform: uppercase; letter-spacing: 0.6px; margin-bottom: 4px; }}
  h3 {{ font-size: 18px; margin-bottom: 6px; }}
  p {{ color: #94A3B8; font-size: 14px; margin-bottom: 10px; }}
  label {{ display: block; font-size: 12px; color: #94A3B8; margin: 10px 0 4px; font-weight: 600; }}
  input {{ width: 100%; background: #0B0C10; border: 1px solid #303647; color: #F8FAFC; padding: 11px 12px; border-radius: 9px; font-size: 15px; }}
  .btn {{ width: 100%; margin-top: 14px; background: linear-gradient(135deg, #F59E0B, #D97706); color: #0B0C10; border: none; border-radius: 10px; padding: 13px; font-size: 15px; font-weight: 800; cursor: pointer; }}
  .btn-outline {{ display: inline-block; text-decoration: none; color: #F59E0B; border: 1px solid rgba(245,158,11,0.45); padding: 7px 12px; border-radius: 8px; font-size: 13px; font-weight: 700; }}
  .ok-banner {{ background: rgba(16,185,129,0.16); border: 1px solid #10B981; color: #A7F3D0; padding: 12px 14px; border-radius: 10px; margin-bottom: 16px; font-size: 14px; font-weight: 600; text-align: center; }}
</style></head>
<body><div class="wrap">
  <div class="hero">
    {logo_img}
    <h1>{escape(BRAND_NAME)}</h1>
    <div class="sub">Live Shows · G-Mix Sets · New Music</div>
  </div>
  {banner}
  {shows_html}
  <div class="card">
    <h3>Get VIP Show Invites &amp; New Releases</h3>
    <p>Drop your info once — get direct invites when {escape(BRAND_NAME)} plays near your zip code + secret G-Mix drops.</p>
    <form method="POST" action="/rsvp">
      <label>Name</label>
      <input name="name" placeholder="Your name" required />
      <label>Email</label>
      <input name="email" type="email" placeholder="you@email.com" required />
      <label>Zip Code (so I invite you to local shows)</label>
      <input name="zip_code" inputmode="numeric" maxlength="10" placeholder="e.g. 95959" />
      <label>Instagram / TikTok Handle (optional)</label>
      <input name="handle" placeholder="@yourhandle" />
      <label>City (optional)</label>
      <input name="city" placeholder="Nevada City, Grass Valley, SF…" />
      <button class="btn" type="submit">Join {escape(BRAND_NAME)} VIP List</button>
    </form>
  </div>
</div></body></html>"""


@app.post("/rsvp")
def rsvp_submit(
    name: str = Form(...),
    email: str = Form(...),
    zip_code: str = Form(default=""),
    handle: str = Form(default=""),
    city: str = Form(default=""),
):
    clean_zip = re.sub(r"[^0-9]", "", zip_code or "")[:5]
    record_vip_fan(
        email=email,
        source="rsvp_page",
        extra={"name": name.strip(), "zip_code": clean_zip, "handle": handle.strip(), "city": city.strip()},
    )
    return HTMLResponse(
        content='<meta http-equiv="refresh" content="0; url=/rsvp?saved=1" />',
        status_code=200,
    )


# ---------------------------------------------------------------------------
# GMix Studio Admin APIs (Campaigns, VIP Fans, Flyer Upload, Multi-Platform Publish)
# ---------------------------------------------------------------------------

@app.get("/api/campaigns")
def list_campaigns(x_gmix_key: Optional[str] = Header(default=None)):
    require_gmix_key(x_gmix_key)
    db = get_db()
    out = []
    for d in db.collection("campaigns").stream():
        obj = d.to_dict() or {}
        obj["id"] = d.id
        out.append(obj)
    out.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
    return {"ok": True, "campaigns": out}


@app.post("/api/campaigns")
async def upsert_campaign(request: Request, x_gmix_key: Optional[str] = Header(default=None)):
    require_gmix_key(x_gmix_key)
    body = await request.json()
    cid = body.get("id") or f"camp_{uuid.uuid4().hex[:10]}"
    doc = {
        "title": body.get("title", "Upcoming Show"),
        "date": body.get("date", ""),
        "venue": body.get("venue", ""),
        "description": body.get("description", ""),
        "keywords": body.get("keywords") or ["SHOW", "VIP", "GENIE", "MUSIC"],
        "dm_message": body.get("dm_message", ""),
        "rsvp_url": body.get("rsvp_url", ""),
        "ticket_url": body.get("ticket_url", ""),
        "flyer_url": body.get("flyer_url", ""),
        "media_ids": body.get("media_ids") or [],
        "active": bool(body.get("active", True)),
        "is_default": bool(body.get("is_default", False)),
        "updated_at": now_iso(),
    }
    get_db().collection("campaigns").document(cid).set(doc, merge=True)
    doc["id"] = cid
    return {"ok": True, "campaign": doc}


@app.get("/api/fans")
def list_fans(
    zips: str = Query(default="", description="Comma-separated 5-digit zip codes, e.g. 95959,95945"),
    city: str = Query(default="", description="Optional case-insensitive city filter"),
    x_gmix_key: Optional[str] = Header(default=None),
):
    require_gmix_key(x_gmix_key)
    zip_set = {z.strip()[:5] for z in zips.split(",") if z.strip()}
    city_q = city.strip().lower()
    fans = []
    for d in get_db().collection("vip_fans").stream():
        obj = d.to_dict() or {}
        obj["id"] = d.id
        if zip_set and (obj.get("zip_code") or "")[:5] not in zip_set:
            continue
        if city_q and city_q not in (obj.get("city") or "").lower():
            continue
        fans.append(obj)
    fans.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
    return {"ok": True, "count": len(fans), "filters": {"zips": sorted(zip_set), "city": city_q}, "fans": fans}


@app.post("/api/upload-flyer")
async def upload_flyer(request: Request, x_gmix_key: Optional[str] = Header(default=None)):
    require_gmix_key(x_gmix_key)
    if not FLYERS_BUCKET:
        raise HTTPException(status_code=500, detail="FLYERS_BUCKET not configured")
    body = await request.json()
    filename = re.sub(r"[^A-Za-z0-9._-]+", "_", body.get("filename", f"flyer_{int(time.time())}.png"))
    content_type = body.get("content_type", "image/png")
    raw = base64.b64decode(body["data_base64"])
    blob_name = f"flyers/{int(time.time())}_{filename}"
    bucket = get_gcs().bucket(FLYERS_BUCKET)
    blob = bucket.blob(blob_name)
    blob.upload_from_string(raw, content_type=content_type)
    public_url = f"https://storage.googleapis.com/{FLYERS_BUCKET}/{blob_name}"
    return {"ok": True, "url": public_url, "blob": blob_name}


async def refresh_tiktok_token() -> Optional[str]:
    client_key = get_secret("tiktok-client-key")
    client_secret = get_secret("tiktok-client-secret")
    refresh_token = get_secret("tiktok-refresh-token")
    if not (client_key and client_secret and refresh_token):
        return None
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(
            "https://open.tiktokapis.com/v2/oauth/token/",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={
                "client_key": client_key,
                "client_secret": client_secret,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
        )
        data = r.json()
        access = data.get("access_token")
        new_refresh = data.get("refresh_token")
        if new_refresh and new_refresh != refresh_token:
            put_secret_version("tiktok-refresh-token", new_refresh)
        return access


async def refresh_snapchat_token() -> Optional[str]:
    client_id = get_secret("snapchat-client-id")
    client_secret = get_secret("snapchat-client-secret")
    refresh_token = get_secret("snapchat-refresh-token")
    if not (client_id and client_secret and refresh_token):
        return None
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(
            "https://accounts.snapchat.com/login/oauth2/access_token",
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
        )
        data = r.json()
        access = data.get("access_token")
        new_refresh = data.get("refresh_token")
        if new_refresh and new_refresh != refresh_token:
            put_secret_version("snapchat-refresh-token", new_refresh)
        return access


@app.post("/api/publish")
async def publish_show(request: Request, x_gmix_key: Optional[str] = Header(default=None)):
    """
    Publishes a show/release announcement to selected platforms:
      platforms: ["instagram", "facebook", "tiktok", "snapchat"]
      image_url / video_url: public HTTPS URL (e.g., from /api/upload-flyer)
      caption: post copy
      campaign_id: optional campaign ID to link the published IG media_id for Comment-to-DM!
    """
    require_gmix_key(x_gmix_key)
    body = await request.json()
    platforms = body.get("platforms") or ["instagram", "facebook"]
    caption = body.get("caption", "")
    image_url = body.get("image_url", "")
    video_url = body.get("video_url", "")
    campaign_id = body.get("campaign_id", "")
    results: Dict[str, Any] = {}

    async with httpx.AsyncClient(timeout=60) as client:
        # 1. Instagram (Photo or Reel)
        if "instagram" in platforms:
            token = get_secret("meta-page-access-token")
            ig_id = get_secret("meta-ig-account-id")
            if not (token and ig_id):
                results["instagram"] = {"ok": False, "error": "Meta IG token/ID not configured"}
            else:
                create_params = {"caption": caption, "access_token": token}
                if video_url:
                    create_params["media_type"] = "REELS"
                    create_params["video_url"] = video_url
                else:
                    create_params["image_url"] = image_url
                c_res = await client.post(f"{GRAPH_BASE}/{ig_id}/media", data=create_params)
                c_json = c_res.json()
                creation_id = c_json.get("id")
                if not creation_id:
                    results["instagram"] = {"ok": False, "step": "create_container", "body": c_json}
                else:
                    p_res = await client.post(
                        f"{GRAPH_BASE}/{ig_id}/media_publish",
                        data={"creation_id": creation_id, "access_token": token},
                    )
                    p_json = p_res.json()
                    media_id = p_json.get("id")
                    results["instagram"] = {"ok": bool(media_id), "media_id": media_id, "body": p_json}
                    # Auto-attach published IG media_id to campaign so Comment-to-DM works immediately!
                    if media_id and campaign_id:
                        get_db().collection("campaigns").document(campaign_id).set(
                            {"media_ids": firestore.ArrayUnion([media_id]), "updated_at": now_iso()},
                            merge=True,
                        )

        # 2. Facebook Page
        if "facebook" in platforms:
            token = get_secret("meta-page-access-token")
            page_id = get_secret("meta-page-id")
            if not (token and page_id):
                results["facebook"] = {"ok": False, "error": "Meta Page token/ID not configured"}
            else:
                if image_url:
                    fb_res = await client.post(
                        f"{GRAPH_BASE}/{page_id}/photos",
                        data={"url": image_url, "caption": caption, "access_token": token},
                    )
                else:
                    fb_res = await client.post(
                        f"{GRAPH_BASE}/{page_id}/feed",
                        data={"message": caption, "access_token": token},
                    )
                fb_json = fb_res.json()
                results["facebook"] = {"ok": "id" in fb_json, "body": fb_json}

        # 3. TikTok (Inbox Draft Upload via PULL_FROM_URL — works even pre-audit!)
        if "tiktok" in platforms:
            tt_access = await refresh_tiktok_token()
            if not tt_access:
                results["tiktok"] = {"ok": False, "error": "TikTok OAuth not configured"}
            elif not video_url:
                results["tiktok"] = {"ok": False, "error": "TikTok Content Posting requires a vertical video_url (MP4)"}
            else:
                tt_res = await client.post(
                    "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/",
                    headers={
                        "Authorization": f"Bearer {tt_access}",
                        "Content-Type": "application/json; charset=UTF-8",
                    },
                    json={"source_info": {"source": "PULL_FROM_URL", "video_url": video_url}},
                )
                results["tiktok"] = {"ok": tt_res.status_code < 300, "body": tt_res.json()}

        # 4. Snapchat Public Profile (when allowlisted)
        if "snapchat" in platforms:
            snap_access = await refresh_snapchat_token()
            snap_profile = get_secret("snapchat-profile-id")
            if not (snap_access and snap_profile):
                results["snapchat"] = {"ok": False, "error": "Snapchat OAuth / Public Profile ID not configured"}
            else:
                results["snapchat"] = {
                    "ok": False,
                    "note": "Snapchat token is active; Public Profile Story upload activates once Snap allowlists your Client ID.",
                }

    return {"ok": True, "results": results}


@app.post("/cron/tick")
async def cron_tick():
    """Called by Cloud Scheduler every 6 hours to keep OAuth refresh tokens healthy."""
    refreshed = {}
    if get_secret("tiktok-refresh-token"):
        refreshed["tiktok"] = bool(await refresh_tiktok_token())
    if get_secret("snapchat-refresh-token"):
        refreshed["snapchat"] = bool(await refresh_snapchat_token())
    return {"ok": True, "refreshed": refreshed, "time": now_iso()}
