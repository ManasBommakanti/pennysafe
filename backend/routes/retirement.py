from flask import Blueprint, jsonify, request

from db import get_db
from routes.util import bad_request
from services import retirement

bp = Blueprint("retirement", __name__)


@bp.get("/api/retirement")
def summary():
    return jsonify(retirement.summary(get_db()))


@bp.put("/api/retirement/plan")
def save_plan():
    """Change some plan inputs; a field set to null goes back to its default."""
    try:
        plan = retirement.save_plan(get_db(), request.get_json(force=True))
    except ValueError as e:
        return bad_request(str(e))
    return jsonify(plan)


@bp.delete("/api/retirement/plan")
def reset_plan():
    retirement.reset_plan(get_db())
    return jsonify({"ok": True})
