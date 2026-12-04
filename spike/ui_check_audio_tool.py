"""Browser check for the demo's Audio tool tab (Playwright, headless Chromium).

Needs the API and the demo running:
  uv run uvicorn app.main:app --port 8000
  uv run python demo/app.py

Usage:
  uv run python spike/ui_check_audio_tool.py --audio "spike/clips/Face2Face_Upper-Intermediate_CD1.mp3"
"""

from __future__ import annotations

import argparse
import glob
import os

from playwright.sync_api import sync_playwright

DEMO_URL = os.getenv("DEMO_URL", "http://127.0.0.1:7860")


def headless_shell() -> str | None:
    """Use a Chromium build already in the Playwright cache, so no download is needed."""
    hits = sorted(glob.glob(os.path.expanduser(
        "~/Library/Caches/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-mac-arm64/chrome-headless-shell")))
    return hits[-1] if hits else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", required=True)
    ap.add_argument("--position", type=float, default=67.7)
    args = ap.parse_args()

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=headless_shell())
        page = browser.new_page()
        page.goto(DEMO_URL)
        page.get_by_role("tab", name="Audio tool").click()

        page.locator("#src_file input[type=file]").set_input_files(os.path.abspath(args.audio))
        page.get_by_text("Length:").wait_for(timeout=60000)
        print("info:", page.get_by_text("Length:").inner_text()[:60])

        # Wait for the player to load, then move it to the test position (what a listener would do).
        page.wait_for_function("() => { const a = document.getElementById('src_player');"
                               " return a && a.readyState >= 1; }", timeout=60000)
        player_time = lambda: page.evaluate("() => document.getElementById('src_player').currentTime")
        page.evaluate(f"() => {{ document.getElementById('src_player').currentTime = {args.position}; }}")
        page.wait_for_timeout(300)
        print(f"player at {player_time():.2f}s")

        page.get_by_role("button", name="Mark start (player time)").click()
        page.wait_for_timeout(800)
        start_val = page.get_by_label("Start (s)").input_value()
        print(f"Mark start -> Start field={start_val!r}")

        page.get_by_role("button", name="Forward ▶").click()
        page.wait_for_timeout(800)
        print(f"Forward (step 5) -> player={player_time():.2f}s  Position field={page.get_by_label('Position (s)').input_value()!r}")

        page.get_by_role("button", name="◀ Back").click()
        page.wait_for_timeout(800)
        print(f"Back (step 5) -> player={player_time():.2f}s  Position field={page.get_by_label('Position (s)').input_value()!r}")

        page.get_by_role("button", name="Mark end (player time)").click()
        page.wait_for_timeout(800)
        print(f"Mark end -> End field={page.get_by_label('End (s)').input_value()!r}")

        page.screenshot(path="spike/out/ui_audio_tool.png", full_page=True)
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
