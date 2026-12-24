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


THREADS_TOKEN_FILE = "threads_token.json"
THREADS_GRAPH = "https://graph.threads.net"


def read_token(filename=TOKEN_FILE):
    """Return the access token stored in `filename` in the Gist.

    For the optional Threads file, returns None if the file doesn't exist.
    """
    gid = os.environ["GIST_ID"]
    r = requests.get(f"{GIST_API}/{gid}", headers=_headers(), timeout=30)
    r.raise_for_status()
    files = r.json()["files"]
    if filename not in files:
        # Tolerate case / stray-whitespace differences in the Gist filename.
        for name in files:
            if name.strip().lower() == filename.lower():
                filename = name
                break
        else:
            names = ", ".join(repr(n) for n in files)  # names only, never contents
            msg = f"{filename} not found in the Gist (files present: {names})"
            if filename == TOKEN_FILE:
                raise KeyError(msg)
            print(f"    ! {msg}")
            return None
    return json.loads(files[filename]["content"])["access_token"]


def write_token(new_token, filename=TOKEN_FILE):
    """Store a refreshed token back into the Gist."""
    gid = os.environ["GIST_ID"]
    payload = {
        "files": {
            filename: {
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


def token_info(token):
    """Ask Meta what kind of token this is: {'type', 'expires_at', ...}.

    Returns {} if Meta can't say (e.g. the token belongs to another app),
    and the caller then falls back to a normal refresh.
    """
    try:
        r = requests.get(
            f"{GRAPH}/debug_token",
            params={
                "input_token": token,
                "access_token": f"{os.environ['FB_APP_ID']}|{os.environ['FB_APP_SECRET']}",
            },
            timeout=30,
        )
        return (r.json().get("data") or {}) if r.status_code == 200 else {}
    except (requests.RequestException, ValueError):
        return {}


def refresh_token(current_token):
    """Exchange the current long-lived token for a fresh ~60-day one.

    Returns the new token string, or the current one unchanged if the API
    declines (e.g. token too new to refresh — allowed only after 24h).

    A never-expiring token (Meta system user) is kept as it is.
    """
    info = token_info(current_token)
    if info.get("is_valid") and info.get("expires_at") == 0:
        print(f"    {info.get('type', '')} token never expires — no refresh needed")
        return current_token
    params = {
        "grant_type": "fb_exchange_token",
        "client_id": os.environ["FB_APP_ID"],
        "client_secret": os.environ["FB_APP_SECRET"],
        "fb_exchange_token": current_token,
    }
    if info.get("type") == "SYSTEM_USER":
        # System user token created with the 60-day option.
        params["set_token_expires_in_60_days"] = "true"
    r = requests.get(f"{GRAPH}/oauth/access_token", params=params, timeout=30)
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


def refresh_threads_token(current_token):
    """Threads long-lived tokens (~60 days) refresh with th_refresh_token."""
    r = requests.get(
        f"{THREADS_GRAPH}/refresh_access_token",
        params={"grant_type": "th_refresh_token", "access_token": current_token},
        timeout=30,
    )
    if r.status_code != 200:
        try:
            err = r.json().get("error", {})
        except ValueError:
            err = {}
        if err.get("code") == 190:
            raise RuntimeError(
                "Threads token is invalid and cannot be refreshed — generate a "
                "new long-lived Threads token and paste it into the Gist's "
                f"{THREADS_TOKEN_FILE}. Meta said: {err.get('message', '')[:200]}"
            )
        print(f"    ! threads refresh skipped: {r.status_code} {r.text[:120]}")
        return current_token
    return r.json().get("access_token", current_token)


def refresh_and_store():
    """Read -> refresh -> write. Used by both the daily and weekly jobs.

    Refreshes the Instagram/Facebook token, and the Threads token too if
    threads_token.json exists in the Gist. Both are attempted; any fatal
    error is raised at the end so one doesn't block the other.
    """
    errors = []
    new = None
    try:
        current = read_token()
        new = refresh_token(current)
        if new and new != current:
            write_token(new)
            print("    token refreshed and stored")
        else:
            print("    token unchanged (not refreshed this time)")
    except Exception as e:
        errors.append(str(e))

    try:
        th_current = read_token(THREADS_TOKEN_FILE)
        if th_current:
            th_new = refresh_threads_token(th_current)
            if th_new and th_new != th_current:
                write_token(th_new, THREADS_TOKEN_FILE)
                print("    threads token refreshed and stored")
            else:
                print("    threads token unchanged (not refreshed this time)")
    except Exception as e:
        errors.append(str(e))

    if errors:
        raise RuntimeError(" | ".join(errors))
    return new


if __name__ == "__main__":
    refresh_and_store()
