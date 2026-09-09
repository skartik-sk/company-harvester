"""Generic listicle/directory-page scraper with a large curated aggregator bank.
Extra URLs can be dropped in data/list_pages.txt (one per line) — both by you
and automatically by the DDG self-discovery loop. Cycles through all pages
forever, extracting outbound company links.
"""
import re
import time
from urllib.parse import urlparse

import requests

from .. import db
from .ddg_search import BLOCKLIST

SOURCE = "list_pages"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"}

_GROWTHLIST_CITIES = [
    "bangalore", "mumbai", "delhi", "gurgaon", "noida", "pune", "hyderabad",
    "chennai", "kolkata", "ahmedabad", "jaipur", "indore", "kochi", "goa",
    "chandigarh", "lucknow", "bhopal", "nagpur", "surat", "coimbatore",
]
_SECTOR_PAGES = [
    "indian-ai-startups", "fintech-startups-india", "saas-startups-india",
    "healthtech-startups-india", "edtech-startups-india", "d2c-brands-india",
    "deeptech-startups-india", "web3-startups-india", "cybersecurity-startups-india",
    "agritech-startups-india", "logistics-startups-india", "gaming-startups-india",
    "spacetech-startups-india", "ev-startups-india", "biotech-startups-india",
    "legaltech-startups-india", "hrtech-startups-india", "proptech-startups-india",
    "climate-tech-startups-india", "consumer-startups-india",
]

DEFAULT_PAGES = (
    [f"https://growthlist.co/{c}-startups/" for c in _GROWTHLIST_CITIES]
    + [f"https://growthlist.co/{s}/" for s in _SECTOR_PAGES]
    + [
        # curated aggregators / directories / funded-lists
        "https://seedtable.com/best-ai-startups-in-bangalore",
        "https://seedtable.com/companies/city/india/bangalore",
        "https://seedtable.com/best-ai-startups-in-san-francisco",
        "https://seedtable.com/best-ai-startups-in-london",
        "https://seedtable.com/best-ai-startups-in-berlin",
        "https://seedtable.com/best-ai-startups-in-tokyo",
        "https://seedtable.com/best-ai-startups-in-singapore",
        "https://seedtable.com/best-ai-startups-in-dubai",
        "https://seedtable.com/best-fintech-startups-tokyo",
        "https://seedtable.com/best-fintech-startups-singapore",
        "https://leadmagic.io/funded-startups/bangalore",
        "https://leadmagic.io/funded-startups/india",
        "https://inc42.com/buzz/category/starting-up/",
        "https://inc42.com/lists/",
        "https://yourstory.com/startups",
        "https://startuptalky.com/startups/",
        "https://startuptalky.com/categories/",
        "https://www.startuptalky.com/funded-startups-this-week/",
        "https://thetechpanda.com/startup-listings/",
        "https://www.techpluto.com/category/startups/",
        "https://www.indianweb2.com/",
        "https://www.nextbigwhat.com/",
        "https://entrackr.com/category/funding/",
        "https://www.entrackr.com/tag/funded-startups/",
        "https://timesofindia.indiatimes.com/topic/indian-startups",
        "https://www.vccircle.com/dealtracker",
        "https://www.techinasia.com/startups",
        "https://failory.com/podcast/india",
        "https://www.ycombinator.com/companies",
        "https://founders-directory.vercel.app",
        "https://www.fundedhere.in/",
        "https://kredible.ai/startups",
        "https://thestartuplab.in/startups/",
        "https://www.siliconindia.com/startups/",
        "https://startups.startupinsider.in/",
        "https://www.startup-baz.com/startup-companies",
        "https://www.godatabase.com/",
        "https://www.thefundedstartup.com/",
        "https://500startups.com/portfolio",
        "https://www.blume.vc/portfolio",
        "https://www.sequoia.com/in/portfolio/",
        "https://www.peakxv.com/surge",
        "https://www.accel.com/companies",
        "https://www.elevationcap.com/portfolio",
        "https://matrixinIndia.com/portfolio",
        "https://www.kalaari.com/portfolio/",
        "https://www.lightspeedvp.com/portfolio/",
        "https://www.100x.vc/portfolio",
        "https://antler.co/portfolio",
        "https://www.t-hub.co/startups/",
        "https://nsrcel.org/startups/",
        "https://www.techstars.com/portfolio",
        "https://www.nasscom.in/knowledge-center/publications",
        "https://zoho.com/en-in/customer-stories.html",
        "https://www.producthunt.com/topics/artificial-intelligence",
        "https://www.crunchbase.com/discover/principal.investors/india",
    ]
)

LINK_RE = re.compile(r'<a[^>]+href="(https?://[^"]+)"[^>]*>([^<]{2,60})</a>')


def queue_page(url: str) -> bool:
    """Add a page URL to the rotating queue (used by DDG auto-discovery too)."""
    f = db.DB_PATH.parent / "list_pages.txt"
    existing = f.read_text().splitlines() if f.exists() else []
    if url not in existing and url not in DEFAULT_PAGES:
        with open(f, "a") as fh:
            fh.write(url + "\n")
        return True
    return False


def _load_pages() -> list[str]:
    pages = list(DEFAULT_PAGES)
    f = db.DB_PATH.parent / "list_pages.txt"
    if f.exists():
        for line in f.read_text().splitlines():
            line = line.strip()
            if line.startswith("http"):
                pages.append(line)
    return pages


def harvest(max_pages: int = 12):
    s = requests.Session()
    s.headers.update(UA)
    all_pages = _load_pages()
    idx = int(db.get_progress(SOURCE, "page_idx", -1)) + 1
    batch = [all_pages[(idx + k) % len(all_pages)] for k in range(max_pages)]
    db.set_progress(SOURCE, "page_idx", (idx + max_pages - 1) % len(all_pages))

    inserted = dupes = 0
    for page_url in batch:
        try:
            r = s.get(page_url, timeout=25)
            if r.status_code != 200:
                db.log(SOURCE, "WARN", f"{page_url} -> {r.status_code}")
                continue
        except requests.RequestException as e:
            db.log(SOURCE, "WARN", f"{page_url}: {e}")
            continue
        page_dom = urlparse(page_url).netloc.replace("www.", "")
        rows = []
        for href, text in LINK_RE.findall(r.text):
            dom = urlparse(href).netloc.replace("www.", "")
            if not dom or dom == page_dom or dom in BLOCKLIST:
                continue
            if any(dom.endswith("." + b) or dom == b for b in BLOCKLIST):
                continue
            name = text.strip()
            if not name or len(name) < 2 or name.lower().startswith(("http", "click", "read")):
                continue
            rows.append({"name": name, "website": href.split("?")[0], "dpiit": False})
        i, d = db.upsert_companies(rows, SOURCE)
        inserted += i
        dupes += d
        db.log(SOURCE, "INFO", f"{page_url}: {len(rows)} links -> +{i} ({d} dup)")
        time.sleep(1.5)
    return {"source": SOURCE, "pages": len(batch), "inserted": inserted,
            "duplicates": dupes}
