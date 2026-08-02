"""Daily Tamil Word-of-the-Day pipeline: scrape -> translate -> render -> post."""
import sys
import traceback

from scraper import scrape_word
from translator import translate
from renderer import render_post
from publisher import publish_post, build_caption


def main():
    print("1/4 Scraping word of the day...")
    word_data = scrape_word()
    print(f"    -> {word_data['word']}")

    print("2/4 Translating to Tamil...")
    translation = translate(word_data["word"], word_data.get("definition", ""))
    print(f"    -> {translation['word']}")

    print("3/4 Rendering post image...")
    image = render_post(word_data, translation)

    print("4/4 Publishing to Instagram...")
    post_id = publish_post(image, build_caption(word_data, translation))
    print(f"    -> published, post id {post_id}")

    # Keep the token alive: refresh and store the new 60-day token.
    print("Refreshing access token...")
    from token_store import refresh_and_store
    refresh_and_store()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)   # non-zero exit makes the GitHub Action show as failed
