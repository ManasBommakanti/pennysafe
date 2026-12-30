import json

from flask import Blueprint, jsonify, request

from db import get_db
from routes.util import bad_request
from services.learn import learn_category, learn_rename
from services.pipeline import recategorize_all
from services.rules import load_rules, rank_rules, rule_matches, validate_rule
from services.tags import existing_ids

bp = Blueprint("rules", __name__)


@bp.get("/api/rules")
def list_rules():
    conn = get_db()
    ranked = rank_rules(load_rules(conn))
    order = {r["id"]: i for i, r in enumerate(ranked)}
    rules = load_rules(conn)
    for r in rules:
        r["run_order"] = order.get(r["id"])
    rules.sort(key=lambda r: (r["run_order"] is None, r["run_order"] if r["run_order"] is not None else 0))
    return jsonify(rules)


def _check(conn, d):
    """validate_rule, plus: every tag and split category a rule uses must exist."""
    err = validate_rule(d)
    if err:
        return err
    wanted = [a["value"] for a in d["actions"] if a.get("field") == "tag"]
    if len(existing_ids(conn, wanted)) != len(set(int(v) for v in wanted)):
        return "that tag no longer exists"
    cats = {int(p["category"]) for a in d["actions"] if a.get("field") == "split" for p in a["value"]
            if p.get("category") is not None}
    if cats and conn.execute(f"SELECT COUNT(*) FROM categories WHERE id IN ({','.join('?' * len(cats))})",
                             list(cats)).fetchone()[0] != len(cats):
        return "a split part's category no longer exists"
    return None


def _payload(d):
    return {
        "stage": d.get("stage") or "default",
        "conditions": d.get("conditions") or [],
        "actions": d.get("actions") or [],
        "enabled": 1 if d.get("enabled", True) else 0,
    }


@bp.post("/api/rules")
def create_rule():
    conn = get_db()
    d = _payload(request.get_json(force=True) or {})
    err = _check(conn, d)
    if err:
        return bad_request(err)
    cur = conn.execute("INSERT INTO rules (stage, conditions, actions, origin, enabled) VALUES (?,?,?, 'user', ?)",
                       (d["stage"], json.dumps(d["conditions"]), json.dumps(d["actions"]), d["enabled"]))
    conn.commit()
    changed = recategorize_all(conn) if (request.args.get("apply") != "0") else 0
    return jsonify({"id": cur.lastrowid, "changed": changed}), 201


@bp.put("/api/rules/<int:rid>")
def update_rule(rid):
    conn = get_db()
    d = _payload(request.get_json(force=True) or {})
    err = _check(conn, d)
    if err:
        return bad_request(err)
    conn.execute("UPDATE rules SET stage=?, conditions=?, actions=?, enabled=?, "
                 "origin=CASE WHEN origin='learned' THEN 'user' ELSE origin END WHERE id=?",
                 (d["stage"], json.dumps(d["conditions"]), json.dumps(d["actions"]), d["enabled"], rid))
    conn.commit()
    changed = recategorize_all(conn) if (request.args.get("apply") != "0") else 0
    return jsonify({"id": rid, "changed": changed})


@bp.patch("/api/rules/<int:rid>")
def toggle_rule(rid):
    conn = get_db()
    d = request.get_json(force=True) or {}
    conn.execute("UPDATE rules SET enabled=? WHERE id=?", (1 if d.get("enabled") else 0, rid))
    conn.commit()
    return jsonify({"id": rid, "changed": recategorize_all(conn)})


@bp.delete("/api/rules/<int:rid>")
def delete_rule(rid):
    conn = get_db()
    conn.execute("DELETE FROM rules WHERE id=?", (rid,))
    conn.commit()
    return jsonify({"deleted": rid, "changed": recategorize_all(conn)})


@bp.post("/api/rules/bulk-delete")
def bulk_delete_rules():
    """Delete several rules at once, then re-sort transactions a single time."""
    ids = (request.get_json(force=True) or {}).get("ids")
    if not isinstance(ids, list) or not ids or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
        return bad_request("ids must be a non-empty list of rule ids")
    if len(ids) > 5000:
        return bad_request("too many rules at once")
    conn = get_db()
    marks = ",".join("?" * len(ids))
    deleted = conn.execute(f"DELETE FROM rules WHERE id IN ({marks})", ids).rowcount
    conn.commit()
    return jsonify({"deleted": deleted, "changed": recategorize_all(conn) if deleted else 0})


@bp.post("/api/rules/preview")
def preview_rule():
    """Show which transactions a rule's conditions would match (before saving)."""
    conn = get_db()
    d = request.get_json(force=True) or {}
    rule = {"conditions": d.get("conditions") or []}
    err = validate_rule({**rule, "actions": [{"field": "notes"}]})
    if err:
        return bad_request(err)
    rows = conn.execute(
        "SELECT t.id, t.date, t.amount, t.imported_payee, t.payee, t.account_id, t.bank_category, t.notes, "
        "t.category_locked, c.name AS category_name, c.color AS category_color, a.name AS account_name "
        "FROM transactions t JOIN accounts a ON a.id=t.account_id LEFT JOIN categories c ON c.id=t.category_id "
        "WHERE t.parent_id IS NULL ORDER BY t.date DESC").fetchall()
    hits = [dict(r) for r in rows if rule_matches(rule, dict(r))]
    return jsonify({"count": len(hits), "items": hits[:200]})


@bp.post("/api/rules/run")
def run_rules():
    return jsonify({"changed": recategorize_all(get_db())})


@bp.post("/api/rules/learn")
def learn():
    conn = get_db()
    d = request.get_json(force=True) or {}
    if d.get("type") == "category":
        if not d.get("payee") or not d.get("category_id"):
            return bad_request("payee and category_id are required")
        rule_id, changed = learn_category(conn, d["payee"], d["category_id"])
    elif d.get("type") == "rename":
        if not d.get("from_payee") or not d.get("to_payee"):
            return bad_request("from_payee and to_payee are required")
        rule_id, changed = learn_rename(conn, d["from_payee"], d["to_payee"])
    else:
        return bad_request("type must be category or rename")
    return jsonify({"rule_id": rule_id, "changed": changed})
