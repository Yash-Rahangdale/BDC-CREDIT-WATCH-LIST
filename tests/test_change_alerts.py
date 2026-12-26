import sqlite3
import tempfile
from pathlib import Path

import pandas as pd

from src.change_alerts import (find_deteriorations, find_evidence, load_decisions,
                               load_passages, save_decision)


def run():
    rows = [("2026-03-31", "Acme Holdings, LLC", 100, 95, 0), ("2026-06-30", "Acme Holdings, LLC", 100, 70, 1),
            ("2026-03-31", "Beta Inc.", 100, 100, 0), ("2026-06-30", "Beta Inc.", 100, 100, 0)]
    holdings = pd.DataFrame(rows, columns=["period_end", "issuer", "cost", "fair_value", "non_accrual"])
    holdings["industry"] = "Software"
    alerts = find_deteriorations(holdings, "2026-06-30", "2026-03-31")
    assert list(alerts["issuer"]) == ["Acme Holdings, LLC"]

    hit = "During the quarter we placed our loan to Acme on non-accrual status after a missed payment."
    other = "Acmetric is an unrelated business whose fair value rose during the quarter, as expected here."
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "doc.htm"
        path.write_text(f"<html><body><p>{hit}</p><p>{other}</p><table><tr><td>{hit}</td></tr></table></body></html>")
        passages = load_passages(str(path))
    assert find_evidence(passages, "Acme Holdings, LLC") == [hit]
    assert find_evidence(passages, "Beta Inc.") == []

    conn = sqlite3.connect(":memory:")
    assert load_decisions(conn, "ARCC", "2026-06-30") == {}
    save_decision(conn, "ARCC", "Beta Inc.", "2026-06-30", "Dismissed", "ok")
    assert load_decisions(conn, "ARCC", "2026-06-30") == {"Beta Inc.": ("Dismissed", "ok")}
    print("PASS")


if __name__ == "__main__":
    run()
