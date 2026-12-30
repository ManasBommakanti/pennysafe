"""Tags: labels that cut across categories ("Japan 2026", "Apartment move").

A transaction can carry any number of tags. Tags come from two places:
  - you, on the Transactions page; that sets tags_locked so rules leave the row's tags alone
  - rules with an "add tag" action; re-running rules recomputes these on unlocked rows

In reports a tag on a split purchase counts for every part of it, so the tagged rows are
the leaf rows (not split parents) whose own id, or whose parent's id, carries the tag.
"""
from collections import defaultdict

from services.analytics import KIND

# (tag_id, tid) for every leaf row a tag applies to. UNION removes the double count when
# both a split purchase and one of its parts carry the same tag.
TAGGED = """
SELECT tt.tag_id, t.id AS tid FROM transaction_tags tt
JOIN transactions t ON t.id = tt.transaction_id AND t.is_split_parent = 0
UNION
SELECT tt.tag_id, k.id FROM transaction_tags tt
JOIN transactions k ON k.parent_id = tt.transaction_id
"""


def tag_filter_sql():
    """WHERE fragment (one ? for the tag id) matching rows the tag applies to; use with leaf rows only."""
    return f"t.id IN (SELECT tid FROM ({TAGGED}) WHERE tag_id = ?)"


def existing_ids(conn, ids):
    """The ids, as ints, that name real tags, in the order given. Ignores anything that isn't an id."""
    clean = []
    for i in ids or []:
        try:
            n = int(i)
        except (TypeError, ValueError):
            continue
        if not isinstance(i, bool) and n not in clean:
            clean.append(n)
    if not clean:
        return []
    found = {r[0] for r in conn.execute(f"SELECT id FROM tags WHERE id IN ({','.join('?' * len(clean))})", clean)}
    return [i for i in clean if i in found]


def tags_by_txn(conn, txn_ids):
    """{transaction id: [{id, name, color, archived}]}, tags in name order."""
    out = defaultdict(list)
    ids = list(txn_ids)
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        rows = conn.execute(
            f"SELECT tt.transaction_id, g.id, g.name, g.color, g.archived FROM transaction_tags tt "
            f"JOIN tags g ON g.id = tt.tag_id WHERE tt.transaction_id IN ({','.join('?' * len(chunk))}) "
            f"ORDER BY g.name COLLATE NOCASE", chunk).fetchall()
        for r in rows:
            out[r[0]].append({"id": r[1], "name": r[2], "color": r[3], "archived": r[4]})
    return out


def attach(conn, items):
    """Add a "tags" list to each transaction dict, and to its split parts."""
    ids = [t["id"] for t in items] + [s["id"] for t in items for s in t.get("splits", [])]
    by_txn = tags_by_txn(conn, ids)
    for t in items:
        t["tags"] = by_txn.get(t["id"], [])
        for s in t.get("splits", []):
            s["tags"] = by_txn.get(s["id"], [])
    return items


def set_tags(conn, txn_ids, tag_ids, mode="replace"):
    """Change tags by hand on some transactions (replace, add or remove) and lock them against rules."""
    tag_ids = existing_ids(conn, tag_ids)
    txn_ids = [int(i) for i in txn_ids]
    for i in range(0, len(txn_ids), 500):
        chunk = txn_ids[i:i + 500]
        marks = ",".join("?" * len(chunk))
        if mode == "replace":
            conn.execute(f"DELETE FROM transaction_tags WHERE transaction_id IN ({marks})", chunk)
        if mode == "remove":
            if tag_ids:
                conn.execute(f"DELETE FROM transaction_tags WHERE transaction_id IN ({marks}) "
                             f"AND tag_id IN ({','.join('?' * len(tag_ids))})", (*chunk, *tag_ids))
        else:
            conn.executemany("INSERT OR IGNORE INTO transaction_tags (transaction_id, tag_id) VALUES (?,?)",
                             [(t, g) for t in chunk for g in tag_ids])
        conn.execute(f"UPDATE transactions SET tags_locked=1 WHERE id IN ({marks})", chunk)


def save_rule_tags(conn, txn_id, tag_ids, current=None):
    """Make an unlocked transaction's tags exactly what the rules gave it. Returns True if anything changed."""
    want = set(existing_ids(conn, tag_ids)) if tag_ids else set()
    have = set(current) if current is not None else {
        r[0] for r in conn.execute("SELECT tag_id FROM transaction_tags WHERE transaction_id=?", (txn_id,))}
    if want == have:
        return False
    if have - want:
        gone = sorted(have - want)
        conn.execute(f"DELETE FROM transaction_tags WHERE transaction_id=? AND tag_id IN ({','.join('?' * len(gone))})",
                     (txn_id, *gone))
    conn.executemany("INSERT OR IGNORE INTO transaction_tags (transaction_id, tag_id) VALUES (?,?)",
                     [(txn_id, g) for g in sorted(want - have)])
    return True


def all_tag_ids(conn):
    """{transaction id: {tag ids}} for every tagged transaction."""
    out = defaultdict(set)
    for r in conn.execute("SELECT transaction_id, tag_id FROM transaction_tags"):
        out[r[0]].add(r[1])
    return out


