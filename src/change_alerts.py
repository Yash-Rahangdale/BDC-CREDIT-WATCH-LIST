"""What changed since last quarter, and what in the filing supports it."""
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from bs4 import BeautifulSoup

from src.watchlist_score import compute_watchlist_scores

TOPIC_TERMS = ("non-accrual", "restructur", "unrealized depreciation", "unrealized loss",
               "amendment", "default", "fair value")
SUFFIXES = r"[,\s]+(inc|llc|l\.l\.c|lp|l\.p|ltd|corp|co|holdings|holdco)\.?$"


def find_deteriorations(holdings: pd.DataFrame, period: str, prior: str) -> pd.DataFrame:
    """Issuers held in both quarters whose watchlist score went up."""
    scores = compute_watchlist_scores(holdings)
    now = scores[scores["period_end"] == period]
    before = scores[scores["period_end"] == prior]
    merged = now.merge(before, on="issuer", suffixes=("", "_before"))
    worse = merged[merged["watchlist_score"] > merged["watchlist_score_before"]]
    return worse.sort_values(["watchlist_score", "fair_value"], ascending=False).reset_index(drop=True)


def new_reasons(row) -> list:
    old = set(row["watchlist_reasons_before"].split("; "))
    return [r for r in row["watchlist_reasons"].split("; ") if r not in old and r != "none"]


def load_passages(path: str) -> list:
    """Narrative text blocks of a cached filing. Tables are dropped."""
    file = Path(path)
    if not file.exists():
        return []
    soup = BeautifulSoup(file.read_bytes(), "lxml")
    for tag in soup(["table", "script", "style", "ix:header"]):
        tag.decompose()
    blocks = (" ".join(t.get_text(" ").split()) for t in soup.find_all(["p", "div"])
              if not t.find(["p", "div"]))
    return [b for b in blocks if 80 <= len(b) <= 1500]


def core_name(issuer: str) -> str:
    name = issuer.split(" and ")[0].split("(")[0].strip()
    previous = None
    while name != previous:
        previous, name = name, re.sub(SUFFIXES, "", name, flags=re.I)
    return name.strip(" ,.")


def _rank(passages: list, limit: int) -> list:
    scored = [(sum(term in p.lower() for term in TOPIC_TERMS), p) for p in passages]
    return [p for score, p in sorted(scored, key=lambda x: -x[0]) if score][:limit]


def find_evidence(passages: list, issuer: str, limit: int = 3) -> list:
    """Passages that name the issuer AND mention a credit topic. Empty means none found."""
    name = core_name(issuer)
    if len(name) < 4:
        return []
    pattern = re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.I)
    return _rank([p for p in passages if pattern.search(p)], limit)


def portfolio_context(passages: list, limit: int = 2) -> list:
    """Portfolio-wide non-accrual commentary. Not evidence about any one issuer."""
    return _rank([p for p in passages if "non-accrual" in p.lower()], limit)


def save_decision(conn: sqlite3.Connection, ticker, issuer, period, decision, note):
    conn.execute("""CREATE TABLE IF NOT EXISTS alert_reviews (
        ticker TEXT, issuer TEXT, period_end TEXT, decision TEXT, note TEXT, reviewed_at TEXT,
        PRIMARY KEY (ticker, issuer, period_end))""")
    conn.execute("INSERT OR REPLACE INTO alert_reviews VALUES (?,?,?,?,?,?)",
                 (ticker, issuer, period, decision, note, datetime.now(timezone.utc).isoformat()))
    conn.commit()


def load_decisions(conn: sqlite3.Connection, ticker, period) -> dict:
    try:
        rows = conn.execute("SELECT issuer, decision, note FROM alert_reviews "
                            "WHERE ticker=? AND period_end=?", (ticker, period)).fetchall()
    except sqlite3.OperationalError:  # nothing reviewed yet
        return {}
    return {issuer: (decision, note) for issuer, decision, note in rows}
