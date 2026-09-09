"""Scrapes founders-directory.vercel.app (YC startup mirror, ~1k companies).
Homepage server-renders all /company/<slug> links; each profile page exposes
name + description via title/meta tags. Simple requests, no browser needed.
"""
import re
import time

import requests

from .. import db

SOURCE = "founders_directory"
BASE = "https://founders-directory.vercel.app"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"}

LINK_RE = re.compile(r'href="/company/([^"]+)"')


def harvest(limit: int | None = None):
    s = requests.Session()
    s.headers.update(UA)

    r = s.get(BASE, timeout=30)
    r.raise_for_status()
    slugs = list(dict.fromkeys(LINK_RE.findall(r.text)))
    db.log(SOURCE, "INFO", f"discovered {len(slugs)} company pages")
    if limit:
        slugs = slugs[:limit]

    inserted = dupes = 0
    done = int(db.get_progress(SOURCE, "done_count", 0))
    for i, slug in enumerate(slugs):
        if i < done:
            continue
        url = f"{BASE}/company/{slug}".replace(" ", "%20")
        try:
            pr = s.get(url, timeout=20)
            if pr.status_code != 200:
                continue
            t = re.search(r"<title[^>]*>(.*?)\s*\|\s*Founders Directory", pr.text)
            d = re.search(r'name="description" content="([^"]*)"', pr.text)
            if not t:
                continue
            ins, dup = db.upsert_companies([{
                "name": t.group(1).strip(),
                "industry": "",
                "stage": "YC-backed",
                "profile_url": f"https://foundersdirectory.com/company/{slug}",
                "dpiit": False,
            }], SOURCE)
            inserted += ins
            dupes += dup
            if d and ins:
                conn = db.get_conn()
                cur = conn.execute(
                    "UPDATE companies SET notes=? WHERE id=last_insert_rowid() AND notes=''",
                    ("desc: " + d.group(1)[:200],),
                )
                conn.commit()
        except requests.RequestException as e:
            db.log(SOURCE, "WARN", f"{slug}: {e}")
        db.set_progress(SOURCE, "done_count", i + 1)
        time.sleep(0.4)

    return {"source": SOURCE, "pages_found": len(slugs), "inserted": inserted,
            "duplicates": dupes}
