#!/usr/bin/env python3
"""
The Genie — Owned TikTok Ads MCP Server (Stdio / MCPServer).
Drives TikTok Marketing API v1.3 directly from Orca/Antigravity with:
  - 100% GCP Secret Manager credential storage (zero plaintext tokens on disk)
  - Strict Total/Lifetime Budget + Auto End-Date guardrails (enforces TikTok's $20/day floor check)
  - Strict US 5-digit Zip-Code targeting presets (never leaks whole-US)
  - Supports both direct HQ Master MP4 upload (with MD5 signature) and Spark Ads (organic post boost)
  - Uses Access-Token HTTP header with zero token logging
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import subprocess
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

PROJECT_ID = os.environ.get("GCP_PROJECT_ID", "my-ai-project-516923")
TIKTOK_API_BASE = "https://business-api.tiktok.com/open_api/v1.3"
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

mcp = MCPServer("tiktok-ads")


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


def _access_token() -> str:
    tok = _get_secret("tiktok-ads-access-token", required=False)
    if tok:
        return tok
    raise RuntimeError(
        "No 'tiktok-ads-access-token' found in GCP Secret Manager yet. "
        "Run: python3 /Users/genielove/GMixStudio/scripts/social_oauth_setup.py "
        f"--project {PROJECT_ID} --tiktok-ads-token"
    )


def _advertiser_id() -> str:
    adv = _get_secret("tiktok-advertiser-id", required=False)
    if adv:
        return adv
    raise RuntimeError(
        "No 'tiktok-advertiser-id' found in GCP Secret Manager yet. "
        "Run: python3 /Users/genielove/GMixStudio/scripts/social_oauth_setup.py "
        f"--project {PROJECT_ID} --tiktok-ads-token"
    )


def _tiktok_api(
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    files: dict[str, Any] | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    token = _access_token()
    url = f"{TIKTOK_API_BASE}/{path.lstrip('/')}"
    headers = {"Access-Token": token}
    with httpx.Client(timeout=timeout, headers=headers) as client:
        if method.upper() == "GET":
            encoded_params = {}
            for k, v in (params or {}).items():
                encoded_params[k] = json.dumps(v) if isinstance(v, (list, dict)) else v
            r = client.get(url, params=encoded_params)
        elif method.upper() == "POST":
            if files:
                r = client.post(url, data=data or {}, files=files)
            else:
                r = client.post(url, json=json_body or {})
        else:
            raise ValueError(f"Unsupported HTTP method: {method}")

    try:
        body = r.json()
    except Exception:
        body = {"raw": r.text}
    if r.status_code >= 400 or body.get("code", 0) != 0:
        raise RuntimeError(f"TikTok API error ({r.status_code}) on {path}: {json.dumps(body)}")
    return body.get("data") or {}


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
        zips.extend([z.strip()[:5] for z in zip_codes if z.strip()])
    deduped = list(dict.fromkeys(zips))
    if not deduped:
        raise ValueError("Provide either a 'region' preset (e.g. 'nevada-city') or 'zip_codes'.")
    return deduped


def _lookup_tiktok_zipcode_ids(advertiser_id: str, zips: list[str]) -> list[str]:
    """Resolve 5-digit US zip codes to TikTok Marketing API location_ids (US zipcodes)."""
    res = _tiktok_api(
        "POST",
        "/tool/targeting/search/",
        json_body={
            "advertiser_id": advertiser_id,
            "search_type": "ZIPCODE",
            "keywords": zips,
            "geo_types": ["ZIPCODE"],
        },
    )
    found: dict[str, str] = {}
    for item in res.get("geos") or res.get("list") or []:
        name = str(item.get("name") or item.get("zipcode") or "").strip()
        loc_id = str(item.get("location_id") or item.get("id") or "").strip()
        if name and loc_id:
            found[name[:5]] = loc_id
    ids = [found[z] for z in zips if z in found]
    if not ids:
        raise RuntimeError(
            f"TikTok did not match any US zip codes from {zips}. Raw lookup: {json.dumps(res)}"
        )
    return ids


def _file_md5(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


@mcp.tool()
def list_zip_presets() -> dict[str, Any]:
    """List saved local tour zip-code targeting presets (nevada-city, sf-bay, sacramento, tahoe, santa-cruz)."""
    return ZIP_PRESETS


@mcp.tool()
def tiktok_ads_status() -> dict[str, Any]:
    """Verify TikTok Ads MCP connectivity, GCP Secret Manager token, and Advertiser account status."""
    try:
        adv_id = _advertiser_id()
        _access_token()
    except Exception as e:
        return {"connected": False, "error": str(e)}

    info = _tiktok_api(
        "GET",
        "/advertiser/info/",
        params={
            "advertiser_ids": [adv_id],
            "fields": ["advertiser_id", "name", "status", "currency", "timezone", "balance"],
        },
    )
    accts = info.get("list") or []
    return {
        "connected": True,
        "advertiser_id": adv_id,
        "advertiser": accts[0] if accts else info,
    }


@mcp.tool()
def list_campaigns(limit: int = 15) -> dict[str, Any]:
    """List recent TikTok ad campaigns with status, objective, and budget."""
    adv_id = _advertiser_id()
    res = _tiktok_api(
        "GET",
        "/campaign/get/",
        params={"advertiser_id": adv_id, "page_size": limit},
    )
    return {"advertiser_id": adv_id, "campaigns": res.get("list") or []}


@mcp.tool()
def get_ad_insights(
    campaign_id: str | None = None,
    days_back: int = 7,
) -> dict[str, Any]:
    """Get real-time TikTok ad performance (spend, impressions, reach, clicks, CTR, CPC, video plays).

    Args:
        campaign_id: Optional campaign ID filter; omit for all campaigns in date window.
        days_back: Number of days to look back (default 7).
    """
    adv_id = _advertiser_id()
    end_dt = datetime.now(timezone.utc).date()
    start_dt = end_dt - timedelta(days=max(1, days_back))
    params: dict[str, Any] = {
        "advertiser_id": adv_id,
        "report_type": "BASIC",
        "data_level": "AUCTION_CAMPAIGN",
        "dimensions": ["campaign_id"],
        "metrics": [
            "campaign_name", "spend", "impressions", "reach", "clicks",
            "ctr", "cpc", "cpm", "video_play_actions", "profile_visits",
        ],
        "start_date": start_dt.isoformat(),
        "end_date": end_dt.isoformat(),
    }
    if campaign_id:
        params["filtering"] = [
            {"field_name": "campaign_ids", "filter_type": "IN", "filter_value": json.dumps([campaign_id])}
        ]
    res = _tiktok_api("GET", "/report/integrated/get/", params=params)
    return {
        "advertiser_id": adv_id,
        "start_date": start_dt.isoformat(),
        "end_date": end_dt.isoformat(),
        "rows": res.get("list") or [],
    }


@mcp.tool()
def set_campaign_status(campaign_id: str, status: str) -> dict[str, Any]:
    """Pause or activate a TikTok Campaign ('ENABLE' or 'DISABLE'; 'ACTIVE'/'PAUSED' also accepted)."""
    adv_id = _advertiser_id()
    st = status.strip().upper()
    mapping = {"ACTIVE": "ENABLE", "ENABLE": "ENABLE", "PAUSED": "DISABLE", "DISABLE": "DISABLE"}
    if st not in mapping:
        raise ValueError("status must be 'ENABLE'/'ACTIVE' or 'DISABLE'/'PAUSED'")
    op = mapping[st]
    res = _tiktok_api(
        "POST",
        "/campaign/status/update/",
        json_body={
            "advertiser_id": adv_id,
            "campaign_ids": [campaign_id],
            "operation_status": op,
        },
    )
    return {"campaign_id": campaign_id, "operation_status": op, "result": res}


@mcp.tool()
def upload_ad_video(video_path: str, file_name: str | None = None) -> dict[str, Any]:
    """Upload a local HQ MP4 video directly to TikTok's Ad Video Library (computes required MD5 signature)."""
    abs_path = os.path.expanduser(video_path)
    if not os.path.isfile(abs_path):
        raise FileNotFoundError(f"Video file not found: {abs_path}")

    adv_id = _advertiser_id()
    md5_hex = _file_md5(abs_path)
    fname = file_name or os.path.basename(abs_path)
    with open(abs_path, "rb") as f:
        res = _tiktok_api(
            "POST",
            "/file/video/ad/upload/",
            data={
                "advertiser_id": adv_id,
                "upload_type": "UPLOAD_BY_FILE",
                "video_signature": md5_hex,
                "file_name": fname,
            },
            files={"video_file": (fname, f, "video/mp4")},
            timeout=300.0,
        )
    # TikTok returns a list or single dict containing video_id
    item = res[0] if isinstance(res, list) and res else res
    return {
        "video_id": item.get("video_id"),
        "poster_url": item.get("video_cover_url"),
        "file": abs_path,
        "md5": md5_hex,
        "size_mb": round(os.path.getsize(abs_path) / (1024 * 1024), 2),
        "raw": item,
    }


