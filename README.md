# Company Harvester — 24/7 global company discovery

Builds an ever-growing database of companies (India + international, every sector and stage) to target for jobs or outreach. Runs forever — new companies are discovered every round and never stored twice.

## 8 discovery engines (round-robin, deduped)

| Engine | What it does |
|---|---|
| DPIIT/Startup India registry | Pages through ~150k recognized startups |
| DuckDuckGo discovery | 7,700 rotating queries across cities × sectors × stages (45 intl cities + 29 countries) |
| founders-directory | YC company mirror (~1k) |
| Aggregator pages | 90+ directories (GrowthList, Seedtable, VC portfolios, etc.) + auto-discovered lists |
| GitHub list mining | Mines awesome-lists on GitHub for company links |
| Open datasets | Ingests public funding CSVs |
| Person-first | Finds founders on public search results → their companies (reverse order) |
| Competitor expansion | One company → similar companies (snowball) |

Enrichment: `contact_agent` extracts emails/phones/careers/LinkedIn/X from each company's site. `enrich_agent` fills founders/industry via LLM (optional).

Data lands in `data/companies.db` (SQLite, unique on name+city).

## Quick start

```bash
git clone <your-repo-url> && cd company-harvester
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium-headless-shell

cp .env.example .env   # put your key inside
# ZEN_API_KEY=sk-...  from https://opencode.ai  (model: muse-spark-1.2-contributor-free)
# enrich_agent reads it; harvesting works without it
```

## Run

```bash
# one-off test (3 DPIIT pages + a few DDG queries)
python runner.py --rounds 1 --pages-per-round 3 --queries-per-round 5

# run forever
python runner.py

# in parallel (separate terminals) — contact/social extraction + LLM enrichment
python contact_agent.py
python enrich_agent.py

# export
python export.py          # -> exports/all_companies.csv + city_*.md + people.csv
./pull.sh                 # if you run on a server: checkpoints WAL and pulls DB
```

## Where to tweak

| Want to… | Edit |
|---|---|
| Add cities/sectors | `harvester/sources/ddg_search.py` → `CITIES`, `INTL_CITIES`, `INTL_COUNTRIES`, `SECTORS`, `STAGES` |
| Add directory pages | `harvester/sources/list_pages.py` → `DEFAULT_PAGES`, or just add URLs to `data/list_pages.txt` (one per line) — DDG auto-queues new lists there too |
| Filter junk titles | `ddg_search.py` → `BLOCKLIST`, `_JUNK_WORDS` |
| Change LLM model | `enrich_agent.py` → `MODEL`, `API_URL` |
| Change DB location | `harvester/db.py` → `DB_PATH` |

## Server deployment (systemd, auto-restart)

```bash
# on your VM
sudo tee /etc/systemd/system/harvester.service  # see runner.py --help for flags
sudo tee /etc/systemd/system/contact-agent.service
sudo tee /etc/systemd/system/enrich-agent.service
sudo systemctl daemon-reload && sudo systemctl enable --now harvester contact-agent enrich-agent
sudo journalctl -u harvester -f
```

Backups: `harvester-backup.timer` snapshots `data/companies.db` every 12h to `~/backups/`.

## Data

Never commit these (already gitignored): `.env`, `data/`, `exports/`, `*.db`.
Rotate any key that was ever pasted in chat.
