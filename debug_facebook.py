"""Diagnose why Facebook posting fails (the 400 error).

Run locally with your secrets exported, or as a one-off GitHub Actions
step. It checks, in order:
  1. token validity + which permissions (scopes) it actually has
  2. the Pages you administer (with their ids)
  3. whether FB_PAGE_ID matches one of them and can mint a Page token

A 400 on the Page-token lookup is almost always: missing scope
(pages_manage_posts / pages_show_list), wrong FB_PAGE_ID, or you're not an
admin of that Page. This tells you which.

Usage:
  export GIST_ID=...  GIST_TOKEN=...  FB_PAGE_ID=...
  python debug_facebook.py
"""
import os
import requests

from token_store import read_token

GRAPH = "https://graph.facebook.com/v21.0"


def main():
    token = read_token()
    print("Token loaded from Gist.\n")

    # 1. Which permissions does this token carry?
    print("1) Token permissions:")
    r = requests.get(f"{GRAPH}/me/permissions",
                     params={"access_token": token}, timeout=30)
    if r.status_code >= 400:
        print("   ERROR:", r.json().get("error", {}).get("message", r.text))
        print("   -> The token itself is invalid/expired. Regenerate it.")
        return
    perms = {p["permission"]: p["status"] for p in r.json().get("data", [])}
    needed = ["pages_show_list", "pages_manage_posts",
              "instagram_basic", "instagram_content_publish"]
    for p in needed:
        state = perms.get(p, "MISSING")
        mark = "OK " if state == "granted" else "!! "
        print(f"   {mark}{p}: {state}")
    missing = [p for p in needed if perms.get(p) != "granted"]
    if missing:
        print(f"   -> Regenerate the token in Graph API Explorer WITH: {', '.join(missing)}")

    # 2. Which Pages can this token see / administer?
    print("\n2) Pages you administer:")
    r = requests.get(f"{GRAPH}/me/accounts",
                     params={"fields": "id,name,access_token", "access_token": token},
                     timeout=30)
    if r.status_code >= 400:
        print("   ERROR:", r.json().get("error", {}).get("message", r.text))
        return
    pages = r.json().get("data", [])
    if not pages:
        print("   (none) -> You are not an admin of any Page with this token,")
        print("            or pages_show_list wasn't granted.")
    for pg in pages:
        print(f"   - {pg['name']}  id={pg['id']}")

    # 3. Does FB_PAGE_ID match?
    page_id = os.environ.get("FB_PAGE_ID", "")
    print(f"\n3) Your FB_PAGE_ID = {page_id or '(not set)'}")
    ids = [pg["id"] for pg in pages]
    if page_id in ids:
        print("   OK — FB_PAGE_ID matches a Page you administer.")
        print("   Facebook posting should work once scopes above are all granted.")
    else:
        print("   !! FB_PAGE_ID does NOT match any Page above.")
        if ids:
            print(f"   -> Set FB_PAGE_ID to one of: {', '.join(ids)}")


if __name__ == "__main__":
    main()
