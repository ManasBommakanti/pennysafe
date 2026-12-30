"""Insert transactions from any source without creating duplicates.

Duplicate checks, in order:
  1. Same external id (Plaid transaction id, OFX FITID) on the same account.
  2. Same row hash (date + amount + description + how many identical rows came
     before it in the same file), so re-importing an overlapping CSV is safe.
  3. Cross-source fuzzy match: same account and amount, within 3 days, but
     from a different source (e.g. a CSV row that Plaid already synced).
"""
import hashlib
from collections import Counter
from datetime import date, timedelta

from services import splits
from services.pipeline import Categorizer
from services.rules import compute_split
from services.tags import save_rule_tags


def row_hash(account_id, d, amount, description, occurrence):
    key = f"{account_id}|{d}|{amount:.2f}|{' '.join((description or '').upper().split())}|{occurrence}"
    return hashlib.sha1(key.encode()).hexdigest()


def _fuzzy_candidates(conn, account_id, source, d, amount, claimed):
    lo = (date.fromisoformat(d) - timedelta(days=3)).isoformat()
    hi = (date.fromisoformat(d) + timedelta(days=3)).isoformat()
    rows = conn.execute(
        "SELECT id FROM transactions WHERE account_id=? AND source != ? AND source NOT IN ('manual','split') "
        "AND abs(amount - ?) < 0.005 AND date BETWEEN ? AND ? AND parent_id IS NULL",
        (account_id, source, amount, lo, hi),
    ).fetchall()
    return [r["id"] for r in rows if r["id"] not in claimed]


def insert_rows(conn, account_id, rows, source, import_id=None):
    """rows: dicts with date, amount, description, bank_category, external_id?, merchant?, pending?

    Returns (added, skipped).
    """
    cz = Categorizer(conn)
    seen = Counter()
    claimed = set()
    added = skipped = 0
    for r in rows:
        amount = round(float(r["amount"]), 2)
        desc = (r.get("description") or "").strip()
        ext = r.get("external_id") or None
        occ_key = (r["date"], amount, " ".join(desc.upper().split()))
        occurrence = seen[occ_key]
        seen[occ_key] += 1
        h = None if ext else row_hash(account_id, r["date"], amount, desc, occurrence)

        if ext and conn.execute("SELECT 1 FROM transactions WHERE account_id=? AND external_id=?", (account_id, ext)).fetchone():
            skipped += 1
            continue
        if h and conn.execute("SELECT 1 FROM transactions WHERE account_id=? AND import_hash=?", (account_id, h)).fetchone():
            skipped += 1
            continue
        fuzzy = _fuzzy_candidates(conn, account_id, source, r["date"], amount, claimed)
        if fuzzy:
            claimed.add(fuzzy[0])
            skipped += 1
            continue

        txn = {
            "account_id": account_id, "date": r["date"], "amount": amount, "imported_payee": desc,
            "bank_category": r.get("bank_category"), "notes": r.get("notes") or "",
            "category_locked": 0, "payee_locked": 0,
        }
        cz.run(txn, r.get("merchant"))
        cur = conn.execute(
            "INSERT INTO transactions (account_id, date, amount, imported_payee, payee, merchant_hint, bank_category, "
            "category_id, notes, pending, source, external_id, import_hash, import_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (account_id, r["date"], amount, desc, txn["payee"], r.get("merchant"), r.get("bank_category"),
             txn.get("category_id"), txn["notes"], 1 if r.get("pending") else 0, source, ext, h, import_id),
        )
        claimed.add(cur.lastrowid)
        if txn["tag_ids"]:
            save_rule_tags(conn, cur.lastrowid, txn["tag_ids"], set())
        parts = compute_split(amount, txn["split"]) if txn["split"] else None
        if parts:
            splits.write(conn, {**txn, "id": cur.lastrowid, "pending": 1 if r.get("pending") else 0}, parts)
        added += 1
    return added, skipped


def record_balance(conn, account_id, balance, as_of=None):
    as_of = as_of or date.today().isoformat()
    conn.execute(
        "INSERT INTO balance_snapshots (account_id, date, balance) VALUES (?,?,?) "
        "ON CONFLICT(account_id, date) DO UPDATE SET balance=excluded.balance",
        (account_id, as_of, balance),
    )
    latest = conn.execute(
        "SELECT date, balance FROM balance_snapshots WHERE account_id=? ORDER BY date DESC LIMIT 1", (account_id,)
    ).fetchone()
    conn.execute(
        "UPDATE accounts SET current_balance=?, balance_updated_at=? WHERE id=?",
        (latest["balance"], latest["date"], account_id),
    )
