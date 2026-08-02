"""Translate the word + definition into Tamil using Google's Gemini API.

Single dictionary words are where generic MT engines stumble on sense,
so we pass the English definition to pin the intended meaning and ask
for structured JSON back.

Endpoint: generativelanguage.googleapis.com/v1beta/models/{model}:generateContent
Auth: x-goog-api-key header (key from Google AI Studio).
"""
import os
import json
import requests

# gemini-flash-latest tracks the newest stable Flash model so this keeps
# working as Google ships new versions. Override with GEMINI_MODEL if you
# want to pin a specific one (e.g. gemini-2.5-flash).
MODEL = os.environ.get("GEMINI_MODEL", "gemini-flash-latest")
BASE = "https://generativelanguage.googleapis.com/v1beta/models"


def translate(word, definition):
    api_key = os.environ["GEMINI_API_KEY"]

    prompt = f"""Translate this English dictionary word into Tamil.

Word: {word}
Definition (use this to pick the correct sense): {definition}

Return:
- "word": the Tamil translation of the word
- "gloss": a short (max 8 word) definition in Tamil

Respond with ONLY valid JSON, no markdown, in this exact shape:
{{"word": "...", "gloss": "..."}}"""

    resp = requests.post(
        f"{BASE}/{MODEL}:generateContent",
        headers={
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        },
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
            },
        },
        timeout=60,
    )
    resp.raise_for_status()
    data = resp.json()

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
