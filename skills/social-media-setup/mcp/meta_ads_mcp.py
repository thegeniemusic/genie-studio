#!/usr/bin/env python3
"""
The Genie — Owned Meta Ads MCP Server (Stdio / FastMCP).
Drives Meta Marketing API (act_41413501) directly from Orca/Antigravity with:
  - 100% GCP Secret Manager credential storage (zero plaintext tokens on disk)
  - Strict Lifetime Budget + Auto End-Date guardrails
  - Strict Zip-Code targeting presets (never leaks whole-US)
  - ALL Meta AI creative overrides forced OPT_OUT (no AI images, music, overlays, or translations)
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import time
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

PROJECT_ID = os.environ.get("GCP_PROJECT_ID", "my-ai-project-516923")
GRAPH_VERSION = os.environ.get("META_GRAPH_VERSION", "v22.0")
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_VERSION}"
DEFAULT_RSVP_URL = os.environ.get(
    "GENIE_RSVP_URL",
    "https://genie-marketing-engine-fqmwj3x4ba-uw.a.run.app",
)

ZIP_PRESETS: dict[str, dict[str, Any]] = {
    "nevada-city": {
        "label": "Nevada City / Grass Valley / Foothills",
        "zips": [
            "95959", "95945", "95924", "95949", "95946",
            "95975", "95960", "95603", "95602", "95713",
        ],
    },
    "sf-bay": {
        "label": "San Francisco + Oakland + Berkeley + Marin",
        "zips": [
            "94102", "94103", "94107", "94110", "94114", "94117", "94122",
            "94607", "94609", "94610", "94611", "94612",
            "94702", "94703", "94704", "94705",
            "94901", "94941", "94965",
        ],
    },
    "sacramento": {
        "label": "Midtown / Downtown Sacramento + Davis",
        "zips": [
            "95811", "95814", "95816", "95817", "95818", "95819",
            "95616", "95618",
        ],
    },
    "tahoe": {
        "label": "Truckee / North & South Lake Tahoe",
        "zips": [
            "96161", "96145", "96146", "96143", "96148", "96150",
        ],
    },
    "santa-cruz": {
        "label": "Santa Cruz / Capitola / Felton",
        "zips": [
            "95060", "95062", "95065", "95010", "95018", "95003",
        ],
    },
}

mcp = MCPServer("meta-ads")


def _get_secret(secret_id: str, required: bool = True) -> str:
    """Fetch latest enabled secret directly from GCP Secret Manager."""
    p = subprocess.run(
        [
            "gcloud", "secrets", "versions", "access", "latest",
            "--secret", secret_id,
            "--project", PROJECT_ID,
        ],
        capture_output=True,
        text=True,
        timeout=15,
    )
    if p.returncode != 0:
        if required:
            raise RuntimeError(
                f"GCP Secret '{secret_id}' missing or inaccessible in project '{PROJECT_ID}': "
                f"{p.stderr.strip()}"
            )
        return ""
    return p.stdout.strip()


def _ads_token() -> str:
    tok = _get_secret("meta-ads-access-token", required=False)
    if tok:
        return tok
    raise RuntimeError(
        "No 'meta-ads-access-token' found in GCP Secret Manager yet. "
        "Run: python3 /Users/genielove/GMixStudio/scripts/social_oauth_setup.py "
        f"--project {PROJECT_ID} --meta-ads-token"
    )


def _ad_account_id() -> str:
    acct = _get_secret("meta-ad-account-id", required=False) or "act_41413501"
    return acct if acct.startswith("act_") else f"act_{acct}"


def _page_id() -> str:
    return _get_secret("meta-page-id", required=False) or "64974114884"


def _ig_account_id() -> str:
    return _get_secret("meta-ig-account-id", required=False) or "17841400126577103"


def _graph(
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    files: dict[str, Any] | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    token = _ads_token()
    url = f"{GRAPH_BASE}/{path.lstrip('/')}"
    headers = {"Authorization": f"Bearer {token}"}
    q = dict(params or {})
    with httpx.Client(timeout=timeout, headers=headers) as client:
        if method.upper() == "GET":
            r = client.get(url, params=q)
        elif method.upper() == "POST":
            if files:
                r = client.post(url, params=q, data=data or {}, files=files)
            else:
                r = client.post(url, data=dict(data or {}))
        else:
            raise ValueError(f"Unsupported HTTP method: {method}")
    try:
        body = r.json()
    except Exception:
        body = {"raw": r.text}
    if r.status_code >= 400 or "error" in body:
        raise RuntimeError(f"Meta API error ({r.status_code}) on {path}: {json.dumps(body)}")
    return body


def _strict_no_ai_creative_spec() -> dict[str, Any]:
    """Forcibly opt out of ALL Meta AI creative distortions (no CHAT WITH US, no AI music, no overlays)."""
    opt_out = {"enroll_status": "OPT_OUT"}
    return {
        "creative_features_spec": {
            "standard_enhancements": opt_out,
            "image_touchups": opt_out,
            "inline_comment": opt_out,
            "text_optimizations": opt_out,
            "enhance_cta": opt_out,
            "video_auto_crop": opt_out,
            "adapt_to_placement": opt_out,
            "add_text_overlay": opt_out,
            "image_templates": opt_out,
            "text_translation": opt_out,
        }
    }


def _resolve_zips(region: str | None, zip_codes: list[str] | None) -> list[str]:
    zips: list[str] = []
    if region:
        key = region.strip().lower()
        if key not in ZIP_PRESETS:
            raise ValueError(
                f"Unknown region '{region}'. Available presets: {', '.join(sorted(ZIP_PRESETS))}"
            )
        zips.extend(ZIP_PRESETS[key]["zips"])
    if zip_codes:
        zips.extend([z.strip() for z in zip_codes if z.strip()])
    deduped = list(dict.fromkeys(zips))
    if not deduped:
        raise ValueError("Provide either a 'region' preset (e.g. 'nevada-city') or 'zip_codes'.")
    return deduped


@mcp.tool()
def list_zip_presets() -> dict[str, Any]:
    """List saved local tour zip-code targeting presets (e.g. nevada-city, sf-bay, sacramento, tahoe)."""
    return ZIP_PRESETS


@mcp.tool()
def meta_ads_status() -> dict[str, Any]:
    """Verify Meta Ads MCP connectivity, GCP Secret Manager token, ad account balance/status, and linked Page/IG."""
    acct_id = _ad_account_id()
    try:
        token = _ads_token()
    except Exception as e:
        return {
            "connected": False,
            "ad_account_id": acct_id,
            "page_id": _page_id(),
            "ig_account_id": _ig_account_id(),
            "error": str(e),
        }

    acct = _graph(
        "GET",
        acct_id,
        params={"fields": "id,name,account_status,currency,amount_spent,balance,disable_reason"},
    )
    dbg = _graph(
        "GET",
        "debug_token",
        params={"input_token": token},
    ).get("data", {})
    return {
        "connected": True,
        "ad_account": acct,
        "page_id": _page_id(),
        "ig_account_id": _ig_account_id(),
        "token_scopes": dbg.get("scopes", []),
        "token_expires_at": dbg.get("expires_at"),
        "token_is_valid": dbg.get("is_valid"),
    }


@mcp.tool()
def list_campaigns(limit: int = 15) -> dict[str, Any]:
    """List recent Meta ad campaigns on The Genie's ad account with status, objective, and budget."""
    acct_id = _ad_account_id()
    res = _graph(
        "GET",
        f"{acct_id}/campaigns",
        params={
            "fields": "id,name,objective,status,effective_status,daily_budget,lifetime_budget,start_time,stop_time,created_time",
            "limit": limit,
        },
    )
    return {"ad_account_id": acct_id, "campaigns": res.get("data", [])}


