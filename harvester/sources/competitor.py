"""Competitor-discovery engine: samples companies already in the DB and runs
searches for their competitors / similar companies / alternatives, then ingests
whatever it finds. Snowballs discovery into every niche — tech or not.
"""
import random
import re
import time
from urllib.parse import urlparse

import requests

from .. import db
from .ddg_search import BLOCKLIST, _clean_name

SOURCE = "competitor_expansion"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"}

TEMPLATES = [
    '"{name}" competitors',
    'companies like {name}',
    '{name} alternatives similar startups',
    '"{name}" similar company {industry}',
]


def harvest(n_companies: int = 8):
    from ddgs import DDGS

    conn = db.get_conn()
    # sample companies that have an industry or city so queries are sharper
    rows = conn.execute(
        """SELECT name, COALESCE(NULLIF(industry,''),'') FROM companies
           WHERE source != 'competitor_expansion' AND website != ''
           ORDER BY RANDOM() LIMIT ?""",
        (n_companies,),
    ).fetchall()
    if not rows:
        return {"source": SOURCE, "inserted": 0}

    ddgs = DDGS()
    inserted = dupes = skipped = 0
    for name, industry in rows:
        q = TEMPLATES[0].format(name=name)
        if industry:
            q = TEMPLATES[3].format(name=name, industry=industry)
        try:
            results = list(ddgs.text(q, max_results=12))
        except Exception as e:
            db.log(SOURCE, "WARN", f"{q!r}: {e}")
            time.sleep(random.uniform(3, 6))
            continue
        batch = []
        for r in results:
            try:
                dom = urlparse(r["href"]).netloc.replace("www.", "")
            except Exception:
                continue
            if not dom or any(dom == b or dom.endswith("." + b) for b in BLOCKLIST):
                continue
            cname = _clean_name(r.get("title", ""), dom)
            if not cname or cname.lower() == name.lower():
                skipped += 1
                continue
            batch.append({"name": cname, "website": f"https://{dom}",
                          "industry": industry, "dpiit": False})
        i, d = db.upsert_companies(batch, SOURCE)
        inserted += i
        dupes += d
        db.set_progress(SOURCE, "last_seed", name)
        db.log(SOURCE, "INFO", f"seed={name!r} q={q!r}: +{i} ({d} dup)")
        time.sleep(random.uniform(2.0, 4.0))
    return {"source": SOURCE, "seeds": len(rows), "inserted": inserted,
            "duplicates": dupes}