def carry_over(conn, from_id, to_id):
    """A posted transaction replacing a pending one keeps the tags you set by hand."""
    prev = conn.execute("SELECT tags_locked FROM transactions WHERE id=?", (from_id,)).fetchone()
    if not prev or not prev[0]:
        return
    conn.execute("DELETE FROM transaction_tags WHERE transaction_id=?", (to_id,))
    conn.execute("INSERT INTO transaction_tags (transaction_id, tag_id) "
                 "SELECT ?, tag_id FROM transaction_tags WHERE transaction_id=?", (to_id, from_id))
    conn.execute("UPDATE transactions SET tags_locked=1 WHERE id=?", (to_id,))


def drop_from_rules(conn, tag_id):
    """A deleted tag leaves the rules that added it. Rules left with nothing to do are deleted.
    Returns (rules changed, rules deleted)."""
    import json
    changed = deleted = 0
    for r in conn.execute("SELECT id, actions FROM rules").fetchall():
        acts = json.loads(r[1])
        keep = [a for a in acts if not (a.get("field") == "tag" and str(a.get("value")) == str(tag_id))]
        if len(keep) == len(acts):
            continue
        if keep:
            conn.execute("UPDATE rules SET actions=? WHERE id=?", (json.dumps(keep), r[0]))
            changed += 1
        else:
            conn.execute("DELETE FROM rules WHERE id=?", (r[0],))
            deleted += 1
    return changed, deleted


# ---------- reports ----------

REPORT_BASE = f"""
FROM transactions t
JOIN ({TAGGED}) tg ON tg.tid = t.id
LEFT JOIN categories c ON c.id = t.category_id
WHERE t.excluded = 0
"""


def _period(start, end):
    where, params = "", []
    if start:
        where += " AND t.date >= ?"; params.append(start)
    if end:
        where += " AND t.date <= ?"; params.append(end)
    return where, params


def list_with_totals(conn):
    """Every tag with its usage: spending (net of refunds), income, transaction count, first and last date.
    Totals cover all time: a tag usually marks something with its own start and end."""
    stats = {r["tag_id"]: dict(r) for r in conn.execute(
        f"SELECT tg.tag_id, COUNT(*) AS count, "
        f"COALESCE(-SUM(CASE WHEN {KIND}='expense' THEN t.amount END), 0) AS spending, "
        f"COALESCE(SUM(CASE WHEN {KIND}='income' THEN t.amount END), 0) AS income, "
        f"MIN(t.date) AS first_date, MAX(t.date) AS last_date "
        f"{REPORT_BASE} GROUP BY tg.tag_id")}
    out = []
    for g in conn.execute("SELECT * FROM tags ORDER BY archived, name COLLATE NOCASE").fetchall():
        s = stats.get(g["id"], {})
        out.append({**dict(g), "count": s.get("count", 0), "spending": round(s.get("spending", 0), 2),
                    "income": round(s.get("income", 0), 2), "first_date": s.get("first_date"),
                    "last_date": s.get("last_date")})
    return out


def summary(conn, tag_id, start=None, end=None):
    """What one tag cost: totals, spending by category and group, by month, and the biggest payees."""
    period, pp = _period(start, end)
    base = f"{REPORT_BASE} AND tg.tag_id = ?{period}"
    params = (tag_id, *pp)
    tot = conn.execute(
        f"SELECT COUNT(*) AS count, "
        f"COALESCE(-SUM(CASE WHEN {KIND}='expense' THEN t.amount END), 0) AS spending, "
        f"COALESCE(SUM(CASE WHEN {KIND}='income' THEN t.amount END), 0) AS income, "
        f"MIN(t.date) AS first_date, MAX(t.date) AS last_date {base}", params).fetchone()
    cats = [dict(r) for r in conn.execute(
        f"SELECT t.category_id, COALESCE(c.name, 'Uncategorized') AS name, COALESCE(c.group_name, 'Other') AS group_name, "
        f"c.color, -SUM(t.amount) AS amount, COUNT(*) AS count {base} AND {KIND}='expense' "
        f"GROUP BY t.category_id ORDER BY amount DESC", params)]
    groups = defaultdict(float)
    for c in cats:
        c["amount"] = round(c["amount"], 2)
        groups[c["group_name"]] += c["amount"]
    months = [{"month": r["month"], "spending": round(r["spending"], 2)} for r in conn.execute(
        f"SELECT substr(t.date, 1, 7) AS month, -SUM(t.amount) AS spending {base} AND {KIND}='expense' "
        f"GROUP BY month ORDER BY month", params)]
    payees = [{"payee": r["payee"], "amount": round(r["amount"], 2), "count": r["count"]} for r in conn.execute(
        f"SELECT t.payee, -SUM(t.amount) AS amount, COUNT(*) AS count {base} AND {KIND}='expense' "
        f"GROUP BY t.payee ORDER BY amount DESC LIMIT 10", params)]
    spending, income = round(tot["spending"], 2), round(tot["income"], 2)
    return {
        "count": tot["count"], "spending": spending, "income": income, "net": round(income - spending, 2),
        "first_date": tot["first_date"], "last_date": tot["last_date"],
        "by_category": cats,
        "by_group": sorted(({"group_name": g, "amount": round(a, 2)} for g, a in groups.items()), key=lambda g: -g["amount"]),
        "by_month": months,
        "top_payees": payees,
    }
