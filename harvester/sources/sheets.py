"""Sheets source: re-ingests the 21 Google Sheets lists (already saved locally,
also live on Google). Checkpointed per sheet so it only re-fetches on restart.
"""
import csv, io, requests
from .. import db

SOURCE = "sheets"
SHEETS = {
 "100_funded_indian": "1_I4m1loQ-obz3qoSu5uebEC552g2utGofD0K6YQv9oU",
 "sde_interns": "1LzQdOo3FI7tSlxyJxD5LJvdVme2Ci_tXoCMaylx495Y",
 "freshers_10lpa": "1tu-d8N5YeMDPeh9vXpzZr2y1aL8aj606m8y-S3BW4II",
 "150_remote": "18bljq3y5YTxPLmA4xj10EaKxs1KWhIdLTr8bF1K5XKI",
 "100_remote": "1CLTL5PoQ99tbxQ5qbj2ScxqbzS0ASr0Qm0b1wjOot9I",
 "india_remote": "1MEyLhVPCGrT0dIZ4MVyaWQIYjBjoN0NP",
 "900_remote": "1TLJSlNxCbwRNxy14Toe1PYwbCTY7h0CNHeer9J0VRzE",
 "sf_bay_visa": "1rZ5P0FNKGyysfbXuWksN1jLM2aCAPsQa7TCAsXkNlmA",
 "eu_visa": "13Q8-g51jan_e2ISx-yAFkXU2uW0SNR7G-TeoNYxPIBs",
 "us_h1b": "1XIQlzncaI9QdOIhjJ6BQOzqHLbRWzdll",
 "japan_visa": "1LGlwuZKe0-6UnHpX2ATUFmUZNKflLJEj",
 "agentic_ai": "1WgpCK_uuGDevBG2GcEwA9GlQPI_C13VnER9871DVmO0",
 "1500_funded": "1w11kuIGWOVATOad5acQqVWSzELF25xCyP6j3yoBiEUc",
 "hidden_hiring": "1_71AwBP4lv3yCBHjfbYbZ1gqNWMQht0JRPB6H7y9_Mg",
 "top_mncs_india": "1ajaNmxk9bKHgkV4v25uayDXUoCsGVlONCY4AQun1sy4",
 "top_product_india": "1Q6JA_1Vi_8efZPn55ZbrceRcPHmQXGzq",
 "top_ai_agent": "16oss8Oc0rX662zEGELKnhmIVY2zsOJ9dUI6emviWbGs",
 "ds_ml_hiring": "1XIbZFfVN8pPJjx0x4FhUijItsjQlIOLggS53u34Mj-E",
 "yc_5000": "181GQmXflgMCCI9awLbzK4Zf0uneQBKoh51wBjNTc8Us",
 "genai_100": "1TdyDKZkoHEmtxlN5xGAEeTesPRbdfGgpe1H8_Wyb7C0",
 "saas_200": "1nW4xNDGIJQSEYNwQN4k4scGZYDz8GDkhtoMBbKgfhlc",
}

def harvest():
    done = db.get_progress(SOURCE, "done", "")
    total_ins = total_dup = 0
    for name, sid in SHEETS.items():
        if name in done:
            continue
        url = f"https://docs.google.com/spreadsheets/d/{sid}/gviz/tq?tqx=out:csv"
        try:
            r = requests.get(url, timeout=30)
            r.raise_for_status()
            text = r.text
        except Exception as e:
            db.log(SOURCE, "WARN", f"{name}: {e}")
            continue
        lines = text.splitlines()
        hi = None
        for i, line in enumerate(lines[:8]):
            if "compan" in line.lower() or "startup" in line.lower():
                hi = i; break
        if hi is None:
            continue
        reader = csv.DictReader(io.StringIO("\n".join(lines[hi:])))
        if not reader.fieldnames:
            continue
        def find_col(*keys):
            for k in keys:
                for f in reader.fieldnames:
                    if k in f.lower():
                        return f
            return None
        name_col = find_col("company","startup","organization","employer") or reader.fieldnames[0]
        web_col = find_col("website","site","url")
        li_col = find_col("linkedin")
        career_col = find_col("career","hiring","position")
        ind_col = find_col("industry","sector","category")
        loc_col = find_col("location","hq","headquarter","country","city","base")
        rows = []
        for row in reader:
            cname = (row.get(name_col) or "").strip().strip('"')
            if not cname or len(cname)<2 or cname.lower() in ("company name","company","name"):
                continue
            if cname.lower().startswith(("from ","all ","this ")) and len(cname)>30:
                continue
            rows.append({
                "name": cname,
                "website": (row.get(web_col) or "").strip() if web_col else "",
                "profile_url": (row.get(li_col) or "").strip() if li_col else "",
                "industry": (row.get(ind_col) or "").strip() if ind_col else "",
                "city": (row.get(loc_col) or "").strip() if loc_col else "",
                "careers_url": (row.get(career_col) or "").strip() if career_col else "",
                "dpiit": False,
            })
        ins, dup = db.upsert_companies(rows, f"sheets:{name}")
        for rr in rows:
            if rr["profile_url"] and "linkedin.com" in rr["profile_url"]:
                try: db.get_conn().execute("UPDATE companies SET socials=CASE WHEN socials='' THEN ? ELSE socials END WHERE name_norm=?", (f"li:{rr['profile_url']}", db.normalize_name(rr["name"])))
                except: pass
            if rr["careers_url"] and rr["careers_url"].startswith("http"):
                try: db.get_conn().execute("UPDATE companies SET careers_url=CASE WHEN careers_url='' THEN ? ELSE careers_url END WHERE name_norm=?", (rr["careers_url"], db.normalize_name(rr["name"])))
                except: pass
        db.get_conn().commit()
        total_ins += ins; total_dup += dup
        db.set_progress(SOURCE, "done", f"{done},{name}".lstrip(","))
        done = db.get_progress(SOURCE, "done", "")
        db.log(SOURCE, "INFO", f"{name}: {len(rows)} -> +{ins} ({dup} dup)")
    return {"source": SOURCE, "inserted": total_ins, "duplicates": total_dup}
