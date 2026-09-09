import re
import sqlite3
import threading
import time
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "companies.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

_local = threading.local()

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    name_norm TEXT NOT NULL,
    city TEXT DEFAULT '',
    state TEXT DEFAULT '',
    industry TEXT DEFAULT '',
    stage TEXT DEFAULT '',
    website TEXT DEFAULT '',
    profile_url TEXT DEFAULT '',
    dpiit INTEGER DEFAULT 0,
    source TEXT DEFAULT '',
    founders TEXT DEFAULT '',
    careers_url TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    first_seen TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_company_unique
    ON companies(name_norm, COALESCE(NULLIF(city,''),'NA'));
CREATE INDEX IF NOT EXISTS idx_city ON companies(city);
CREATE TABLE IF NOT EXISTS progress (
    source TEXT NOT NULL,
    key TEXT NOT NULL,
    value TEXT,
    updated_at TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (source, key)
);
CREATE TABLE IF NOT EXISTS events (
    ts TEXT DEFAULT (datetime('now')),
    source TEXT,
    level TEXT,
    message TEXT
);
"""

_LEGAL = re.compile(
    r"\b(pvt|private|limited|ltd|llp|opc|incorporated|inc|technologies|technology)\b\.?",
    re.IGNORECASE,
)


def normalize_name(name: str) -> str:
    s = re.sub(r"[^\w\s]", " ", name.lower())
    s = _LEGAL.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()


def get_conn() -> sqlite3.Connection:
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = sqlite3.connect(DB_PATH, timeout=30)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        _local.conn = conn
    return conn


def init_db():
    conn = get_conn()
    conn.executescript(SCHEMA)
    # safe migrations for schema added after first deploy
    for stmt in (
        "ALTER TABLE companies ADD COLUMN socials TEXT DEFAULT ''",
    ):
        try:
            conn.execute(stmt)
        except sqlite3.OperationalError:
            pass  # column already exists
    conn.commit()


def upsert_companies(rows: list[dict], source: str) -> tuple[int, int]:
    """Insert rows with dedup. Returns (inserted, duplicates)."""
    conn = get_conn()
    inserted = dupes = 0
    for r in rows:
        name = (r.get("name") or "").strip()
        if not name:
            continue
        city = (r.get("city") or "").strip()
        try:
            cur = conn.execute(
                """INSERT OR IGNORE INTO companies
                   (name, name_norm, city, state, industry, stage, website,
                    profile_url, dpiit, source)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (
                    name,
                    normalize_name(name),
                    city,
                    (r.get("state") or "").strip(),
                    (r.get("industry") or "").strip(),
                    (r.get("stage") or "").strip(),
                    (r.get("website") or "").strip(),
                    (r.get("profile_url") or "").strip(),
                    1 if r.get("dpiit") else 0,
                    source,
                ),
            )
            if cur.rowcount:
                inserted += 1
            else:
                dupes += 1
        except sqlite3.Error as e:
            log("db", "ERROR", f"insert failed for {name!r}: {e}")
    conn.commit()
    return inserted, dupes


def set_progress(source: str, key: str, value):
    conn = get_conn()
    conn.execute(
        """INSERT INTO progress(source,key,value) VALUES(?,?,?)
           ON CONFLICT(source,key) DO UPDATE SET value=excluded.value,
           updated_at=datetime('now')""",
        (source, key, str(value)),
    )
    conn.commit()


def get_progress(source: str, key: str, default=None):
    row = get_conn().execute(
        "SELECT value FROM progress WHERE source=? AND key=?", (source, key)
    ).fetchone()
    return row[0] if row else default


def log(source: str, level: str, message: str):
    try:
        get_conn().execute(
            "INSERT INTO events(source,level,message) VALUES(?,?,?)",
            (source, level, message),
        )
        get_conn().commit()
    except sqlite3.Error:
        pass


def stats() -> dict:
    conn = get_conn()
    total = conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0]
    by_city = conn.execute(
        "SELECT city, COUNT(*) c FROM companies GROUP BY city ORDER BY c DESC LIMIT 15"
    ).fetchall()
    by_source = conn.execute(
        "SELECT source, COUNT(*) FROM companies GROUP BY source"
    ).fetchall()
    return {"total": total, "by_city": by_city, "by_source": by_source}
