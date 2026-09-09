"""Discovery source: sweeps DuckDuckGo with a rotating query bank
(city x stage x sector x year) and stores real company websites it finds.
Catches early-stage / unregistered companies that no registry lists.
Resumable + cycles forever via checkpointed query index.
"""
import random
import re
import time
from urllib.parse import urlparse

from .. import db

SOURCE = "ddg_discovery"

CITIES = [
    "Bangalore", "Bengaluru", "Gurgaon", "Gurugram", "Noida", "Delhi NCR",
    "Pune", "Mumbai", "Hyderabad", "Chennai", "Ahmedabad", "Jaipur",
    "Kolkata", "Indore", "Kochi", "Coimbatore", "Chandigarh", "Goa",
]
INTL_CITIES = [
    "San Francisco Bay Area", "New York", "Austin", "Seattle", "Boston",
    "Chicago", "Denver", "Miami", "London", "Berlin", "Munich",
    "Amsterdam", "Paris", "Stockholm", "Zurich", "Dublin", "Barcelona",
    "Warsaw", "Lisbon", "Dubai", "Abu Dhabi", "Riyadh", "Doha", "Singapore",
    "Hong Kong", "Toronto", "Vancouver", "Montreal", "Sydney", "Melbourne",
    "Auckland", "Tel Aviv", "Tokyo", "Osaka", "Seoul", "Jakarta",
    "Bangkok", "Kuala Lumpur", "Manila", "Ho Chi Minh City", "Sao Paulo",
    "Mexico City", "Cape Town", "Nairobi", "Lagos", "Cairo",
]
INTL_COUNTRIES = [
    "Japan", "South Korea", "Singapore", "Germany", "France", "UK",
    "Netherlands", "Sweden", "Switzerland", "Ireland", "Spain", "Poland",
    "UAE", "Saudi Arabia", "Israel", "Australia", "Canada", "USA",
    "Indonesia", "Vietnam", "Thailand", "Malaysia", "Philippines",
    "Brazil", "Mexico", "South Africa", "Kenya", "Nigeria", "Egypt",
]
SECTORS = [
    "AI", "SaaS", "fintech", "deeptech", "healthtech", "edtech", "web3",
    "blockchain", "devtools", "cybersecurity", "D2C", "climate tech",
    "spacetech", "robotics", "gaming", "proptech", "logistics", "agritech",
    "legaltech", "HR tech", "consumer app", "EV", "biotech", "quantum",
]
STAGES = [
    "seed funded", "pre-seed", "bootstrapped", " Series A", "Series B",
    "early stage", "Y Combinator-backed", "accelerator-backed",
]

QUERY_TEMPLATES = [
    "{stage} {sector} startups in {city} 2026",
    "new {sector} startup launched {city}",
    "{sector} startups hiring in {city} 2025 2026",
    "{city} based {sector} startup website",
    "emerging {sector} founders {city} india",
    "indian {sector} startup raised funding this month",
]

BLOCKLIST = {
    "linkedin.com", "facebook.com", "inc42.com", "yourstory.com", "medium.com",
    "github.com", "crimsonbase.com", "crunchbase.com", "tracxn.com",
    "en.wikipedia.org", "seedtable.com", "growthlist.co", "leadmagic.io",
    "glassdoor.com", "indeed.com", "naukri.com", "cutshort.io", "wellfound.com",
    "angel.co", "youtube.com", "twitter.com", "x.com", "reddit.com", "quora.com",
    "forbesindia.com", "economictimes.indiatimes.com", "timesofindia.indiatimes.com",
    "techcrunch.com", "business-standard.com", "livemint.com", "the-ken.com",
    "pib.gov.in", "startupindia.gov.in", "dataful.in", "vikaspedia.in",
    "fintrackr.in", "bizzopp.co", "instahyre.com", "hirist.tech", "shine.com",
    "foundit.in", "apna.co", "iimjobs.com", "google.com", "apple.com",
    "internshala.com", "intch.org", "startupintros.com", "askaiworld.com",
    "businesstimes.com.sg", "grapevine.in", "forgeup.in", "echai.ventures",
    "tdk-ventures.com", "substack.com", "x.com", "bloomberg.com", "reuters.com",
}

