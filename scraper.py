"""Scrape the Merriam-Webster Word of the Day.

Prefers Open Graph meta tags (stable) and falls back to content blocks.
"""
import re
import requests
from bs4 import BeautifulSoup

URL = "https://www.merriam-webster.com/word-of-the-day"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; WOTD-bot/1.0)"}


def scrape_word():
    resp = requests.get(URL, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    def meta(prop):
        tag = soup.find("meta", property=prop) or soup.find("meta", attrs={"name": prop})
        return tag["content"].strip() if tag and tag.get("content") else None

    # Word: from og:title "Word of the Day: Comely"
    og_title = meta("og:title") or ""
    word = og_title.split(":", 1)[-1].strip() if ":" in og_title else None

    # Part of speech + pronunciation, e.g. "adjective KUM-lee"
    pos_pron = None
    pos_tag = soup.select_one(".word-attributes, .main-attr, .word-syllables")
    if pos_tag:
        pos_pron = " ".join(pos_tag.get_text(" ", strip=True).split())

    # Definition: "What It Means" paragraph
    definition = None
    wim = soup.find(string=re.compile(r"What It Means", re.I))
    if wim:
        # find the next paragraph after the heading
        heading = wim.find_parent()
        p = heading.find_next("p") if heading else None
        if p:
            definition = " ".join(p.get_text(" ", strip=True).split())
    if not definition:
        # fallback to meta description
        definition = meta("og:description")

    # Example sentence (line starting with //)
    example = None
    for p in soup.find_all("p"):
        txt = p.get_text(" ", strip=True)
        if txt.startswith("//"):
            example = txt.lstrip("/ ").strip()
            break

    # Slug/date from og:url -> comely-2026-07-31
    og_url = meta("og:url") or ""
    slug = og_url.rstrip("/").split("/")[-1] if og_url else None

    if not word:
        raise RuntimeError("Could not parse word — page structure may have changed.")

    return {
        "word": word,
        "pos_pron": pos_pron,
        "definition": definition,
        "example": example,
        "slug": slug,
        "source_url": og_url or URL,
    }


if __name__ == "__main__":
    import json
    print(json.dumps(scrape_word(), indent=2, ensure_ascii=False))
