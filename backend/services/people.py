"""Money sent to and received from people (Zelle, Venmo, Apple Cash, Cash App).

Received money starts in the "Person-to-Person" transfer category, so it is not
counted until you say what it is. A choice is saved as a rule
"payee is X and amount > 0 (or < 0) -> category", which outranks the built-ins.
"""
import json
import re
from collections import Counter, defaultdict

from services.defaults import PEER_PATTERN
from services.pipeline import recategorize_all
from services.rules import load_rules

PEER = re.compile(PEER_PATTERN)
DIRECTIONS = {"received": "gt", "sent": "lt"}


def _peer_rows(conn, start, end):
    rows = conn.execute(
        "SELECT t.id, t.date, t.amount, t.payee, t.imported_payee, t.category_id, t.category_locked, "
        "c.name AS category, c.kind FROM transactions t LEFT JOIN categories c ON c.id = t.category_id "
        "WHERE t.excluded = 0 AND t.is_split_parent = 0 AND t.date BETWEEN ? AND ? ORDER BY t.date",
        (start, end)).fetchall()
    return [dict(r) for r in rows if PEER.search((r["imported_payee"] or "").upper())]


def list_people(conn, start, end):
    unsorted_id = _category_id(conn, "Person-to-Person")
    people = defaultdict(lambda: {"received": [], "sent": []})
    for r in _peer_rows(conn, start, end):
        people[r["payee"]]["received" if r["amount"] > 0 else "sent"].append(r)
    out = []
    for payee, d in people.items():
        row = {"payee": payee, "last_date": max(r["date"] for r in d["received"] + d["sent"])}
        for direction, txns in d.items():
            cats = Counter(r["category_id"] for r in txns)
            row[direction] = {
                "total": round(abs(sum(r["amount"] for r in txns)), 2),
                "count": len(txns),
                # What most of this money is counted as now, and whether some rows differ.
                "category_id": cats.most_common(1)[0][0] if txns else None,
                "mixed": len(cats) > 1,
                "locked": sum(1 for r in txns if r["category_locked"]),
            }
        out.append(row)
    out.sort(key=lambda p: -(p["received"]["total"] + p["sent"]["total"]))
    all_rows = [r for d in people.values() for r in d["received"]]
    return {
        "people": out,
        "received_total": round(sum(r["amount"] for r in all_rows), 2),
        "unsorted_total": round(sum(r["amount"] for r in all_rows if r["category_id"] == unsorted_id), 2),
        "sent_total": round(-sum(r["amount"] for d in people.values() for r in d["sent"]), 2),
        "unsorted_category_id": unsorted_id,
        # Every payment in the period, for the stats on the People page (filtered by category in the browser).
        "payments": [{"date": r["date"], "amount": r["amount"], "payee": r["payee"], "category_id": r["category_id"]}
                     for d in people.values() for r in d["received"] + d["sent"]],
    }


def set_choice(conn, payee, direction, category_id):
    """Count money received from / sent to `payee` as `category_id`, now and for future imports."""
    op = DIRECTIONS[direction]
    conds = [{"field": "payee", "op": "is", "value": payee}, {"field": "amount", "op": op, "value": 0}]
    actions = json.dumps([{"field": "category", "value": int(category_id)}])
    existing = next((r for r in load_rules(conn) if r["origin"] == "learned" and _same(r["conditions"], conds)), None)
    if existing:
        conn.execute("UPDATE rules SET actions=?, enabled=1 WHERE id=?", (actions, existing["id"]))
    else:
        conn.execute("INSERT INTO rules (stage, conditions, actions, origin) VALUES ('default', ?, ?, 'learned')",
                     (json.dumps(conds), actions))
    conn.commit()
    sign = ">" if op == "gt" else "<"
    changed = recategorize_all(conn, f"payee = ? COLLATE NOCASE AND amount {sign} 0", (payee,))
    locked = conn.execute(f"SELECT COUNT(*) FROM transactions WHERE payee = ? COLLATE NOCASE AND amount {sign} 0 "
                          "AND category_locked = 1 AND category_id <> ?", (payee, int(category_id))).fetchone()[0]
    return {"changed": changed, "locked": locked}


def _same(a, b):
    key = lambda c: (c.get("field"), c.get("op"), str(c.get("value")).lower())
    return sorted(map(key, a)) == sorted(map(key, b))


def _category_id(conn, name):
    r = conn.execute("SELECT id FROM categories WHERE name = ?", (name,)).fetchone()
    return r["id"] if r else None
