"""Continuous harvesting runner. Runs sources round-robin forever (or for N rounds)."""
import argparse
import json
import signal
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from harvester import db
from harvester.sources import (startup_india, ddg_search, founders_directory,
                               list_pages, datasets, competitor, github_lists,
                               person_first)

RUNNING = True


def _stop(signum, frame):
    global RUNNING
    RUNNING = False
    print(f"\n[{datetime.now():%H:%M:%S}] stop requested, finishing current batch...", flush=True)


signal.signal(signal.SIGINT, _stop)
signal.signal(signal.SIGTERM, _stop)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=0, help="0 = run forever")
    ap.add_argument("--pages-per-round", type=int, default=40)
    ap.add_argument("--queries-per-round", type=int, default=12)
    args = ap.parse_args()

    db.init_db()
    rnd = 0
    while RUNNING:
        rnd += 1
        print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] round {rnd}: dpiit directory", flush=True)
        try:
            result = startup_india.harvest(pages=args.pages_per_round)
            print("  -> " + json.dumps(result), flush=True)
            if result["pages"] == 0:
                print("  no progress this round; sleeping 60s", flush=True)
                time.sleep(60)
        except Exception:
            err = traceback.format_exc()
            db.log("runner", "ERROR", err)
            print(err, file=sys.stderr, flush=True)
            time.sleep(30)

        if not RUNNING:
            break
        print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] round {rnd}: ddg discovery", flush=True)
        try:
            result = ddg_search.harvest(queries_n=args.queries_per_round)
            print("  -> " + json.dumps(result), flush=True)
        except Exception:
            err = traceback.format_exc()
            db.log("runner", "ERROR", err)
            print(err, file=sys.stderr, flush=True)
            time.sleep(30)

        for src_name, fn in (
            ("founders_directory", lambda: founders_directory.harvest(limit=100)),
            ("list_pages", list_pages.harvest),
            ("open_datasets", datasets.harvest),
            ("github_lists", github_lists.harvest),
            ("person_first", lambda: person_first.harvest(n_queries=8)),
            ("competitor_expansion", lambda: competitor.harvest(n_companies=6)),
        ):
            if not RUNNING:
                break
            print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] round {rnd}: {src_name}", flush=True)
            try:
                result = fn()
                print("  -> " + json.dumps(result), flush=True)
            except Exception:
                err = traceback.format_exc()
                db.log("runner", "ERROR", f"{src_name}: {err}")
                print(err, file=sys.stderr, flush=True)
        s = db.stats()
        print(f"  TOTAL COMPANIES: {s['total']}", flush=True)
        if args.rounds and rnd >= args.rounds:
            break
        if RUNNING:
            time.sleep(2)

    print("runner stopped.", flush=True)


if __name__ == "__main__":
    main()
