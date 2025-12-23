from __future__ import annotations

from datetime import datetime
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright


class BlockedByCloudflareError(RuntimeError):
    pass


def fetch_html(url: str) -> str:
    user_agent = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )

    raw_dir = Path("raw_pages")
    raw_dir.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(user_agent=user_agent)
        page = context.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            try:
                page.wait_for_function(
                    "Boolean(document.querySelector('[data-test=\"Description\"]') || "
                    "document.querySelector('script[type=\"application/ld+json\"]'))",
                    timeout=60_000,
                )
            except PlaywrightTimeoutError:
                pass

            html = page.content()
            title = page.title()
            current_url = page.url

            low = (html or "").lower()
            low_title = (title or "").lower()
            blocked = (
                ("cdn-cgi/challenge" in low)
                or ("cf-turnstile" in low)
                or ("just a moment" in low_title)
                or ("verify you are human" in low)
                or ("checking your browser" in low)
            )

            if blocked:
                ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
                blocked_path = raw_dir / f"blocked_{ts}.html"
                blocked_path.write_text(html or "", encoding="utf-8")
                print("url:", current_url)
                print("title:", title)
                raise BlockedByCloudflareError("Cloudflare challenge page detected")

            return html
        finally:
            context.close()
            browser.close()


