"""Contact extraction agent: visits websites of companies that lack contact
info and extracts emails, phone numbers, and careers-page links.
Runs as its own forever-loop process, checkpointed by company id.
"""
import re
import signal
import sys
import time
import traceback
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from harvester import db

RUNNING = True
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"}
TIMEOUT = 12

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
PHONE_RE = re.compile(r"(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}\b|\+\d{1,3}[\s-]?\d{3}[\s-]?\d{3,4}[\s-]?\d{3,4}")
CAREERS_HINTS = ("greenhouse.io", "lever.co", "workable.com", "darwinbox", "zoho recruit",
                 "smartrecruiters", "ashbyhq.com", "rippling-ats", "bamboohr.com",
                 "jobs.lever.co", "boards.greenhouse", "myworkdayjobs.com", "successfactors")
CAREER_PATHS = ("/careers", "/career", "/jobs", "/join-us", "/about/careers")

BAD_EMAIL_PARTS = ("sentry", "example.com", "wixpress", "@2x", ".png", ".jpg", ".webp", "godaddy")

SOCIAL_RE = re.compile(
    r'href="(https?://(?:www\.)?(linkedin\.com/company/[^"\'#?]+|'
    r'(?:twitter|x)\.com/[A-Za-z0-9_]{2,15}|instagram\.com/[A-Za-z0-9_.]{2,30}|'
    r'facebook\.com/(?!sharer|dialog)[A-Za-z0-9_.\-]{2,50}|youtube\.com/@[A-Za-z0-9_.\-]{2,40}))"',
    re.IGNORECASE,
)


def extract_socials(html_text: str) -> dict[str, str]:
    found = {}
    for m in SOCIAL_RE.finditer(html_text):
        url = m.group(1)
        low = url.lower()
        if "twitter.com/" in low or low.startswith("x.com/"):
            key = "x"
        elif "linkedin.com" in low:
            key = "li"
        elif "instagram.com" in low:
            key = "ig"
        elif "facebook.com" in low:
            key = "fb"
        else:
            key = "yt"
        base = url.rstrip("/").split("?")[0]
        found.setdefault(key, f"https://{base}" if not base.startswith("http") else base)
    return found


def _stop(sig, frame):
    global RUNNING
    RUNNING = False


signal.signal(signal.SIGINT, _stop)
signal.signal(signal.SIGTERM, _stop)


def extract_from_site(base_url: str) -> dict:
    found = {"emails": set(), "phones": set(), "careers": ""}
    socials: dict[str, str] = {}
    urls = [base_url.rstrip("/") + p for p in ("", "/contact", "/contact-us")] + [
        base_url.rstrip("/") + p for p in CAREER_PATHS
    ]
    for url in urls:
        if not RUNNING:
            break
        try:
            r = requests.get(url, headers=UA, timeout=TIMEOUT)
            if r.status_code != 200 or not r.text:
                continue
        except requests.RequestException:
            continue
        text = r.text
        for m in EMAIL_RE.findall(text):
            if not any(b in m.lower() for b in BAD_EMAIL_PARTS):
                found["emails"].add(m.lower())
        for m in PHONE_RE.findall(text):
            digits = re.sub(r"\D", "", m)
            if len(digits) in (10, 12):
                found["phones"].add(m.strip())
        low = text.lower()
        socials.update(extract_socials(text))
        if not found["careers"]:
            if any(h in low for h in CAREERS_HINTS):
                found["careers"] = url if url.rstrip("/").endswith(
                    tuple(p.strip("/") for p in CAREER_PATHS)) else base_url
            else:
                import html
                for match in re.finditer(r'href="([^"]*)"[^>]*>([^<]{0,30}career[^<]{0,20}|[^<]{0,20}we.?re hiring[^<]{0,20})', low):
                    href = html.unescape(match.group(1))
                    if href.startswith("mailto") or href.startswith("#"):
                        continue
                    if href.startswith("http"):
                        found["careers"] = href
                    elif href.startswith("/"):
                        from urllib.parse import urlparse
                        pr = urlparse(base_url)
                        found["careers"] = f"{pr.scheme}://{pr.netloc}{href}"
                    break
        if len(found["emails"]) >= 3 and found["careers"] and len(socials) >= 2:
            break
    result = {k: (sorted(v) if isinstance(v, set) else v) for k, v in found.items()}
    result["socials"] = socials
    return result


def main():
    db.init_db()
    last_id = int(db.get_progress("contact_agent", "last_id", 0))
    print(f"contact-agent starting after id={last_id}", flush=True)
    while RUNNING:
        rows = db.get_conn().execute(
            """SELECT id, name, website FROM companies
               WHERE id > ? AND website != '' AND careers_url = ''
               ORDER BY id LIMIT 25""",
            (last_id,),
        ).fetchall()
        if not rows:
            time.sleep(30)
            last_id = 0  # cycle again for newly added companies
            continue
        for cid, name, site in rows:
            if not RUNNING:
                break
            info = extract_from_site(site)
            social_str = " ".join(f"{k}:{v}" for k, v in info["socials"].items())
            conn = db.get_conn()
            row = conn.execute("SELECT notes FROM companies WHERE id=?", (cid,)).fetchone()
            old_notes = row[0] if row else ""
            new_bits = [b for b in (
                "; ".join(info["emails"]),
                "; ".join(info["phones"]),
                old_notes,
            ) if b]
            merged_notes = " | ".join(new_bits)
            conn.execute(
                """UPDATE companies SET careers_url=CASE WHEN ?!='' THEN ?
                       ELSE careers_url END,
                   notes=?, socials=CASE WHEN ?!='' THEN ? ELSE socials END,
                   updated_at=datetime('now') WHERE id=?""",
                (info["careers"], info["careers"], merged_notes, social_str, social_str, cid),
            )
            conn.commit()
            last_id = cid
            db.set_progress("contact_agent", "last_id", cid)
            tag = f"+{len(info['emails'])}email/{len(info['phones'])}phone/{len(info['socials'])}social"
            print(f"[{name[:40]}] {tag} {info['careers'][:60]}", flush=True)
            db.log("contact_agent", "INFO", f"id={cid} {name}: {tag}")
            time.sleep(1.0)
    print("contact-agent stopped.", flush=True)


if __name__ == "__main__":
    main()
