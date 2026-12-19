"""Send the day's post to your Telegram, ready to forward or paste into
WhatsApp (Channel / Status) and ShareChat by hand.

Sends:
  1. the post image + follow card as one album, with the caption
  2. the vertical Short video (for WhatsApp Status / ShareChat / Moj)

Uses the same bot as Monoloop: secrets TELEGRAM_BOT_TOKEN and
TELEGRAM_CHAT_ID. Skipped if they're not set. Free.
"""
import json
import os

import requests

API = "https://api.telegram.org/bot{token}/{method}"
CAPTION_LIMIT = 1024   # Telegram's limit for media captions


def _call(method, data, files):
    url = API.format(token=os.environ["TELEGRAM_BOT_TOKEN"], method=method)
    r = requests.post(url, data=data, files=files, timeout=120)
    body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code >= 400 or not body.get("ok", False):
        raise RuntimeError(f"Telegram {method} failed ({r.status_code}): "
                           f"{body.get('description') or r.text[:200]}")
    return body


def send_to_telegram(images, caption, video_path=None):
    chat = os.environ["TELEGRAM_CHAT_ID"]
    cap = caption if len(caption) <= CAPTION_LIMIT else caption[:CAPTION_LIMIT - 1] + "…"

    files, media = {}, []
    for i, path in enumerate(images):
        key = f"img{i}"
        with open(path, "rb") as f:
            files[key] = (os.path.basename(path), f.read())
        item = {"type": "photo", "media": f"attach://{key}"}
        if i == 0:
            item["caption"] = cap
        media.append(item)

    if len(media) == 1:
        _call("sendPhoto", {"chat_id": chat, "caption": cap},
              {"photo": files["img0"]})
    else:
        _call("sendMediaGroup", {"chat_id": chat, "media": json.dumps(media)}, files)

    if video_path:
        with open(video_path, "rb") as f:
            _call("sendVideo",
                  {"chat_id": chat, "supports_streaming": "true",
                   "caption": "Short version (WhatsApp Status / ShareChat / Moj)"},
                  {"video": (os.path.basename(video_path), f.read())})