@mcp.tool()
def launch_show_ad(
    show_name: str,
    video_path: str,
    ad_text: str,
    end_time_utc: str,
    total_budget_usd: float = 40.0,
    start_time_utc: str | None = None,
    region: str | None = "nevada-city",
    zip_codes: list[str] | None = None,
    destination_url: str = DEFAULT_RSVP_URL,
    display_name: str = "The Genie",
    call_to_action: str = "LEARN_MORE",
    spark_post_id: str | None = None,
    activate_immediately: bool = False,
) -> dict[str, Any]:
    """End-to-end 1-call TikTok local show ad launcher (strict total budget, auto end-date, strict US zips).

    Note: TikTok enforces a minimum Ad Group budget of $20/day across scheduled days.
    Example: 2-day Thu-Fri blitz = $40 total; 1-day Fri blitz = $20 total.

    Args:
        show_name: Short campaign name (e.g. 'The Genie — Elixart Dec 18').
        video_path: Absolute path to local HQ Master MP4 (ignored if spark_post_id is provided).
        ad_text: TikTok ad caption (keep under 100 chars for clean display).
        end_time_utc: Stop time in 'YYYY-MM-DD HH:MM:SS' UTC (e.g. '2026-12-19 05:00:00' for 9 PM PST Fri Dec 18).
        total_budget_usd: Hard total lifetime budget cap in USD (must be >= $20 * scheduled days).
        start_time_utc: Optional start time in 'YYYY-MM-DD HH:MM:SS' UTC (defaults to 10 min from now).
        region: Preset key from list_zip_presets (default 'nevada-city'), or None if passing custom zip_codes.
        zip_codes: Optional list of 5-digit US zip codes.
        destination_url: RSVP landing URL (defaults to live Genie RSVP page).
        display_name: Brand name shown on standard ad (default 'The Genie').
        call_to_action: TikTok CTA enum (e.g. 'LEARN_MORE', 'GET_TICKETS_NOW', 'SIGN_UP').
        spark_post_id: Optional existing TikTok organic video/Spark auth item ID to boost directly.
        activate_immediately: False (default) creates everything DISABLED/PAUSED for safety review; True sets ENABLE.
    """
    adv_id = _advertiser_id()
    zips = _resolve_zips(region, zip_codes)
    op_status = "ENABLE" if activate_immediately else "DISABLE"

    now_utc = datetime.now(timezone.utc)
    start_dt = (
        datetime.strptime(start_time_utc, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        if start_time_utc
        else (now_utc + timedelta(minutes=10))
    )
    end_dt = datetime.strptime(end_time_utc, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    if end_dt <= start_dt:
        raise ValueError("end_time_utc must be after start_time_utc.")

    # Enforce TikTok's $20/day minimum check up front so API calls never surprise you
    days = max(1, int((end_dt - start_dt).total_seconds() // 86400) + 1)
    min_budget = 20.0 * days
    if total_budget_usd < min_budget:
        raise ValueError(
            f"TikTok requires >= $20/day across {days} scheduled day(s) (min ${min_budget:.0f} USD). "
            f"Either raise total_budget_usd to >= {min_budget:.0f} or narrow start_time_utc closer to the show."
        )

    # 1. Resolve US 5-digit zip codes to TikTok location IDs
    zipcode_ids = _lookup_tiktok_zipcode_ids(adv_id, zips)

    # 2. Upload video (unless boosting an existing organic Spark post)
    video_id = None
    if not spark_post_id:
        up = upload_ad_video(video_path=video_path, file_name=os.path.basename(video_path))
        video_id = up.get("video_id")
        if not video_id:
            raise RuntimeError(f"Video upload did not return video_id: {up}")

    # 3. Create Campaign (campaign budget infinite; strict total cap enforced on Ad Group)
    camp = _tiktok_api(
        "POST",
        "/campaign/create/",
        json_body={
            "advertiser_id": adv_id,
            "campaign_name": show_name,
            "objective_type": "TRAFFIC",
            "budget_mode": "BUDGET_MODE_INFINITE",
            "operation_status": op_status,
        },
    )
    campaign_id = camp["campaign_id"]

    # 4. Create Ad Group (strict total budget + auto end-date + strict US zip codes + TikTok-only placement)
    adgroup = _tiktok_api(
        "POST",
        "/adgroup/create/",
        json_body={
            "advertiser_id": adv_id,
            "campaign_id": campaign_id,
            "adgroup_name": f"{show_name} — Local Zips ({len(zipcode_ids)})",
            "promotion_type": "WEBSITE",
            "placement_type": "PLACEMENT_TYPE_NORMAL",
            "placements": ["PLACEMENT_TIKTOK"],
            "zipcode_ids": zipcode_ids,
            "age_groups": ["AGE_18_24", "AGE_25_34", "AGE_35_44", "AGE_45_54", "AGE_55_100"],
            "budget_mode": "BUDGET_MODE_TOTAL",
            "budget": round(total_budget_usd, 2),
            "schedule_type": "SCHEDULE_START_END",
            "schedule_start_time": start_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "schedule_end_time": end_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "optimization_goal": "CLICK",
            "billing_event": "CPC",
            "bid_type": "BID_TYPE_NO_BID",
            "pacing": "PACING_MODE_SMOOTH",
            "comment_disabled": False,
            "video_download_disabled": False,
            "operation_status": op_status,
        },
    )
    adgroup_id = adgroup["adgroup_id"]

    # 5. Create Ad Creative (no auto creative optimization / AI remixing)
    creative: dict[str, Any] = {
        "ad_name": f"{show_name} — TikTok Reel Ad",
        "ad_format": "SINGLE_VIDEO",
        "ad_text": ad_text,
        "call_to_action": call_to_action,
        "landing_page_url": destination_url,
        "display_name": display_name,
        "operation_status": op_status,
    }
    if spark_post_id:
        creative["tiktok_item_id"] = spark_post_id
    else:
        creative["video_id"] = video_id

    ad = _tiktok_api(
        "POST",
        "/ad/create/",
        json_body={
            "advertiser_id": adv_id,
            "adgroup_id": adgroup_id,
            "creatives": [creative],
        },
    )
    ad_ids = ad.get("ad_ids") or []

    return {
        "ok": True,
        "operation_status": op_status,
        "advertiser_id": adv_id,
        "campaign_id": campaign_id,
        "adgroup_id": adgroup_id,
        "ad_ids": ad_ids,
        "video_id": video_id,
        "spark_post_id": spark_post_id,
        "total_budget_usd": total_budget_usd,
        "start_time_utc": start_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "end_time_utc": end_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "zip_codes": zips,
        "matched_zipcode_ids": zipcode_ids,
        "destination_url": destination_url,
        "ads_manager_url": f"https://ads.tiktok.com/i18n/perf?aadvid={adv_id}",
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
