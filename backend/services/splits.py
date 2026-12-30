"""Splitting one transaction into parts, by hand or by a rule.

The original stays as the split parent (is_split_parent=1, left out of reports); each part is a child row
(parent_id, source 'split') with its own amount and category. split_locked on the parent says who decides:
0 lets rules split, re-split or undo their own split; 1 means you did it by hand, so rules leave it alone.
"""
from collections import defaultdict


def write(conn, parent, parts):
    """Replace a transaction's parts. parent: a row/dict with id, account_id, date, imported_payee, payee, pending.
    parts: [(signed amount, category id or None, notes)]."""
    conn.execute("DELETE FROM transactions WHERE parent_id=?", (parent["id"],))
    conn.executemany(
        "INSERT INTO transactions (account_id, date, amount, imported_payee, payee, category_id, category_locked, "
        "payee_locked, notes, source, parent_id, pending) VALUES (?,?,?,?,?,?,1,1,?,'split',?,?)",
        [(parent["account_id"], parent["date"], round(amount, 2), parent["imported_payee"], parent["payee"], cid,
          notes or "", parent["id"], parent["pending"] or 0) for amount, cid, notes in parts])
    conn.execute("UPDATE transactions SET is_split_parent=1 WHERE id=?", (parent["id"],))


def remove(conn, parent_id):
    conn.execute("DELETE FROM transactions WHERE parent_id=?", (parent_id,))
    conn.execute("UPDATE transactions SET is_split_parent=0 WHERE id=?", (parent_id,))


def parts_by_parent(conn, parent_ids):
    """{parent id: [(amount, category id, notes, payee, date)]} in insertion order."""
    out = defaultdict(list)
    ids = list(parent_ids)
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        for r in conn.execute(
                f"SELECT parent_id, amount, category_id, notes, payee, date FROM transactions "
                f"WHERE parent_id IN ({','.join('?' * len(chunk))}) ORDER BY id", chunk):
            out[r[0]].append((round(r[1], 2), r[2], r[3] or "", r[4], r[5]))
    return out


def sync_rule_split(conn, txn, parts, current):
    """Make an unlocked transaction's split match what the rules want. parts: computed parts or None (no split).
    current: its existing parts from parts_by_parent. Returns True if anything changed."""
    if txn.get("split_locked"):
        return False
    if parts is None:
        if txn.get("is_split_parent"):
            remove(conn, txn["id"])
            return True
        return False
    want = [(round(a, 2), c, n, txn["payee"], txn["date"]) for a, c, n in parts]
    if txn.get("is_split_parent") and want == current:
        return False
    write(conn, txn, parts)
    return True
