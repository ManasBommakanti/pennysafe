import json
from datetime import date

from flask import Blueprint, jsonify, request

from db import get_db
from routes.util import bad_request, period_args
from services import analytics
from services import plaid_client
from services.rules import NUMBER_FIELDS, OP_SCORE, STRING_FIELDS

bp = Blueprint("reports", __name__)


@bp.get("/api/meta")
def meta():
    conn = get_db()
    r = conn.execute("SELECT MIN(date) min_date, MAX(date) max_date, COUNT(*) n FROM transactions").fetchone()
    return jsonify({
        "min_date": r["min_date"], "max_date": r["max_date"], "transaction_count": r["n"],
        "today": date.today().isoformat(), "plaid_configured": plaid_client.configured(),
        "rule_fields": {"string": sorted(STRING_FIELDS), "number": sorted(NUMBER_FIELDS), "account": ["account"]},
        "rule_ops": list(OP_SCORE),
    })


@bp.get("/api/summary")
def summary():
    try:
        start, end = period_args(request.args)
    except ValueError as e:
        return bad_request(f"Invalid date range: {e}")
    return jsonify(analytics.summary(get_db(), start, end))


def _monthly(kind):
    months = request.args.get("months", "12")
    if not months.isdigit() or not 2 <= int(months) <= 36:
        return bad_request("months must be a whole number from 2 to 36")
    return jsonify(analytics.monthly_by_category(get_db(), int(months), kind=kind))


@bp.get("/api/spending/monthly")
def spending_monthly():
    return _monthly("expense")


@bp.get("/api/income/monthly")
def income_monthly():
    return _monthly("income")


@bp.get("/api/income")
def income():
    try:
        start, end = period_args(request.args)
    except ValueError as e:
        return bad_request(f"Invalid date range: {e}")
    return jsonify(analytics.income_summary(get_db(), start, end))


@bp.get("/api/merchants")
def merchants():
    start, end = period_args(request.args)
    return jsonify(analytics.merchants(get_db(), start, end, request.args.get("q")))


@bp.get("/api/calendar")
def calendar_month():
    from services.calendar import month_calendar
    month = request.args.get("month") or date.today().strftime("%Y-%m")
    try:
        date.fromisoformat(month + "-01")
    except ValueError:
        return bad_request("month must look like 2026-12")
    raw = request.args.get("accounts")
    ids = None if raw is None else {int(x) for x in raw.split(",") if x.strip().isdigit()}
    return jsonify(month_calendar(get_db(), month, ids))


@bp.get("/api/recurring")
def recurring():
    return jsonify(analytics.recurring(get_db()))


@bp.post("/api/recurring/ignore")
def ignore_recurring():
    conn = get_db()
    payee = (request.get_json(force=True) or {}).get("payee")
    if not isinstance(payee, str) or not payee.strip():
        return bad_request("payee is required")
    row = conn.execute("SELECT value FROM settings WHERE key='recurring_ignored'").fetchone()
    ignored = set(json.loads(row["value"])) if row else set()
    ignored.add(payee)
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('recurring_ignored', ?)", (json.dumps(sorted(ignored)),))
    conn.commit()
    return jsonify({"ignored": sorted(ignored)})


@bp.get("/api/budgets")
def budgets():
    month = request.args.get("month") or date.today().strftime("%Y-%m")
    return jsonify(analytics.budgets(get_db(), month))


@bp.get("/api/networth")
def networth():
    return jsonify(analytics.net_worth(get_db()))
