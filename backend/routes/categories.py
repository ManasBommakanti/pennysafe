import json

from flask import Blueprint, jsonify, request

from db import GROUP_COLORS, get_db
from routes.util import bad_request, period_args
from services import analytics
from services.pipeline import recategorize_all

bp = Blueprint("categories", __name__)


@bp.get("/api/categories")
def list_categories():
    conn = get_db()
    rows = conn.execute(
        "SELECT c.*, (SELECT COUNT(*) FROM transactions t WHERE t.category_id=c.id) AS txn_count "
        "FROM categories c ORDER BY c.sort_order, c.name").fetchall()
    return jsonify([dict(r) for r in rows])


@bp.post("/api/categories")
def create_category():
    conn = get_db()
    d = request.get_json(force=True) or {}
    name = (d.get("name") or "").strip()
    if not name:
        return bad_request("Name is required")
    if conn.execute("SELECT 1 FROM categories WHERE name=? COLLATE NOCASE", (name,)).fetchone():
        return bad_request("A category with that name already exists")
    group = (d.get("group_name") or "Other").strip()
    kind = d.get("kind") or "expense"
    color = d.get("color") or GROUP_COLORS.get(group) or "#898781"
    order = conn.execute("SELECT COALESCE(MAX(sort_order),0)+1 FROM categories WHERE group_name=?", (group,)).fetchone()[0]
    cur = conn.execute("INSERT INTO categories (name, group_name, kind, color, budget, sort_order) VALUES (?,?,?,?,?,?)",
                       (name, group, kind, color, d.get("budget"), order))
    conn.commit()
    return jsonify(dict(conn.execute("SELECT * FROM categories WHERE id=?", (cur.lastrowid,)).fetchone())), 201


@bp.patch("/api/categories/<int:cid>")
def update_category(cid):
    conn = get_db()
    d = request.get_json(force=True) or {}
    sets, params = [], []
    for f in ("name", "group_name", "kind", "color", "hidden"):
        if f in d:
            sets.append(f"{f}=?"); params.append(d[f])
    if "budget" in d:
        b = d["budget"]
        sets.append("budget=?"); params.append(float(b) if b not in (None, "") else None)
    if "group_name" in d and "color" not in d and d["group_name"] in GROUP_COLORS:
        sets.append("color=?"); params.append(GROUP_COLORS[d["group_name"]])
    if not sets:
        return bad_request("Nothing to update")
    conn.execute(f"UPDATE categories SET {', '.join(sets)} WHERE id=?", (*params, cid))
    conn.commit()
    return jsonify(dict(conn.execute("SELECT * FROM categories WHERE id=?", (cid,)).fetchone()))


@bp.delete("/api/categories/<int:cid>")
def delete_category(cid):
    """Delete a category. ?merge_into=<id> moves its transactions and rules to another category first."""
    conn = get_db()
    target = request.args.get("merge_into")
    target = int(target) if target else None
    conn.execute("UPDATE transactions SET category_id=? WHERE category_id=?", (target, cid))
    for r in conn.execute("SELECT id, actions FROM rules").fetchall():
        actions = json.loads(r["actions"])
        # Split parts move to the new category, or become uncategorized; the split itself stays.
        split_hit = False
        for a in actions:
            if a.get("field") == "split" and isinstance(a.get("value"), list):
                for part in a["value"]:
                    if str(part.get("category")) == str(cid):
                        part["category"] = target
                        split_hit = True
        hit = [a for a in actions if a.get("field") == "category" and str(a.get("value")) == str(cid)]
        if split_hit and not hit:
            conn.execute("UPDATE rules SET actions=? WHERE id=?", (json.dumps(actions), r["id"]))
        if not hit:
            continue
        if target:
            for a in hit:
                a["value"] = target
            conn.execute("UPDATE rules SET actions=? WHERE id=?", (json.dumps(actions), r["id"]))
        else:
            rest = [a for a in actions if a not in hit]
            if rest:
                conn.execute("UPDATE rules SET actions=? WHERE id=?", (json.dumps(rest), r["id"]))
            else:
                conn.execute("DELETE FROM rules WHERE id=?", (r["id"],))
    conn.execute("DELETE FROM categories WHERE id=?", (cid,))
    conn.commit()
    recategorize_all(conn, "category_id IS NULL")
    return jsonify({"deleted": cid})


@bp.get("/api/categories/<cid>/detail")
def category_detail(cid):
    start, end = period_args(request.args)
    category_id = None if cid == "none" else int(cid)
    return jsonify(analytics.category_detail(get_db(), category_id, start, end))