_JUNK_WORDS = (
    "top ", "best ", "list of", "jobs", "hiring now", "salary", "review",
    "?", "vs ", "profile", "overview", "meaning", "guide", "how ", "what ",
    "stealth-mode", "stealth mode", "funding news", "news", "blog",
    "why ", "which ", "companies in india:", "market size",
)

_TITLE_JUNK = re.compile(r"\s*[\|\-\u2013\u2014]\s*(home|official|official site|website).*$", re.I)


def _queries():
    qs = []
    for city in CITIES:
        for sector in SECTORS:
            for tpl in QUERY_TEMPLATES:
                stage = random.choice(STAGES)
                qs.append(tpl.format(city=city, sector=sector, stage=stage))
    intl_templates = [
        "{sector} startups hiring remote from india {city}",
        "{city} {sector} startup hiring engineers worldwide",
        "{stage} {sector} startup {city} careers",
        "{city} based {sector} company with engineering office in india",
    ]
    for city in INTL_CITIES:
        for sector in SECTORS:
            for tpl in intl_templates:
                stage = random.choice(STAGES)
                qs.append(tpl.format(city=city, sector=sector, stage=stage))
    country_templates = [
        "{country} {sector} startups list",
        "top {sector} companies in {country} with careers",
        "{country} tech startups hiring international remote workers",
        "{sector} startup ecosystem {country} directory",
    ]
    for country in INTL_COUNTRIES:
        for sector in SECTORS:
            qs.append(random.choice(country_templates).format(country=country, sector=sector))
    random.shuffle(qs)
    return qs


def _clean_name(title: str, domain: str) -> str | None:
    t = re.split(r"\s*[\|\u2013\u2014]\s*", title)[0].strip()
    t = _TITLE_JUNK.sub("", t).strip()
    if not t or len(t) > 60:
        t = domain.split(".")[0].replace("-", " ").title()
    low = t.lower()
    if any(bad in low for bad in _JUNK_WORDS):
        return None
    return t


def harvest(queries_n: int = 12, results_per_query: int = 15):
    from ddgs import DDGS

    queries = _queries()
    idx = int(db.get_progress(SOURCE, "query_idx", -1)) + 1
    if idx >= len(queries):
        idx = 0  # cycle forever
    batch = queries[idx : idx + queries_n]
    db.set_progress(SOURCE, "query_idx", idx + len(batch) - 1)

    inserted = dupes = skipped = 0
    ddgs = DDGS()
    for q in batch:
        city = next((c for c in CITIES + INTL_CITIES if c.lower() in q.lower()), "")
        country = next((co for co in INTL_COUNTRIES if co.lower() in q.lower()), "")
        try:
            results = list(ddgs.text(q, max_results=results_per_query))
        except Exception as e:
            db.log(SOURCE, "WARN", f"search failed for {q!r}: {e}")
            time.sleep(random.uniform(3, 7))
            continue

        rows = []
        for r in results:
            try:
                dom = urlparse(r["href"]).netloc.replace("www.", "")
            except Exception:
                continue
            if not dom or any(dom == b or dom.endswith("." + b) for b in BLOCKLIST):
                # aggregators aren't companies — but queue their list pages for
                # the generic page-scraper to mine for company links
                title_low = (r.get("title") or "").lower()
                if dom and any(w in title_low for w in ("startups", "companies", "list", "directory", "funded")):
                    try:
                        from . import list_pages
                        list_pages.queue_page(r["href"])
                    except Exception:
                        pass
                continue
            name = _clean_name(r.get("title", ""), dom)
            if not name:
                skipped += 1
                continue
            rows.append({
                "name": name,
                "city": city or country,
                "website": f"https://{dom}",
                "industry": "",
                "stage": "",
                "dpiit": False,
            })
        i, d = db.upsert_companies(rows, SOURCE)
        inserted += i
        dupes += d
        db.set_progress(SOURCE, "last_query", q)
        db.log(SOURCE, "INFO", f"{q!r}: {len(results)} results -> +{i} new ({d} dup)")
        time.sleep(random.uniform(2.0, 4.5))

    return {"source": SOURCE, "queries": len(batch), "inserted": inserted,
            "duplicates": dupes, "skipped": skipped}
