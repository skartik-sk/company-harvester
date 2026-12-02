"""LLM enrichment agent: asks the model for founder names / sector / stage /
careers URL for companies with missing fields. Low-rate, checkpointed, cycles.
API key is read from .env (OPENROUTER_API_KEY) — never hardcode it.
"""
import json
import os
import signal
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from harvester import db

RUNNING = True
API_URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"
OPENROUTER_KEY_NAME = "OPENROUTER_API_KEY"


def _load_env():
    env_path = Path(__file__).parent / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_load_env()


def _stop(sig, frame):
    global RUNNING
    RUNNING = False


signal.signal(signal.SIGINT, _stop)
signal.signal(signal.SIGTERM, _stop)


def ask_llm(name: str, city: str) -> dict | None:
    key = os.environ.get(OPENROUTER_KEY_NAME, "")
    if not key:
        return None
    prompt = (
        f'For the company "{name}"'
        + (f" based in {city}" if city else "")
        + ", return ONLY compact JSON: "
        '{"founders":"comma separated or empty","industry":"","stage":"","company_type":"startup|mnc|gcc|unknown","linkedin":""}'
        ". linkedin = the company's LinkedIn page URL if you know it, else empty. No prose."
    )
    try:
        r = requests.post(
            API_URL,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://github.com",
                "X-Title": "company-harvester",
            },
            json={
                "model": MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.1,
            },
            timeout=30,
        )
        if r.status_code != 200:
            return None
        data = r.json()
        txt = data.get("choices", [{}])[0].get("message", {}).get("content", "").strip()
        if not txt:
            return None
        txt = txt[txt.find("{"): txt.rfind("}") + 1]
        return json.loads(txt)
    except Exception:
        return None


def main():
    db.init_db()
    while RUNNING:
        rows = db.get_conn().execute(
            """SELECT id, name, city FROM companies
               WHERE founders = '' AND industry IN ('', 'N/A')
               ORDER BY id LIMIT 20"""
        ).fetchall()
        if not rows:
            print("nothing to enrich; sleeping 120s", flush=True)
            time.sleep(120)
            continue
        done = 0
        for cid, name, city in rows:
            if not RUNNING:
                break
            info = ask_llm(name, city)
            if info:
                conn = db.get_conn()
                li = (info.get("linkedin") or "").strip()
                if li and not li.startswith("http"):
                    li = "https://" + li
                socials = f"li:{li}" if li and "linkedin.com" in li else ""
                conn.execute(
                    """UPDATE companies SET founders=?, industry=?,
                       updated_at=datetime('now') WHERE id=?""",
                    (
                        info.get("founders", ""),
                        info.get("industry", "") or info.get("company_type", ""),
                        cid,
                    ),
                )
                if socials:
                    conn.execute(
                        "UPDATE companies SET socials=? WHERE id=? AND (socials IS NULL OR socials='')",
                        (socials, cid),
                    )
                conn.commit()
                db.log("llm_enrich", "INFO", f"{name}: founders={info.get('founders','')!r}")
                done += 1
            time.sleep(2)
        print(f"enriched {done}/{len(rows)}", flush=True)


if __name__ == "__main__":
    main()