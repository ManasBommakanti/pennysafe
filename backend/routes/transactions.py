import csv
import io
from datetime import date

from flask import Blueprint, Response, jsonify, request

from db import get_db, public
from routes.util import bad_request
from services.learn import find_learned
from services import splits as split_service
from services import tags as tag_service
from services.rules import compute_split
from services.pipeline import Categorizer, recategorize_all

bp = Blueprint("transactions", __name__)

def _iso_date(value):
    """A YYYY-MM-DD date string, or ValueError (answered as a 400)."""
    return date.fromisoformat(str(value)).isoformat()


SELECT = """
SELECT t.*, c.name AS category_name, c.color AS category_color, COALESCE(c.kind,'expense') AS category_kind,
       c.group_name AS category_group, a.name AS account_name, a.institution AS account_institution
FROM transactions t
JOIN accounts a ON a.id = t.account_id
LEFT JOIN categories c ON c.id = t.category_id
"""

SORTS = {
    "date_desc": "t.date DESC, t.id DESC", "date_asc": "t.date ASC, t.id ASC",
    "amount_asc": "t.amount ASC", "amount_desc": "t.amount DESC", "payee": "t.payee COLLATE NOCASE ASC, t.date DESC",
}


def _filters(args):
    where, params = [], []
    leaf = False
    if args.get("start"):
        where.append("t.date >= ?"); params.append(args["start"])
    if args.get("end"):
        where.append("t.date <= ?"); params.append(args["end"])
    if args.get("account_id"):
        where.append("t.account_id = ?"); params.append(int(args["account_id"]))
    cat = args.get("category_id")
    if cat == "none":
        where.append("t.category_id IS NULL"); leaf = True
    elif cat:
        where.append("t.category_id = ?"); params.append(int(cat)); leaf = True
    if args.get("group"):
        where.append("c.group_name = ?"); params.append(args["group"]); leaf = True
    if args.get("kind"):
        where.append("COALESCE(c.kind,'expense') = ?"); params.append(args["kind"]); leaf = True
    if args.get("payee"):
        where.append("t.payee = ?"); params.append(args["payee"]); leaf = True
    if args.get("tag_id") == "none":
        where.append("NOT EXISTS (SELECT 1 FROM transaction_tags tt WHERE tt.transaction_id IN (t.id, t.parent_id))")
    elif args.get("tag_id"):
        where.append(tag_service.tag_filter_sql()); params.append(int(args["tag_id"])); leaf = True
    if args.get("q"):
        q = f"%{args['q']}%"
        where.append("(t.payee LIKE ? OR t.imported_payee LIKE ? OR t.notes LIKE ? OR printf('%.2f', abs(t.amount)) LIKE ?)")
        params += [q, q, q, q]
    if args.get("direction") == "out":
        where.append("t.amount < 0")
    elif args.get("direction") == "in":
        where.append("t.amount > 0")
    if args.get("min"):
        where.append("abs(t.amount) >= ?"); params.append(float(args["min"]))
    if args.get("max"):
        where.append("abs(t.amount) <= ?"); params.append(float(args["max"]))
    if args.get("excluded") == "only":
        where.append("t.excluded = 1")
    elif args.get("excluded") != "include":
        pass  # excluded rows are shown but greyed out by default
    if leaf:
        where.append("t.is_split_parent = 0")
    else:
        where.append("t.parent_id IS NULL")
    return " AND ".join(where) or "1=1", params


def _attach_splits(conn, items):
    parents = [t["id"] for t in items if t["is_split_parent"]]
    if not parents:
        return items
    kids = conn.execute(SELECT + f" WHERE t.parent_id IN ({','.join('?' * len(parents))}) ORDER BY t.id", parents).fetchall()
    by_parent = {}
    for k in kids:
        by_parent.setdefault(k["parent_id"], []).append(public(k))
    for t in items:
        if t["is_split_parent"]:
            t["splits"] = by_parent.get(t["id"], [])
    return items


@bp.get("/api/transactions")
def list_transactions():
    conn = get_db()
    where, params = _filters(request.args)
    sort = SORTS.get(request.args.get("sort"), SORTS["date_desc"])
    limit = min(int(request.args.get("limit", 100)), 2000)
    offset = int(request.args.get("offset", 0))
    rows = conn.execute(f"{SELECT} WHERE {where} ORDER BY {sort} LIMIT ? OFFSET ?", (*params, limit, offset)).fetchall()
    agg = conn.execute(
        f"SELECT COUNT(*) n, COALESCE(SUM(CASE WHEN t.amount<0 THEN t.amount END),0) outflow, "
        f"COALESCE(SUM(CASE WHEN t.amount>0 THEN t.amount END),0) inflow "
        f"FROM transactions t LEFT JOIN categories c ON c.id=t.category_id WHERE {where}", params).fetchone()
    items = tag_service.attach(conn, _attach_splits(conn, [public(r) for r in rows]))
    return jsonify({"items": items, "total": agg["n"], "outflow": round(agg["outflow"], 2), "inflow": round(agg["inflow"], 2)})


