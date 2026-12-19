"""Daily Tamil Word-of-the-Day: scrape -> translate -> render -> post to
Instagram + Facebook Page."""
import os
import sys
import traceback

from scraper import scrape_word
from translator import translate
from renderer import render_post
from publisher import publish_all, build_caption


def main():
    print("1/4 Scraping word of the day...")
    word_data = scrape_word()
    print(f"    -> {word_data['word']}")

    print("2/4 Translating to Tamil...")
    translation = translate(word_data["word"], word_data.get("definition", ""))
    print(f"    -> {translation['word']}")
    if not word_data.get("definition") and translation.get("en"):
        # Scraper found no clean definition: use Gemini's English one.
        word_data["definition"] = translation["en"]
        print("    (definition from Gemini)")

    print("3/4 Rendering post image...")
    image = render_post(word_data, translation)

    print("4/4 Publishing (Instagram, Facebook, Threads, YouTube Shorts)...")
    caption = build_caption(word_data, translation)
    # Optional second slide (follow card). Delete the file to go back to
    # single-image posts.
    follow_card = os.path.join(os.path.dirname(__file__), "assets", "follow_card.jpg")
    extra = [follow_card] if os.path.exists(follow_card) else []
    from youtube import build_title
    publish_all(image, caption, extra_images=extra,
                youtube_title=build_title(word_data, translation))

    # Keep the token alive: refresh and store the new 60-day token.
    print("Refreshing access token...")
    from token_store import refresh_and_store
    refresh_and_store()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
