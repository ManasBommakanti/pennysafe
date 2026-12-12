from datetime import date

from flask import Blueprint, jsonify, request

from db import get_db
from routes.util import bad_request
from services import investments

bp = Blueprint("investments", __name__)


@bp.get("/api/investments")
def summary():
    return jsonify(investments.summary(get_db(), request.args.get("account_id", type=int)))


@bp.put("/api/investments/contributions")
def set_contributions():
    """Override this year's contribution total for an account (e.g. 401(k) YTD from a pay stub)."""
    d = request.get_json(force=True) or {}
    try:
        account_id = int(d["account_id"])
        amount = None if d.get("amount") in (None, "") else float(d["amount"])
    except (KeyError, TypeError, ValueError):
        return bad_request("account_id and a numeric amount are required")
    investments.set_contribution_override(get_db(), account_id, int(d.get("year") or date.today().year), amount)
    return jsonify({"ok": True})