def _suggestion(conn, txn, category_id):
    """After a manual categorization, offer to make it a rule for similar transactions."""
    others = conn.execute(
        "SELECT COUNT(*) FROM transactions WHERE payee=? AND id != ? AND category_locked=0 "
        "AND (category_id IS NULL OR category_id != ?)", (txn["payee"], txn["id"], category_id)).fetchone()[0]
    existing = find_learned(conn, "default", txn["payee"], "category")
    return {"type": "category", "payee": txn["payee"], "category_id": category_id, "other_count": others,
            "rule_exists": bool(existing)}


@bp.patch("/api/transactions/<int:tid>")
def update_transaction(tid):
    conn = get_db()
    txn = conn.execute("SELECT * FROM transactions WHERE id=?", (tid,)).fetchone()
    if not txn:
        return bad_request("Transaction not found", 404)
    data = request.get_json(force=True) or {}
    if "tag_ids" in data and data["tag_ids"] != "auto" and not isinstance(data["tag_ids"], list):
        return bad_request("tag_ids must be a list of tag ids, or \"auto\"")
    sets, params, suggestion = [], [], None
    if "category_id" in data:
        if data["category_id"] == "auto":
            conn.execute("UPDATE transactions SET category_locked=0 WHERE id=?", (tid,))
            recategorize_all(conn, "id=?", (tid,))
        else:
            cid = int(data["category_id"]) if data["category_id"] not in (None, "") else None
            sets += ["category_id=?", "category_locked=1"]; params.append(cid)
            if cid is not None and txn["category_id"] != cid:
                suggestion = _suggestion(conn, dict(txn), cid)
    if "payee" in data and data["payee"] != txn["payee"]:
        new = (data["payee"] or "").strip()
        if new:
            sets += ["payee=?", "payee_locked=1"]; params.append(new)
            others = conn.execute("SELECT COUNT(*) FROM transactions WHERE payee=? AND id != ?",
                                  (txn["payee"], tid)).fetchone()[0]
            suggestion = {"type": "rename", "from_payee": txn["payee"], "to_payee": new, "other_count": others}
    if "notes" in data:
        sets.append("notes=?"); params.append(data["notes"])
    if "date" in data:
        sets.append("date=?"); params.append(_iso_date(data["date"]))
    if "excluded" in data:
        sets.append("excluded=?"); params.append(1 if data["excluded"] else 0)
    if "amount" in data and txn["source"] == "manual":
        sets.append("amount=?"); params.append(float(data["amount"]))
    if sets:
        conn.execute(f"UPDATE transactions SET {', '.join(sets)} WHERE id=?", (*params, tid))
    if "tag_ids" in data:
        if data["tag_ids"] == "auto":  # hand the tags back to the rules
            conn.execute("UPDATE transactions SET tags_locked=0 WHERE id=?", (tid,))
            recategorize_all(conn, "id=?", (tid,))
        else:
            tag_service.set_tags(conn, [tid], data["tag_ids"])
    conn.commit()
    row = tag_service.attach(conn, _attach_splits(conn, [public(conn.execute(SELECT + " WHERE t.id=?", (tid,)).fetchone())]))[0]
    return jsonify({"transaction": row, "suggestion": suggestion})


@bp.post("/api/transactions/bulk")
def bulk_update():
    conn = get_db()
    data = request.get_json(force=True) or {}
    ids = [int(i) for i in data.get("ids", [])]
    if not ids:
        return bad_request("No transactions selected")
    marks = ",".join("?" * len(ids))
    if "category_id" in data:
        if data["category_id"] == "auto":
            conn.execute(f"UPDATE transactions SET category_locked=0 WHERE id IN ({marks})", ids)
            recategorize_all(conn, f"id IN ({marks})", tuple(ids))
        else:
            cid = int(data["category_id"]) if data["category_id"] not in (None, "") else None
            conn.execute(f"UPDATE transactions SET category_id=?, category_locked=1 WHERE id IN ({marks})", (cid, *ids))
    if "excluded" in data:
        conn.execute(f"UPDATE transactions SET excluded=? WHERE id IN ({marks})", (1 if data["excluded"] else 0, *ids))
    if data.get("payee"):
        conn.execute(f"UPDATE transactions SET payee=?, payee_locked=1 WHERE id IN ({marks})", (data["payee"], *ids))
    if data.get("add_tag_ids"):
        tag_service.set_tags(conn, ids, data["add_tag_ids"], mode="add")
    if data.get("remove_tag_ids"):
        tag_service.set_tags(conn, ids, data["remove_tag_ids"], mode="remove")
    if data.get("delete"):
        conn.execute(f"DELETE FROM transactions WHERE id IN ({marks})", ids)
    conn.commit()
    return jsonify({"updated": len(ids)})