@mcp.tool()
def get_ad_insights(
    campaign_id: str | None = None,
    date_preset: str = "last_7d",
) -> dict[str, Any]:
    """Get real-time Meta ad performance (spend, impressions, reach, clicks, CTR, CPC, actions).

    Args:
        campaign_id: Specific campaign ID, or omit for account-wide insights.
        date_preset: One of today, yesterday, last_7d, last_30d, maximum.
    """
    target = campaign_id or _ad_account_id()
    res = _graph(
        "GET",
        f"{target}/insights",
        params={
            "fields": "campaign_name,adset_name,impressions,reach,spend,clicks,ctr,cpc,cpm,actions,cost_per_action_type",
            "date_preset": date_preset,
        },
    )
    return {"target": target, "date_preset": date_preset, "insights": res.get("data", [])}


@mcp.tool()
def set_entity_status(entity_id: str, status: str) -> dict[str, Any]:
    """Pause or activate any Meta Campaign, Ad Set, or Ad.

    Args:
        entity_id: Meta Campaign ID, Ad Set ID, or Ad ID.
        status: Either 'PAUSED' or 'ACTIVE'.
    """
    st = status.strip().upper()
    if st not in ("PAUSED", "ACTIVE"):
        raise ValueError("status must be 'PAUSED' or 'ACTIVE'")
    res = _graph("POST", entity_id, data={"status": st})
    return {"entity_id": entity_id, "status": st, "result": res}


