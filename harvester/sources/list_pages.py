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
        # More Indian directories & aggregators
        "https://www.thestartuplab.in/startups/",
        "https://www.startup-baz.com/startup-companies",
        "https://www.godatabase.com/",
        "https://www.thefundedstartup.com/",
        "https://www.siliconindia.com/startups/",
        "https://startups.startupinsider.in/",
        "https://www.fundedhere.in/",
        "https://kredible.ai/startups",
        "https://www.indiaretailing.com/category/startups/",
        "https://www.business-standard.com/topic/startups",
        "https://www.livemint.com/companies/start-up",
        "https://economictimes.indiatimes.com/topic/startups",
        "https://www.thehindubusinessline.com/companies/start-ups",
        "https://analyticsindiamag.com/category/startups/",
        "https://www.analyticsvidhya.com/category/startups/",
        "https://dqindia.com/category/startups/",
        "https://www.entrepreneur.com/topic/startups",
        "https://www.forbesindia.com/category/startups",
        "https://www.businesstoday.in/topic/startups",
        "https://techcrunch.com/tag/india/",
        "https://www.thehindu.com/business/startups/",
        # Global aggregators & directories
        "https://www.startupranking.com/",
        "https://www.f6s.com/companies",
        "https://www.crunchbase.com/hub/startups",
        "https://pitchbook.com/profiles",
        "https://www.tracxn.com/explore/startups",
        "https://www.cbinsights.com/company",
        "https://www.dealroom.co/companies",
        "https://www.startupgenome.com/companies",
        "https://www.angel.co/companies",
        "https://www.producthunt.com/companies",
        "https://www.betapage.co/startups",
        "https://www.startuplist.africa/",
        "https://www.disruptafrica.com/companies",
        "https://www.weforum.org/companies",
        "https://www.gust.com/companies",
        "https://www.funded.com/startups",
        # VC portfolios - more Indian VCs
        "https://www.blume.vc/portfolio",
        "https://www.sequoia.com/in/portfolio/",
        "https://www.peakxv.com/surge",
        "https://www.accel.com/companies",
        "https://www.elevationcap.com/portfolio",
        "https://www.matrixpartnersindia.com/portfolio/",
        "https://www.kalaari.com/portfolio/",
        "https://www.lightspeedvp.com/portfolio/",
        "https://www.100x.vc/portfolio",
        "https://antler.co/portfolio",
        "https://www.venturecatalysts.co/portfolio",
        "https://www.lvh.vc/portfolio",
        "https://www.z47.vc/portfolio",
        "https://www.together.fund/portfolio",
        "https://www.stellarisvp.com/portfolio",
        "https://www.arkamvc.com/portfolio",
        "https://www.untitledvc.com/portfolio",
        "https://www.whiteboard.capital/portfolio",
        "https://www.powerhouse.vc/portfolio",
        "https://www.primevp.in/portfolio",
        "https://www.axilor.com/portfolio",
        "https://www.growthstory.in/portfolio",
        # Accelerator/incubator portfolios
        "https://www.ycombinator.com/companies",
        "https://www.techstars.com/portfolio",
        "https://www.500startups.com/portfolio",
        "https://www.plugandplaytechcenter.com/portfolio",
        "https://www.alphabeta.io/portfolio",
        "https://www.entrepreneurfund.vc/portfolio",
        "https://www.t-hub.co/startups/",
        "https://nsrcel.org/startups/",
        "https://www.cie.iiitb.ac.in/startups/",
        "https://www.iitb.ac.in/startups",
        "https://www.iisc.ac.in/startups",
        "https://www.iitm.ac.in/startups",
        "https://www.iitd.ac.in/startups",
        "https://www.iitk.ac.in/startups",
        "https://www.iith.ac.in/startups",
        "https://www.iitg.ac.in/startups",
        "https://www.iitr.ac.in/startups",
        "https://www.iitbhu.ac.in/startups",
        # Sector-specific Indian directories
        "https://www.indianweb2.com/tag/fintech/",
        "https://www.indianweb2.com/tag/edtech/",
        "https://www.indianweb2.com/tag/healthtech/",
        "https://www.indianweb2.com/tag/saas/",
        "https://www.indianweb2.com/tag/ai/",
        "https://www.indianweb2.com/tag/deeptech/",
        "https://www.entrackr.com/category/fintech/",
        "https://www.entrackr.com/category/edtech/",
        "https://www.entrackr.com/category/healthtech/",
        "https://www.entrackr.com/category/saas/",
        "https://www.entrackr.com/category/ai-ml/",
        "https://www.inc42.com/buzz/fintech/",
        "https://www.inc42.com/buzz/edtech/",
        "https://www.inc42.com/buzz/healthtech/",
        "https://www.inc42.com/buzz/saas/",
        "https://www.inc42.com/buzz/ai/",
        "https://www.yourstory.com/topic/fintech",
        "https://www.yourstory.com/topic/edtech",
        "https://www.yourstory.com/topic/healthtech",
        "https://www.yourstory.com/topic/saas",
        "https://www.yourstory.com/topic/artificial-intelligence",
        # Government & industry directories
        "https://www.startupindia.gov.in/content/sih/en/search.html",
        "https://www.investindia.gov.in/sector/startups",
        "https://www.meity.gov.in/startups",
        "https://www.dpiit.gov.in/startups",
        "https://www.nasscom.in/startups",
        "https://www.softwareexports.org/startups",
        "https://www.stpi.in/startups",
        "https://www.keralastartupmission.org/startups",
        "https://www.gujaratstartup.in/",
        "https://www.maharashtra-startup.in/",
        "https://www.karnataka.gov.in/startup",
        "https://www.telangana.gov.in/startups",
        "https://www.tamilnadu.gov.in/startups",
        "https://www.rajasthan.gov.in/startups",
        "https://www.upstartup.in/",
        "https://www.biharcestartup.in/",
        "https://www.odishastartup.in/",
        "https://www.punjabstartup.in/",
        "https://www.haryanastartup.in/",
        # International city/region directories
        "https://www.berlinstartupjobs.com/companies/",
        "https://www.londonstartupjobs.com/companies/",
        "https://www.parisstartupjobs.com/companies/",
        "https://www.amsterdamstartupjobs.com/companies/",
        "https://www.barcelonastartupjobs.com/companies/",
        "https://www.stockholmstartupjobs.com/companies/",
        "https://www.copenhagenstartupjobs.com/companies/",
        "https://www.helsinkistartupjobs.com/companies/",
        "https://www.tokyostartupjobs.com/companies/",
        "https://www.singaporestartupjobs.com/companies/",
        "https://www.dubaistartupjobs.com/companies/",
        "https://www.telavivstartupjobs.com/companies/",
        "https://www.torontostartupjobs.com/companies/",
        "https://www.vancouverstartupjobs.com/companies/",
        "https://www.sydneystartupjobs.com/companies/",
        "https://www.melbournestartupjobs.com/companies/",
        "https://www.aucklandstartupjobs.com/companies/",
        # More global directories
        "https://www.f6s.com/programs",
        "https://www.gust.com/programs",
        "https://www.angel.co/programs",
        "https://www.startupbootcamp.org/portfolio",
        "https://www.masschallenge.org/startups",
        "https://www.techstars.com/accelerators",
        "https://www.ycombinator.com/companies",
        "https://www.500startups.com/portfolio",
        "https://www.plugandplaytechcenter.com/portfolio",
        "https://www.alphabeta.io/portfolio",
        "https://www.entrepreneurfund.vc/portfolio",
        "https://www.villagelabs.io/portfolio",
        "https://www.entrepreneurfirst.com/companies",
        "https://www.antler.co/portfolio",
        "https://www.entrepreneursroundtable.com/portfolio",
        "https://www.dreamit.com/portfolio",
        "https://www.boltdrive.com/portfolio",
        "https://www.foundersfactory.com/portfolio",
        "https://www.zinc.vc/portfolio",
        "https://www.hackerstage.com/portfolio",
        "https://www.backed.vc/portfolio",
        "https://www.localglobe.vc/portfolio",
        "https://www.episode1.com/portfolio",
        "https://www.passioncapital.com/portfolio",
        "https://www.notion.capital/portfolio",
        "https://www.pointninecap.com/portfolio",
        "https://www.speedinvest.com/portfolio",
        "https://www.cherry.vc/portfolio",
        "https://www.lafamiglia.vc/portfolio",
        "https://www.northzone.com/portfolio",
        "https://www.atomico.com/portfolio",
        "https://www.indexventures.com/portfolio",
        "https://www.sequoia.com/portfolio",
        "https://www.a16z.com/portfolio",
        "https://www.benchmark.com/portfolio",
        "https://www.greylock.com/portfolio",
        "https://www.accel.com/portfolio",
        "https://www.nevp.com/portfolio",
        "https://www.bvp.com/portfolio",
        "https://www.gv.com/portfolio",
        "https://www.kpcb.com/portfolio",
        "https://www.matrixpartners.com/portfolio",
        "https://www.redpoint.com/portfolio",
        "https://www.lightspeedvp.com/portfolio",
        "https://www.ggv.com/portfolio",
        "https://www.sequoiacap.com/portfolio",
        "https://www.peakxv.com/portfolio",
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
