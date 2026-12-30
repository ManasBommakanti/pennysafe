import re

from flask import Blueprint, jsonify, request

from db import get_db
from routes.util import bad_request
from services import tags as tag_service

bp = Blueprint("tags", __name__)

# New tags take the next color from the chart palette, so neighbours look different.
PALETTE = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#6250d6", "#e34948", "#008300"]
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
MAX_NAME = 60


def _name(d, conn, tid=None):
    """(clean name, error)."""
    name = " ".join((d.get("name") or "").split())
    if not name:
        return None, "Name is required"
    if len(name) > MAX_NAME:
        return None, f"Keep the name under {MAX_NAME} characters"
    clash = conn.execute("SELECT id FROM tags WHERE name=? COLLATE NOCASE AND id IS NOT ?", (name, tid)).fetchone()
    if clash:
        return None, "A tag with that name already exists"
    return name, None


def _color(d):
    c = d.get("color")
    return c if isinstance(c, str) and HEX.match(c) else None


def _one(conn, tid):
    return next((t for t in tag_service.list_with_totals(conn) if t["id"] == tid), None)


@bp.get("/api/tags")
def list_tags():
    return jsonify(tag_service.list_with_totals(get_db()))


@bp.post("/api/tags")
def create_tag():
    conn = get_db()
    d = request.get_json(force=True) or {}
    name, err = _name(d, conn)
    if err:
        return bad_request(err)
    if "color" in d and d["color"] not in (None, "") and not _color(d):
        return bad_request("color must look like #1a2b3c")
    count = conn.execute("SELECT COUNT(*) FROM tags").fetchone()[0]
    cur = conn.execute("INSERT INTO tags (name, color) VALUES (?,?)", (name, _color(d) or PALETTE[count % len(PALETTE)]))
    conn.commit()
    return jsonify(_one(conn, cur.lastrowid)), 201


@bp.patch("/api/tags/<int:tid>")
def update_tag(tid):
    conn = get_db()
    if not conn.execute("SELECT 1 FROM tags WHERE id=?", (tid,)).fetchone():
        return bad_request("Tag not found", 404)
    d = request.get_json(force=True) or {}
    sets, params = [], []
    if "name" in d:
        name, err = _name(d, conn, tid)
        if err:
            return bad_request(err)
        sets.append("name=?"); params.append(name)
    if "color" in d:
        if not _color(d):
            return bad_request("color must look like #1a2b3c")
        sets.append("color=?"); params.append(d["color"])
    if "archived" in d:
        sets.append("archived=?"); params.append(1 if d["archived"] else 0)
    if not sets:
        return bad_request("Nothing to update")
    conn.execute(f"UPDATE tags SET {', '.join(sets)} WHERE id=?", (*params, tid))
    conn.commit()
    return jsonify(_one(conn, tid))


@bp.delete("/api/tags/<int:tid>")
def delete_tag(tid):
    """Delete a tag: it comes off every transaction and out of every rule. Transactions themselves are untouched."""
    conn = get_db()
    if not conn.execute("SELECT 1 FROM tags WHERE id=?", (tid,)).fetchone():
        return bad_request("Tag not found", 404)
    rules_changed, rules_deleted = tag_service.drop_from_rules(conn, tid)
    untagged = conn.execute("DELETE FROM transaction_tags WHERE tag_id=?", (tid,)).rowcount
    conn.execute("DELETE FROM tags WHERE id=?", (tid,))
    conn.commit()
    return jsonify({"deleted": tid, "untagged": untagged, "rules_changed": rules_changed, "rules_deleted": rules_deleted})


@bp.get("/api/tags/<int:tid>/summary")
def tag_summary(tid):
    conn = get_db()
    tag = conn.execute("SELECT * FROM tags WHERE id=?", (tid,)).fetchone()
    if not tag:
        return bad_request("Tag not found", 404)
    start, end = request.args.get("start") or None, request.args.get("end") or None
    return jsonify({"tag": dict(tag), **tag_service.summary(conn, tid, start, end)})