@mcp.tool()
def upload_ad_video(video_path: str, title: str = "The Genie Promo Reel") -> dict[str, Any]:
    """Upload a local HQ MP4 video file directly to Meta's Ad Video Library and wait until ready."""
    abs_path = os.path.expanduser(video_path)
    if not os.path.isfile(abs_path):
        raise FileNotFoundError(f"Video file not found: {abs_path}")

    acct_id = _ad_account_id()
    with open(abs_path, "rb") as f:
        res = _graph(
            "POST",
            f"{acct_id}/advideos",
            data={"title": title},
            files={"source": (os.path.basename(abs_path), f, "video/mp4")},
            timeout=300.0,
        )
    video_id = res.get("id")
    if not video_id:
        raise RuntimeError(f"Upload returned no video id: {res}")

    # Poll briefly until Meta finishes video processing (thumbnail ready)
    thumb_url = None
    for _ in range(20):
        info = _graph("GET", video_id, params={"fields": "status,picture,thumbnails"})
        vstat = (info.get("status") or {}).get("video_status")
        thumb_url = info.get("picture")
        if vstat == "ready":
            break
        if vstat == "error":
            raise RuntimeError(f"Meta failed processing video {video_id}: {info}")
        time.sleep(3)

    return {
        "video_id": video_id,
        "thumbnail_url": thumb_url,
        "file": abs_path,
        "size_mb": round(os.path.getsize(abs_path) / (1024 * 1024), 2),
    }


