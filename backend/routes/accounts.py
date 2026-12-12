from datetime import date

from flask import Blueprint, jsonify, request

from db import get_db, public
from routes.util import bad_request
from services.analytics import with_liquid
from services.ingest import record_balance

bp = Blueprint("accounts", __name__)

TYPES = {"checking", "savings", "credit", "cd", "investment", "other"}
SUBTYPES = {"brokerage", "roth_ira", "traditional_ira", "401k", "roth_401k", "hsa", "other"}


@bp.get("/api/accounts")
def list_accounts():
    conn = get_db()
    rows = conn.execute(
        "SELECT a.*, (SELECT COUNT(*) FROM transactions t WHERE t.account_id=a.id AND t.parent_id IS NULL) AS txn_count, "
        "(SELECT MIN(date) FROM transactions t WHERE t.account_id=a.id) AS first_date, "
        "(SELECT MAX(date) FROM transactions t WHERE t.account_id=a.id) AS last_date, "
        "(SELECT COUNT(*) FROM holdings h WHERE h.account_id=a.id) AS holdings_count, "
        "(SELECT COUNT(*) FROM investment_transactions i WHERE i.account_id=a.id) AS inv_txn_count "
        "FROM accounts a ORDER BY a.institution, a.type, a.name").fetchall()
    return jsonify([with_liquid(public(r)) for r in rows])


def create_account_row(conn, d):
    name = (d.get("name") or "").strip()
    if not name:
        raise ValueError("Account name is required")
    typ = d.get("type") or "checking"
    if typ not in TYPES:
        raise ValueError("Unknown account type")
    subtype = d.get("subtype") if typ == "investment" else None
    if subtype and subtype not in SUBTYPES:
        raise ValueError("Unknown investment account type")
    cur = conn.execute("INSERT INTO accounts (name, institution, type, subtype, mask, source, credit_limit) VALUES (?,?,?,?,?,?,?)",
                       (name, d.get("institution") or "", typ, subtype or ("brokerage" if typ == "investment" else None),
                        d.get("mask") or None, d.get("source") or "manual", d.get("credit_limit")))
    acct_id = cur.lastrowid
    if d.get("balance") not in (None, ""):
        bal = float(d["balance"])
        if typ == "credit" and bal > 0:
            bal = -bal  # you typed what you owe
        record_balance(conn, acct_id, bal, d.get("balance_date") or date.today().isoformat())
    return acct_id


@bp.post("/api/accounts")
def create_account():
    conn = get_db()
    try:
        acct_id = create_account_row(conn, request.get_json(force=True) or {})
    except ValueError as e:
        return bad_request(str(e))
    conn.commit()
    return jsonify(public(conn.execute("SELECT * FROM accounts WHERE id=?", (acct_id,)).fetchone())), 201


@bp.patch("/api/accounts/<int:aid>")
def update_account(aid):
    conn = get_db()
    d = request.get_json(force=True) or {}
    sets, params = [], []
    if "subtype" in d and d["subtype"] not in SUBTYPES:
        return bad_request("Unknown investment account type")
    if "liquid" in d:
        # true / false from the checkbox; null goes back to the automatic choice.
        if d["liquid"] not in (True, False, None):
            return bad_request("liquid must be true, false or null")
        d["liquid"] = None if d["liquid"] is None else int(d["liquid"])
    for f in ("name", "institution", "type", "subtype", "mask", "hidden", "credit_limit", "liquid"):
        if f in d:
            if f == "type" and d[f] not in TYPES:
                return bad_request("Unknown account type")
            sets.append(f"{f}=?"); params.append(d[f])
    if sets:
        conn.execute(f"UPDATE accounts SET {', '.join(sets)} WHERE id=?", (*params, aid))
        conn.commit()
    row = conn.execute("SELECT * FROM accounts WHERE id=?", (aid,)).fetchone()
    if not row:
        return bad_request("Account not found", 404)
    return jsonify(with_liquid(public(row)))


@bp.post("/api/accounts/<int:aid>/balance")
def set_balance(aid):
    conn = get_db()
    acct = conn.execute("SELECT * FROM accounts WHERE id=?", (aid,)).fetchone()
    if not acct:
        return bad_request("Account not found", 404)
    d = request.get_json(force=True) or {}
    try:
        bal = float(d["balance"])
    except (KeyError, TypeError, ValueError):
        return bad_request("balance is required")
    if acct["type"] == "credit":
        bal = -bal  # entered as amount owed; a negative amount means you overpaid
    record_balance(conn, aid, bal, d.get("date") or date.today().isoformat())
    conn.commit()
    return jsonify(public(conn.execute("SELECT * FROM accounts WHERE id=?", (aid,)).fetchone()))


@bp.delete("/api/accounts/<int:aid>")
def delete_account(aid):
    conn = get_db()
    conn.execute("DELETE FROM accounts WHERE id=?", (aid,))
    conn.commit()
    return jsonify({"deleted": aid})
