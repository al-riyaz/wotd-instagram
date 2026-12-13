"""Run on your own computer once, then again every ~2 months:
get a LinkedIn token and store it in the Gist.

    pip install requests
    set GIST_ID=...  and  GIST_TOKEN=...      (same values as the repo secrets)
    python setup_linkedin_token.py <CLIENT_ID> <CLIENT_SECRET> [organization_id]

Your LinkedIn app needs the products "Share on LinkedIn" and
"Sign In with LinkedIn using OpenID Connect", and the redirect URL
http://127.0.0.1:8766/ added under Auth.

Without organization_id, posts go to your personal profile.
With it (e.g. 12345678), posts go to that company Page — that needs the
w_organization_social scope, which LinkedIn only grants after approving
your app for the Community Management API.
"""
import datetime
import http.server
import json
import os
import sys
import threading
import urllib.parse
import webbrowser

import requests

PORT = 8766
REDIRECT = f"http://127.0.0.1:{PORT}/"


def main(client_id, client_secret, org_id=None):
    scopes = "openid profile w_member_social"
    if org_id:
        scopes += " w_organization_social"
    got = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            got["code"] = q.get("code", [None])[0]
            got["error"] = q.get("error_description", [None])[0]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Done - you can close this tab.")

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", PORT), H)
    t = threading.Thread(target=srv.handle_request, daemon=True)
    t.start()
    url = "https://www.linkedin.com/oauth/v2/authorization?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": client_id,
        "redirect_uri": REDIRECT, "scope": scopes, "state": "wotd",
    })
    print("Opening browser... if it doesn't open, visit:\n", url)
    webbrowser.open(url)
    t.join()
    if not got.get("code"):
        sys.exit(f"No code returned: {got.get('error')}")

    r = requests.post("https://www.linkedin.com/oauth/v2/accessToken", data={
        "grant_type": "authorization_code", "code": got["code"],
        "redirect_uri": REDIRECT, "client_id": client_id,
        "client_secret": client_secret,
    }, timeout=30)
    r.raise_for_status()
    tok = r.json()
    access = tok["access_token"]

    if org_id:
        author = f"urn:li:organization:{org_id}"
    else:
        me = requests.get("https://api.linkedin.com/v2/userinfo",
                          headers={"Authorization": f"Bearer {access}"}, timeout=30)
        me.raise_for_status()
        author = f"urn:li:person:{me.json()['sub']}"

    expires = (datetime.datetime.now(datetime.timezone.utc)
               + datetime.timedelta(seconds=tok.get("expires_in", 5184000)))
    content = json.dumps({"access_token": access, "author_urn": author,
                          "expires_at": expires.isoformat()}, indent=2)

    gid, gtok = os.environ.get("GIST_ID"), os.environ.get("GIST_TOKEN")
    if gid and gtok:
        r = requests.patch(f"https://api.github.com/gists/{gid}",
                           headers={"Authorization": f"Bearer {gtok}",
                                    "Accept": "application/vnd.github+json"},
                           json={"files": {"linkedin_token.json": {"content": content}}},
                           timeout=30)
        r.raise_for_status()
        print(f"\nSaved linkedin_token.json to the Gist. Author: {author}. "
              f"Expires: {expires:%d %b %Y}.")
    else:
        print("\nGIST_ID / GIST_TOKEN not set — paste this into a Gist file "
              "named linkedin_token.json:\n")
        print(content)


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    main(*sys.argv[1:])