@mcp.tool()
def launch_show_ad(
    show_name: str,
    video_path: str,
    primary_text: str,
    headline: str,
    end_time_iso: str,
    lifetime_budget_usd: float = 20.0,
    region: str | None = "nevada-city",
    zip_codes: list[str] | None = None,
    mode: str = "website",
    destination_url: str = DEFAULT_RSVP_URL,
    description: str = "",
    age_min: int = 21,
    age_max: int = 60,
    activate_immediately: bool = False,
) -> dict[str, Any]:
    """End-to-end 1-call local show ad launcher (zero UI, zero AI distortions, strict zip & lifetime budget cap).

    Args:
        show_name: Short campaign name (e.g. 'The Genie — Elixart Dec 18').
        video_path: Absolute path to local HQ Master MP4 Reel.
        primary_text: Main Instagram & Facebook ad caption.
        headline: Bold headline next to CTA button.
        end_time_iso: ISO-8601 stop time with timezone (e.g. '2026-12-18T21:00:00-08:00').
        lifetime_budget_usd: Hard total spend cap in USD (e.g. 20.0 = never spends over $20).
        region: Preset key from list_zip_presets (default 'nevada-city'), or None if passing custom zip_codes.
        zip_codes: Optional list of 5-digit US zip codes (merged with region if both given).
        mode: 'website' (clicks go to destination_url) or 'messages' (Click-to-DM on IG/FB).
        destination_url: Landing URL when mode='website' (defaults to live Genie RSVP page).
        description: Optional sub-headline text.
        age_min: Minimum age (default 21).
        age_max: Maximum age (default 60).
        activate_immediately: False (default) creates everything PAUSED for 1-click safety review; True sets ACTIVE.
    """
    acct_id = _ad_account_id()
    page_id = _page_id()
    ig_id = _ig_account_id()
    zips = _resolve_zips(region, zip_codes)
    status = "ACTIVE" if activate_immediately else "PAUSED"
    budget_cents = int(round(lifetime_budget_usd * 100))
    if budget_cents < 500:
        raise ValueError("Meta requires a lifetime budget of at least $5.00 USD.")

    # Validate ISO timestamp
    dt_end = datetime.fromisoformat(end_time_iso)
    if dt_end.tzinfo is None:
        raise ValueError("end_time_iso must include a timezone offset, e.g. '2026-12-18T21:00:00-08:00'")
    start_iso = datetime.now(timezone.utc).isoformat()

    # 1. Upload HQ video
    vid = upload_ad_video(video_path=video_path, title=show_name)
    video_id = vid["video_id"]
    thumb_url = vid.get("thumbnail_url")

    # 2. Create Campaign (strictly ad-set lifetime budget, no special ad categories)
    m = mode.strip().lower()
    if m not in ("website", "messages"):
        raise ValueError("mode must be 'website' or 'messages'")
    objective = "OUTCOME_TRAFFIC" if m == "website" else "OUTCOME_ENGAGEMENT"

    camp = _graph(
        "POST",
        f"{acct_id}/campaigns",
        data={
            "name": show_name,
            "objective": objective,
            "status": status,
            "special_ad_categories": json.dumps([]),
            "is_adset_budget_sharing_enabled": "false",
        },
    )
    campaign_id = camp["id"]

    # 3. Create Ad Set (strict lifetime budget + strict zip codes + strict end time)
    targeting = {
        "geo_locations": {
            "zips": [{"key": f"US:{z}"} for z in zips],
            "location_types": ["home", "recent"],
        },
        "age_min": age_min,
        "age_max": age_max,
        "targeting_automation": {"advantage_audience": 0},
    }

    adset_payload: dict[str, Any] = {
        "name": f"{show_name} — Local Zips ({len(zips)})",
        "campaign_id": campaign_id,
        "lifetime_budget": str(budget_cents),
        "billing_event": "IMPRESSIONS",
        "bid_strategy": "LOWEST_COST_WITHOUT_CAP",
        "start_time": start_iso,
        "end_time": dt_end.isoformat(),
        "targeting": json.dumps(targeting),
        "status": status,
    }
    if m == "website":
        adset_payload["optimization_goal"] = "LINK_CLICKS"
        adset_payload["destination_type"] = "WEBSITE"
    else:
        adset_payload["optimization_goal"] = "CONVERSATIONS"
        adset_payload["destination_type"] = "MESSAGING_INSTAGRAM_DIRECT_MESSENGER"
        adset_payload["promoted_object"] = json.dumps({"page_id": page_id})

    adset = _graph("POST", f"{acct_id}/adsets", data=adset_payload)
    adset_id = adset["id"]

    # 4. Create Ad Creative (ALL Meta AI features forcibly OPT_OUT)
    video_data: dict[str, Any] = {
        "video_id": video_id,
        "message": primary_text,
        "title": headline,
    }
    if thumb_url:
        video_data["image_url"] = thumb_url
    if description:
        video_data["link_description"] = description

    if m == "website":
        video_data["call_to_action"] = {
            "type": "LEARN_MORE",
            "value": {"link": destination_url},
        }
    else:
        video_data["call_to_action"] = {
            "type": "SEND_MESSAGE",
            "value": {"app_destination": "MESSENGER"},
        }

    object_story_spec = {
        "page_id": page_id,
        "instagram_user_id": ig_id,
        "video_data": video_data,
    }

    creative = _graph(
        "POST",
        f"{acct_id}/adcreatives",
        data={
            "name": f"{show_name} — Creative (No AI)",
            "object_story_spec": json.dumps(object_story_spec),
            "degrees_of_freedom_spec": json.dumps(_strict_no_ai_creative_spec()),
        },
    )
    creative_id = creative["id"]

    # 5. Create Ad
    ad = _graph(
        "POST",
        f"{acct_id}/ads",
        data={
            "name": f"{show_name} — Reel Ad",
            "adset_id": adset_id,
            "creative": json.dumps({"creative_id": creative_id}),
            "status": status,
        },
    )
    ad_id = ad["id"]

    return {
        "ok": True,
        "status": status,
        "campaign_id": campaign_id,
        "adset_id": adset_id,
        "creative_id": creative_id,
        "ad_id": ad_id,
        "video_id": video_id,
        "lifetime_budget_usd": lifetime_budget_usd,
        "end_time": dt_end.isoformat(),
        "zip_codes": zips,
        "mode": m,
        "destination_url": destination_url if m == "website" else "IG/FB Direct Messages",
        "meta_ai_enhancements": "ALL OPT_OUT",
        "ads_manager_url": f"https://adsmanager.facebook.com/adsmanager/manage/ads?act={acct_id.replace('act_', '')}&selected_campaign_ids={campaign_id}",
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
