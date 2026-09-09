"""GitHub-powered discovery: finds awesome-lists / startup directories hosted
on GitHub and mines every external link in their READMEs for companies.
Uses the public GitHub API (no auth needed, rate-limited politely).
"""
import base64
import re
import time
from urllib.parse import urlparse

import requests

from .. import db
from .ddg_search import BLOCKLIST

SOURCE = "github_lists"
UA = {"User-Agent": "harvester", "Accept": "application/vnd.github+json"}
API = "https://api.github.com"

SEARCHES = [
    "awesome indian startups",
    "indian startups list",
    "startup directory india",
    "saas indian companies list",
    "product companies india list",
    "awesome bangalore startups",
]

LINK_RE = re.compile(r'\[([^\]]{2,60})\]\((https?://[^)\s]+)\)')
RAW_RE = re.compile(r'<(https?://[^>\s]+)>')


def _gh(path, params=None):
    r = requests.get(f"{API}{path}", headers=UA, params=params or {}, timeout=25)
    if r.status_code == 403:  # rate limited
        time.sleep(120)
        return None
    return r.json() if r.ok else None


def harvest():
    inserted = dupes = 0
    readme_count = int(db.get_progress(SOURCE, "readme_idx", 0))

    repos = []
    for q in SEARCHES:
        data = _gh("/search/repositories", {"q": q, "per_page": 10})
        if data:
            repos += [r_["full_name"] for r_ in data.get("items", [])]
        time.sleep(2)

    repos = list(dict.fromkeys(repos))
    db.log(SOURCE, "INFO", f"{len(repos)} candidate list repos found")
    for full_name in repos:
        try:
            data = _gh(f"/repos/{full_name}/readme")
            if not data or "content" not in data:
                continue
            text = base64.b64decode(data["content"]).decode("utf-8", "ignore")
        except Exception:
            continue
        rows = []
        for title, href in LINK_RE.findall(text) + [(t, u) for t, u in
                [(m.group(1)[:60], m.group(1)) for m in RAW_RE.finditer(text)]]:
            dom = urlparse(href).netloc.replace("www.", "")
            if not dom or dom in ("github.com", "gist.github.com", "raw.githubusercontent.com"):
                continue
            if any(dom == b or dom.endswith("." + b) for b in BLOCKLIST):
                continue
            name = re.sub(r"\s+", " ", title.replace("*", "")).strip()
            if len(name) < 2 or name.lower().startswith(("http", "click")):
                name = dom.split(".")[0].replace("-", " ").title()
            rows.append({"name": name, "website": href.split("?")[0], "dpiit": False})
        i, d = db.upsert_companies(rows, SOURCE)
        inserted += i
        dupes += d
        readme_count += 1
        db.set_progress(SOURCE, "readme_idx", readme_count)
        db.log(SOURCE, "INFO", f"{full_name}: {len(rows)} links -> +{i} ({d} dup)")
        time.sleep(1.5)
    return {"source": SOURCE, "repos": len(repos), "inserted": inserted,
            "duplicates": dupes}
