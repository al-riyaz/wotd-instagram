"""ONE-TIME, run on your own computer: get a YouTube refresh token.

    pip install requests
    python setup_youtube_token.py <CLIENT_ID> <CLIENT_SECRET>

Opens a browser to sign in with the Google account that owns the
channel, then prints the refresh token. Save it as the GitHub secret
YT_REFRESH_TOKEN. Also prints your playlists so you can copy the id for
YT_PLAYLIST_ID.
"""
import http.server
import sys
import threading
import urllib.parse
import webbrowser

import requests

SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube"
PORT = 8765
REDIRECT = f"http://127.0.0.1:{PORT}/"


def main(client_id, client_secret):
    got = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            got["code"] = q.get("code", [None])[0]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Done - you can close this tab.")

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", PORT), H)
    t = threading.Thread(target=srv.handle_request, daemon=True)
    t.start()

    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": REDIRECT, "response_type": "code",
        "scope": SCOPES, "access_type": "offline", "prompt": "consent",
    })
    print("Opening browser... if it doesn't open, visit:\n", url)
    webbrowser.open(url)
    t.join()
    if not got.get("code"):
        sys.exit("No code returned (sign-in cancelled?).")

    r = requests.post("https://oauth2.googleapis.com/token", data={
        "code": got["code"], "client_id": client_id, "client_secret": client_secret,
        "redirect_uri": REDIRECT, "grant_type": "authorization_code",
    }, timeout=30)
    r.raise_for_status()
    tok = r.json()
    print("\nYT_REFRESH_TOKEN =", tok.get("refresh_token"))

    pl = requests.get("https://www.googleapis.com/youtube/v3/playlists",
                      params={"part": "snippet", "mine": "true", "maxResults": 50},
                      headers={"Authorization": f"Bearer {tok['access_token']}"},
                      timeout=30).json()
    print("\nYour playlists (copy one id into YT_PLAYLIST_ID):")
    for p in pl.get("items", []):
        print(f"  {p['id']}  {p['snippet']['title']}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
