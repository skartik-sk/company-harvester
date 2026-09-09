"""Scraper for the DPIIT / Startup India public startup directory (~1.5L+ startups).

Pages through https://www.startupindia.gov.in/content/sih/en/search.html?roles=Startup&page=N
with a headless Chromium (the directory is JS-rendered). Resumable: checkpoint
stores the last completed page in SQLite.
"""
import json
import random
import time

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

from .. import db

BASE = "https://www.startupindia.gov.in/content/sih/en/search.html?roles=Startup&page={}"
SOURCE = "startup_india_dpiit"
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)

CARD = "a.img-wrap"


def _clean(field: str) -> str:
    return field.strip().strip(",").strip(" .;-") if field else ""


def _parse_card(card, page_url):
    data = {
        "name": None,
        "stage": "",
        "city": "",
        "state": "",
        "industry": "",
        "profile_url": "",
        "dpiit": True,
    }
    try:
        data["name"] = _clean(card.locator("h3").inner_text(timeout=2000) or "")
    except Exception:
        pass
    try:
        data["stage"] = _clean(card.locator("ul li:nth-child(1) span").inner_text(timeout=1000))
    except Exception:
        pass
    try:
        data["city"] = _clean(card.locator("ul li:nth-child(2) span:nth-child(1)").inner_text(timeout=1000))
    except Exception:
        pass
    try:
        data["state"] = _clean(card.locator("ul li:nth-child(2) span:nth-child(2)").inner_text(timeout=1000))
    except Exception:
        pass
    try:
        data["industry"] = card.locator("div:last-child span").first.inner_text(timeout=1000).strip()
    except Exception:
        pass
    try:
        href = card.get_attribute("href", timeout=1000)
        if href:
            data["profile_url"] = (
                href if href.startswith("http") else f"https://www.startupindia.gov.in{href}"
            )
    except Exception:
        pass
    return data if data["name"] else None


def harvest(pages: int = 50, start_page: int | None = None, max_empty: int = 8):
    """Harvest `pages` pages starting after the stored checkpoint."""
    done_pages = 0
    inserted_total = dupes_total = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(user_agent=UA)
        page = ctx.new_page()
        cur = start_page or int(db.get_progress(SOURCE, "last_page", 0)) + 1
        empty_streak = 0

        for n in range(cur, cur + pages):
            url = BASE.format(n)
            rows = []
            ok = False
            for attempt in range(3):
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=30000)
                    page.wait_for_selector(CARD, timeout=10000)
                    cards = page.locator(CARD).all()
                    rows = [r for c in cards if (r := _parse_card(c, url))]
                    ok = True
                    break
                except PWTimeout:
                    time.sleep(2 ** attempt * 2)
                except Exception as e:
                    db.log(SOURCE, "WARN", f"page {n} attempt {attempt+1}: {e}")
                    time.sleep(2 ** attempt * 2)

            if not ok:
                db.log(SOURCE, "ERROR", f"page {n} failed after retries, skipping")
                empty_streak += 1
                if empty_streak >= max_empty:
                    db.log(SOURCE, "INFO", "too many consecutive failures, pausing source")
                    break
                continue

            ins, dup = db.upsert_companies(rows, SOURCE)
            inserted_total += ins
            dupes_total += dup
            done_pages += 1
            db.set_progress(SOURCE, "last_page", n)
            db.log(
                SOURCE,
                "INFO",
                f"page {n}: {len(rows)} cards, +{ins} new ({dup} dup)",
            )
            if not rows:
                empty_streak += 1
                if empty_streak >= max_empty:
                    db.log(SOURCE, "INFO", "reached end of directory")
                    break
            else:
                empty_streak = 0

            time.sleep(random.uniform(0.35, 0.9))

        browser.close()
    return {"source": SOURCE, "pages": done_pages, "inserted": inserted_total, "duplicates": dupes_total}