@bp.post("/api/transactions")
def create_transaction():
    conn = get_db()
    d = request.get_json(force=True) or {}
    try:
        acct = int(d["account_id"]); amount = float(d["amount"]); dt = _iso_date(d["date"])
    except (KeyError, TypeError, ValueError):
        return bad_request("account_id, date and amount are required")
    payee = (d.get("payee") or "").strip()
    cid = d.get("category_id")
    txn = {"account_id": acct, "date": dt, "amount": amount, "imported_payee": payee, "notes": d.get("notes") or "",
           "category_locked": 1 if cid else 0, "payee_locked": 1, "payee": payee, "category_id": int(cid) if cid else None}
    Categorizer(conn).run(txn, payee)  # a category you picked is locked, so rules only add tags (and fill notes)
    tag_ids = d.get("tag_ids")
    cur = conn.execute(
        "INSERT INTO transactions (account_id, date, amount, imported_payee, payee, category_id, category_locked, payee_locked, notes, source) "
        "VALUES (?,?,?,?,?,?,?,1,?, 'manual')",
        (acct, dt, amount, payee, txn["payee"] or payee, txn["category_id"], txn["category_locked"], txn["notes"]))
    if isinstance(tag_ids, list) and tag_ids:
        tag_service.set_tags(conn, [cur.lastrowid], tag_ids)
    elif txn.get("tag_ids"):
        tag_service.save_rule_tags(conn, cur.lastrowid, txn["tag_ids"], set())
    parts = compute_split(amount, txn["split"]) if txn.get("split") else None
    if parts:
        split_service.write(conn, conn.execute("SELECT * FROM transactions WHERE id=?", (cur.lastrowid,)).fetchone(), parts)
    conn.commit()
    row = public(conn.execute(SELECT + " WHERE t.id=?", (cur.lastrowid,)).fetchone())
    return jsonify(tag_service.attach(conn, [row])[0]), 201


@bp.delete("/api/transactions/<int:tid>")
def delete_transaction(tid):
    conn = get_db()
    conn.execute("DELETE FROM transactions WHERE id=?", (tid,))
    conn.commit()
    return jsonify({"deleted": tid})


@bp.post("/api/transactions/<int:tid>/split")
def split_transaction(tid):
    conn = get_db()
    parent = conn.execute("SELECT * FROM transactions WHERE id=?", (tid,)).fetchone()
    if not parent or parent["parent_id"]:
        return bad_request("Transaction not found", 404)
    splits = (request.get_json(force=True) or {}).get("splits") or []
    if len(splits) < 2:
        return bad_request("A split needs at least two parts")
    try:
        total = round(sum(float(s["amount"]) for s in splits), 2)
    except (KeyError, TypeError, ValueError):
        return bad_request("Each part needs an amount")
    if abs(total - parent["amount"]) > 0.009:
        return bad_request(f"Parts add up to {total:.2f} but the transaction is {parent['amount']:.2f}")
    split_service.write(conn, parent, [
        (float(s["amount"]), int(s["category_id"]) if s.get("category_id") not in (None, "") else None, s.get("notes"))
        for s in splits])
    conn.execute("UPDATE transactions SET split_locked=1 WHERE id=?", (tid,))  # yours now: rules leave it alone
    conn.commit()
    return jsonify({"ok": True})


@bp.delete("/api/transactions/<int:tid>/split")
def unsplit_transaction(tid):
    """Remove a split. Rules won't split it again, unless ?auto=1, which hands the split back to the rules."""
    conn = get_db()
    split_service.remove(conn, tid)
    auto = request.args.get("auto") == "1"
    conn.execute("UPDATE transactions SET split_locked=? WHERE id=?", (0 if auto else 1, tid))
    conn.commit()
    if auto:
        recategorize_all(conn, "id=?", (tid,))
    return jsonify({"ok": True})


@bp.get("/api/export.csv")
def export_csv():
    conn = get_db()
    rows = conn.execute(SELECT + " WHERE t.is_split_parent=0 ORDER BY t.date DESC").fetchall()
    # A split part also carries the tags of the purchase it came from.
    tagged = tag_service.tags_by_txn(conn, [r["id"] for r in rows] + [r["parent_id"] for r in rows if r["parent_id"]])
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["date", "account", "payee", "imported_payee", "category", "group", "amount", "notes", "tags", "excluded"])
    def text(v):  # bank descriptions starting with = + - @ would run as spreadsheet formulas
        v = v or ""
        return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v
    for r in rows:
        w.writerow([text(r["date"]), text(r["account_name"]), text(r["payee"]), text(r["imported_payee"]),
                    text(r["category_name"]), text(r["category_group"]), f"{r['amount']:.2f}", text(r["notes"]),
                    text("; ".join(sorted({g["name"] for g in tagged.get(r["id"], []) + tagged.get(r["parent_id"], [])},
                                          key=str.lower))), r["excluded"]])
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=transactions.csv"})
