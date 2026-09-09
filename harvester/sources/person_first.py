"""Person-first discovery: finds founders/CEOs via public search results
(linkedin.com/in profiles indexed by DuckDuckGo) and extracts BOTH the person
(name, role) and their company from the public title/snippet. No login, no
scraping of LinkedIn itself -- only what search engines already index.
"""
import random
import re
import time

from .. import db
from .ddg_search import CITIES, INTL_CITIES, SECTORS, STAGES

SOURCE = "person_first"

ROLES = ["founder", "co-founder", "CEO", "CTO", "founder CEO"]

NAME_COMPANY_RE = re.compile(
    r"^(?P<person>[A-Z][\w.'\- ]{2,40}?)(?:\s*[-–—|]\s*)(?P<role>Founder|Co-?[Ff]ounder|CEO|CTO|COO)"
    r"(?:\s*(?:at|@|&|\||-|–|—)\s*)?\s*(?P<company>[^|–\-]{2,50}?)"
    r"(?:\s*[-–—|]|\s*$)",
)


def _queries(n: int) -> list[str]:
    qs = []
    all_cities = CITIES + INTL_CITIES
    for _ in range(n):
        city = random.choice(all_cities)
        sector = random.choice(SECTORS)
        role = random.choice(ROLES)
        if random.random() < 0.6:
            qs.append(f"{role} {sector} startup {city} site:linkedin.com/in")
        else:
            stage = random.choice(STAGES)
            qs.append(f'"{role}" "{sector}" {stage} {city} linkedin')
    return qs


def _parse_result(title: str, snippet: str) -> dict | None:
    text = f"{title} | {snippet}".replace("...", " ")
    m = NAME_COMPANY_RE.search(text)
    if not m:
        return None
    company = m.group("company").strip(" .,-–—|")
    person = m.group("person").strip()
    if not company or len(company) < 2:
        return None
    low_words = ("linkedin", "india's", "the best", "top 10", "hiring", "jobs",
                 "stealth", "web3 startup", "ai startup")
    if any(w in company.lower() for w in low_words):
        return None
    if company.lower().startswith(("of ", "at ", "the ", "in ", "& ")) or "@" in company:
        return None
    # company field must not itself contain a role word
    if re.search(r"\b(ceo|cto|coo|founder)\b", company, re.I):
        return None
    # person must look like a real name (>= 2 tokens of letters)
    if not re.match(r"^[A-Z][a-zA-Z.'\-]+(\s+[A-Z][a-zA-Z.'\-]+)+$", person):
        return None
    company = company.title() if company.isupper() or company.islower() else company
    return {"person": person, "role": m.group("role").title(), "company": company}


def harvest(n_queries: int = 10):
    from ddgs import DDGS

    inserted = dupes = people = 0
    ddgs = DDGS()
    for q in _queries(n_queries):
        try:
            results = list(ddgs.text(q, max_results=10))
        except Exception as e:
            db.log(SOURCE, "WARN", f"{q!r}: {e}")
            time.sleep(random.uniform(4, 8))
            continue
        batch = []
        for r in results:
            parsed = _parse_result(r.get("title", ""), r.get("body", ""))
            if not parsed:
                continue
            people += 1
            note = f"person: {parsed['person']} ({parsed['role']})"
            existing = db.get_conn().execute(
                "SELECT id FROM companies WHERE name_norm=? LIMIT 1",
                (db.normalize_name(parsed["company"]),),
            ).fetchone()
            if existing:
                conn = db.get_conn()
                conn.execute(
                    "UPDATE companies SET notes=CASE WHEN notes LIKE ? THEN notes ELSE notes || ' | ' || ? END WHERE id=?",
                    (f"%{note}%", note, existing[0]),
                )
                conn.commit()
            else:
                batch.append({
                    "name": parsed["company"],
                    "notes": note,
                    "profile_url": r.get("href", ""),
                    "dpiit": False,
                })
        i, d = db.upsert_companies(batch, SOURCE)
        inserted += i
        dupes += d
        db.set_progress(SOURCE, "last_query", q)
        db.log(SOURCE, "INFO", f"{q!r}: {len(results)} res -> +{i} ({d} dup)")
        time.sleep(random.uniform(2.5, 5.0))
    return {"source": SOURCE, "people_found": people, "inserted": inserted,
            "duplicates": dupes}
