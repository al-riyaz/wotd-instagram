"""Translate the word + definition into Tamil using Google's Gemini API.

Single dictionary words are where generic MT engines stumble on sense,
so we pass the English definition to pin the intended meaning and ask
for structured JSON back.

Endpoint: generativelanguage.googleapis.com/v1beta/models/{model}:generateContent
Auth: x-goog-api-key header (key from Google AI Studio).

Resilience: if the main model is overloaded (503) or rate-limited (429),
we wait and retry, then fall back to other Flash models, which usually
have spare capacity when one is busy.
"""
import os
import json
import time
import requests

# Override with GEMINI_MODEL to pin a specific one.
MODEL = os.environ.get("GEMINI_MODEL") or "gemini-2.5-flash"
# Tried in order if MODEL keeps failing. Override with
# GEMINI_FALLBACK_MODELS (comma-separated).
FALLBACKS = [m.strip() for m in (os.environ.get("GEMINI_FALLBACK_MODELS")
             or "gemini-flash-latest,gemini-flash-lite-latest").split(",") if m.strip()]
BASE = "https://generativelanguage.googleapis.com/v1beta/models"
RETRYABLE = {429, 500, 502, 503, 504}
WAITS = (10, 30)   # seconds between attempts on the same model


def _call(model, api_key, body):
    """Try one model a few times. Returns the response JSON, or None if the
    model stays unavailable so the caller can move on to a fallback."""
    for attempt in range(len(WAITS) + 1):
        resp = None
        try:
            resp = requests.post(
                f"{BASE}/{model}:generateContent",
                headers={"x-goog-api-key": api_key,
                         "Content-Type": "application/json"},
                json=body, timeout=60,
            )
        except requests.RequestException as e:
            print(f"    {model}: network error {e}")
        if resp is not None:
            if resp.status_code < 400:
                return resp.json()
            if resp.status_code == 404:
                print(f"    {model}: not found, skipping")
                return None
            if resp.status_code not in RETRYABLE:
                resp.raise_for_status()      # 400/401/403: config problem, stop
        code = resp.status_code if resp is not None else "network"
        if attempt < len(WAITS):
            print(f"    {model}: {code}, retry in {WAITS[attempt]}s...")
            time.sleep(WAITS[attempt])
    print(f"    {model}: still failing, trying next model")
    return None


def translate(word, definition):
    api_key = os.environ["GEMINI_API_KEY"]

    prompt = f"""Translate this English dictionary word into Tamil.

Word: {word}
Definition (use this to pick the correct sense): {definition or "(not given — use the most common sense)"}

Return:
- "word": the Tamil translation of the word
- "gloss": a short (max 8 word) definition in Tamil
- "en": a plain one-sentence English definition (max 20 words) for that sense

Respond with ONLY valid JSON, no markdown, in this exact shape:
{{"word": "...", "gloss": "...", "en": "..."}}"""

    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }

    data = None
    for model in [MODEL] + [m for m in FALLBACKS if m != MODEL]:
        data = _call(model, api_key, body)
        if data is not None:
            break
    if data is None:
        raise RuntimeError("Gemini unavailable on every model; try again later")

    # Extract text from the first candidate's parts
    text = "".join(
        part.get("text", "")
        for part in data["candidates"][0]["content"]["parts"]
    )
    text = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    return json.loads(text)


if __name__ == "__main__":
    print(json.dumps(
        translate("comely", "having a pleasing appearance; pretty or attractive"),
        indent=2, ensure_ascii=False,
    ))
