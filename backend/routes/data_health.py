from flask import Blueprint, jsonify, request

from db import get_db
from routes.util import bad_request
from services import data_health

bp = Blueprint("data_health", __name__)


@bp.get("/api/data-health")
def get_report():
    return jsonify(data_health.report(get_db()))


@bp.post("/api/data-health/dismiss")
def dismiss():
    conn = get_db()
    flag_id = str((request.get_json(force=True) or {}).get("id") or "")
    if not flag_id:
        return bad_request("id is required")
    if not data_health.dismiss(conn, flag_id):
        return bad_request("That flag isn't showing any more", 404)
    conn.commit()
    return jsonify(data_health.report(conn))


@bp.post("/api/data-health/restore")
def restore():
    """Bring back every dismissed flag."""
    conn = get_db()
    data_health.restore(conn)
    conn.commit()
    return jsonify(data_health.report(conn))
