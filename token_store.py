"""Instagram token lifecycle, backed by a private GitHub Gist.

Why a Gist: Instagram long-lived tokens expire in ~60 days and must be
periodically refreshed (each refresh returns a NEW 60-day token). GitHub
Actions secrets can't easily rewrite themselves mid-run, so we keep the
*live* token in a private Gist that the workflow reads and writes.

Secrets involved (set in GitHub Actions):
  GIST_ID       - id of the private gist holding the token file
  GIST_TOKEN    - fine-grained PAT with Gist read/write ONLY
The Instagram token itself is NEVER a GitHub secret — it lives in the
Gist, so it never appears in Actions logs.

Gist file (token.json) shape:
  {"access_token": "...", "refreshed_at": "2026-08-02T13:00:00Z"}
"""
import os
import json
import datetime
import requests

GIST_API = "https://api.github.com/gists"
TOKEN_FILE = "token.json"
GRAPH = "https://graph.facebook.com/v21.0"


def _headers():
    return {
        "Authorization": f"Bearer {os.environ['GIST_TOKEN']}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def read_token():
    """Return the current Instagram access token from the Gist."""
    gid = os.environ["GIST_ID"]
    r = requests.get(f"{GIST_API}/{gid}", headers=_headers(), timeout=30)
    r.raise_for_status()
    content = r.json()["files"][TOKEN_FILE]["content"]
    return json.loads(content)["access_token"]


def write_token(new_token):
    """Store a refreshed token back into the Gist."""
    gid = os.environ["GIST_ID"]
    payload = {
        "files": {
            TOKEN_FILE: {
                "content": json.dumps(
                    {
                        "access_token": new_token,
                        "refreshed_at": datetime.datetime.now(
                            datetime.timezone.utc
                        ).isoformat(),
                    },
                    indent=2,
                )
            }
        }
    }
    r = requests.patch(
        f"{GIST_API}/{gid}", headers=_headers(), json=payload, timeout=30
    )
    r.raise_for_status()


def refresh_token(current_token):
    """Exchange the current long-lived token for a fresh ~60-day one.

    Returns the new token string, or the current one unchanged if the API
    declines (e.g. token too new to refresh — allowed only after 24h).
    """
    r = requests.get(
        f"{GRAPH}/oauth/access_token",
        params={
            "grant_type": "fb_exchange_token",
            "client_id": os.environ["FB_APP_ID"],
            "client_secret": os.environ["FB_APP_SECRET"],
            "fb_exchange_token": current_token,
        },
        timeout=30,
    )
    if r.status_code != 200:
        # A dead token (Meta error code 190: expired, password changed,
        # session invalidated) can never be refreshed — fail loudly so the
        # Actions run goes red and GitHub emails you, instead of pretending
        # the token is fine.
        try:
            err = r.json().get("error", {})
        except ValueError:
            err = {}
        if err.get("code") == 190:
            raise RuntimeError(
                "Instagram token is invalid and cannot be refreshed — generate a "
                "new long-lived token and paste it into the Gist's token.json. "
                f"Meta said: {err.get('message', '')[:200]}"
            )
        # Other hiccups (e.g. token too new to refresh): keep the old token.
        print(f"    ! refresh skipped: {r.status_code} {r.text[:120]}")
        return current_token
    return r.json().get("access_token", current_token)


def refresh_and_store():
    """Read -> refresh -> write. Used by both the daily and weekly jobs."""
    current = read_token()
    new = refresh_token(current)
    if new and new != current:
        write_token(new)
        print("    token refreshed and stored")
    else:
        print("    token unchanged (not refreshed this time)")
    return new


if __name__ == "__main__":
    refresh_and_store()
