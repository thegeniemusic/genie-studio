#!/usr/bin/env python3
"""
Genie Meta / Instagram / Facebook Account Diagnostic Probe.
Checks which Facebook Pages, linked Instagram Professional (Business/Creator)
accounts, and permissions are attached to a Meta User Access Token.

Usage:
  META_ACCESS_TOKEN="EAAG..." python3 ~/GMixStudio/scripts/meta_probe.py
  # or interactive (token hidden):
  python3 ~/GMixStudio/scripts/meta_probe.py
"""
import getpass
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

GRAPH_VERSION = "v22.0"
BASE = f"https://graph.facebook.com/{GRAPH_VERSION}"


def graph_get(path, token, params=None):
    q = dict(params or {})
    q["access_token"] = token
    url = f"{BASE}/{path.lstrip('/')}?{urllib.parse.urlencode(q)}"
    req = urllib.request.Request(url, headers={"User-Agent": "GMixStudio-MetaProbe/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            err = json.loads(raw)
        except Exception:
            err = {"raw": raw}
        return {"_http_error": e.code, "error": err}


def main():
    token = os.environ.get("META_ACCESS_TOKEN", "").strip()
    if not token and len(sys.argv) > 1:
        token = sys.argv[1].strip()
    if not token:
        print("Paste your temporary User Access Token from Meta Graph API Explorer")
        print("(https://developers.facebook.com/tools/explorer/) — input is hidden:")
        token = getpass.getpass("META_ACCESS_TOKEN: ").strip()

    if not token:
        print("No token provided. Exiting.")
        sys.exit(1)

    print("\n=== 1. Facebook User Profile ===")
    me = graph_get("me", token, {"fields": "id,name,email"})
    if "_http_error" in me:
        print("ERROR calling /me:", json.dumps(me, indent=2))
        sys.exit(1)
    print(f"  Name:  {me.get('name')}")
    print(f"  ID:    {me.get('id')}")
    print(f"  Email: {me.get('email', '(email permission not granted or hidden)')}")

    print("\n=== 2. Granted Permissions ===")
    perms = graph_get("me/permissions", token)
    granted = [p["permission"] for p in perms.get("data", []) if p.get("status") == "granted"]
    declined = [p["permission"] for p in perms.get("data", []) if p.get("status") != "granted"]
    print("  Granted :", ", ".join(sorted(granted)) or "(none)")
    if declined:
        print("  Declined:", ", ".join(sorted(declined)))

    needed = {
        "pages_show_list",
        "pages_read_engagement",
        "pages_manage_posts",
        "instagram_basic",
        "instagram_content_publish",
        "instagram_manage_comments",
        "instagram_manage_messages",
    }
    missing = sorted(needed - set(granted))
    if missing:
        print("  Missing for full GMix automation:", ", ".join(missing))
    else:
        print("  All core GMix posting + Comment-to-DM permissions are granted!")

    print("\n=== 3. Facebook Pages & Linked Instagram Professional Accounts ===")
    pages = graph_get(
        "me/accounts",
        token,
        {
            "fields": (
                "id,name,category,tasks,"
                "instagram_business_account{id,username,name,followers_count,media_count},"
                "connected_instagram_account{id,username}"
            )
        },
    )
    if "_http_error" in pages:
        print("ERROR calling /me/accounts:", json.dumps(pages, indent=2))
        sys.exit(1)

    data = pages.get("data", [])
    if not data:
        print("  No Facebook Pages found for this user/token.")
        print("  -> Make sure you selected your Genie Facebook Page during OAuth consent,")
        print("     or create/claim your Facebook Page first.")
        return

    found_ig = False
    for p in data:
        print(f"\n  Facebook Page: {p.get('name')} (ID: {p.get('id')})")
        print(f"    Category: {p.get('category')}")
        print(f"    Tasks:    {', '.join(p.get('tasks', []))}")
        ig = p.get("instagram_business_account")
        ig_conn = p.get("connected_instagram_account")
        if ig:
            found_ig = True
            print(f"    Instagram Professional Account LINKED!")
            print(f"      Username:  @{ig.get('username')}")
            print(f"      IG ID:     {ig.get('id')}")
            print(f"      Name:      {ig.get('name')}")
            print(f"      Followers: {ig.get('followers_count')}")
            print(f"      Posts:     {ig.get('media_count')}")
        elif ig_conn:
            print(f"    Connected IG found (@{ig_conn.get('username')}, ID: {ig_conn.get('id')}),")
            print("    but NOT returned as instagram_business_account -> switch IG to Business/Creator")
            print("    and re-confirm the Facebook Page link in Instagram Settings.")
        else:
            print("    Instagram Account: NOT linked to this Page.")

    print("\n=== Summary ===")
    if found_ig:
        print("  READY: Your Facebook Page + Instagram Professional account are linked and API-ready!")
    else:
        print("  ACTION NEEDED: Switch your Instagram account to Professional (Creator or Business)")
        print("  and link it to your Genie Facebook Page, then re-run this probe.")


if __name__ == "__main__":
    main()
