from flask import Blueprint, jsonify, request

from db import get_db
from routes.util import bad_request, period_args
from services import people

bp = Blueprint("people", __name__)


@bp.get("/api/people")
def list_people():
    start, end = period_args(request.args)
    return jsonify(people.list_people(get_db(), start, end))


@bp.put("/api/people/choice")
def set_choice():
    d = request.get_json(force=True) or {}
    payee, direction, cid = (d.get("payee") or "").strip(), d.get("direction"), d.get("category_id")
    if not payee or direction not in people.DIRECTIONS:
        return bad_request("payee and direction (received or sent) are required")
    conn = get_db()
    if not cid or not conn.execute("SELECT 1 FROM categories WHERE id = ?", (cid,)).fetchone():
        return bad_request("Unknown category")
    return jsonify(people.set_choice(conn, payee, direction, cid))
