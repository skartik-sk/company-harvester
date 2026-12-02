"""Export the harvested database to CSV + per-city markdown summaries."""
import csv
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from harvester.db import DB_PATH

OUT = Path(__file__).parent / "exports"
OUT.mkdir(exist_ok=True)


def main():
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        """SELECT name, city, state, industry, stage, website, profile_url,
                  founders, careers_url, source, socials, notes
           FROM companies ORDER BY city, name"""
    ).fetchall()
    headers = ["name", "city", "state", "industry", "stage", "website",
               "profile_url", "founders", "careers_url", "source", "socials", "contacts"]

    with open(OUT / "all_companies.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(headers)
        w.writerows(rows)

    cities = {}
    for r in rows:
        key = (r[1] or "Unknown").strip() or "Unknown"
        cities.setdefault(key, []).append(r)

    for city, comps in sorted(cities.items()):
        safe = "".join(c if c.isalnum() else "_" for c in city)[:80]
        with open(OUT / f"city_{safe}.md", "w", encoding="utf-8") as f:
            f.write(f"# Companies — {city} ({len(comps)})\n\n")
            f.write("| Name | Industry | Stage | Website | Profile | Source |\n|---|---|---|---|---|---|\n")
            for r in comps:
                f.write(
                    f"| {r[0]} | {r[3]} | {r[4]} | {r[5]} | {r[6]} | {r[9]} |\n"
                )

    people = conn.execute(
        "SELECT name, notes, city, profile_url, socials FROM companies WHERE notes LIKE '%person:%'"
    ).fetchall()
    with open(OUT / "people.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["company", "person_note", "city", "profile_url", "socials"])
        w.writerows(people)

    print(f"exported {len(rows)} companies across {len(cities)} cities -> {OUT}")
    print(f"exported {len(people)} person-company links -> {OUT / 'people.csv'}")


if __name__ == "__main__":
    main()
