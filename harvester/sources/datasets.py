"""Ingests existing open datasets (GitHub CSVs of Indian startup funding etc.)
so companies others already catalogued land in our DB automatically.
Generic: auto-detects name/city/industry columns. Checkpointed per dataset.
"""
import csv
import io

import requests

from .. import db

SOURCE = "open_datasets"
UA = {"User-Agent": "Mozilla/5.0"}

# raw CSV URLs -> column hints
DATASETS = {
    "startup_funding_2015_2017": {
        "url": "https://raw.githubusercontent.com/Aman3073/Case-Study-on-Indian-Startups/main/startup_funding.csv",
        "name": "StartupName", "city": "CityLocation",
        "industry": "IndustryVertical", "notes": "InvestorsName",
    },
}


def _ingest(key, meta):
    try:
        r = requests.get(meta["url"], headers=UA, timeout=60)
        r.raise_for_status()
    except requests.RequestException as e:
        db.log(SOURCE, "WARN", f"{key}: {e}")
        return 0, 0
    reader = csv.DictReader(io.StringIO(r.text))
    rows, seen = [], set()
    for row in reader:
        name = (row.get(meta["name"]) or "").strip()
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        rows.append({
            "name": name,
            "city": (row.get(meta.get("city", "")) or "").strip(),
            "industry": (row.get(meta.get("industry", "")) or "").strip(),
            "notes": (row.get(meta.get("notes", "")) or "").strip(),
            "dpiit": False,
        })
    ins, dup = db.upsert_companies(rows, SOURCE)
    db.log(SOURCE, "INFO", f"{key}: {len(rows)} unique names -> +{ins} ({dup} dup)")
    return ins, dup


def harvest():
    done = db.get_progress(SOURCE, "done", "")
    total_ins = total_dup = 0
    for key, meta in DATASETS.items():
        if key in done:
            continue
        ins, dup = _ingest(key, meta)
        total_ins += ins
        total_dup += dup
        db.set_progress(SOURCE, "done", f"{done},{key}".lstrip(","))
        done = db.get_progress(SOURCE, "done", "")
    return {"source": SOURCE, "inserted": total_ins, "duplicates": total_dup}
