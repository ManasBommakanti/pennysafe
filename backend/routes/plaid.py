from flask import Blueprint, jsonify, request

from db import get_db, public
from routes.util import bad_request
from security import encrypt_token
from services import auto_sync, plaid_client
from services.plaid_client import PlaidError

bp = Blueprint("plaid", __name__)


def _items(conn):
    rows = conn.execute(
        "SELECT p.id, p.item_id, p.institution_name, p.institution_id, p.products, p.last_synced_at, p.last_error, p.created_at, "
        "(SELECT COUNT(*) FROM accounts a WHERE a.plaid_item_id=p.item_id) AS account_count FROM plaid_items p ORDER BY p.id"
    ).fetchall()
    return [{**public(r), "needs_reconnect": plaid_client.needs_reconnect(r)} for r in rows]


@bp.get("/api/plaid/status")
def status():
    from config import PLAID_ENV
    conn = get_db()
    return jsonify({"configured": plaid_client.configured(), "env": PLAID_ENV, "items": _items(conn),
                    "auto_sync": auto_sync.status(conn)})


@bp.put("/api/plaid/auto-sync")
def set_auto_sync():
    from zoneinfo import ZoneInfo
    conn = get_db()
    d = request.get_json(silent=True) or {}
    if "enabled" in d:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('auto_sync', ?)", ("1" if d["enabled"] else "0",))
    if d.get("timezone"):
        try:
            ZoneInfo(d["timezone"])
        except Exception:
            return bad_request("Unknown timezone")
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('auto_sync_timezone', ?)", (d["timezone"],))
    conn.commit()
    return jsonify(auto_sync.status(conn))


@bp.post("/api/plaid/link-token")
def link_token():
    conn = get_db()
    d = request.get_json(silent=True) or {}
    access_token = None
    if d.get("item_id"):
        row = conn.execute("SELECT access_token FROM plaid_items WHERE id=?", (d["item_id"],)).fetchone()
        if not row:
            return bad_request("Connection not found", 404)
    try:
        access_token = plaid_client.token_of(row) if d.get("item_id") else None
        return jsonify({"link_token": plaid_client.create_link_token(access_token, d.get("kind") or "banking")})
    except PlaidError as e:
        return bad_request(str(e))


@bp.post("/api/plaid/exchange")
def exchange():
    conn = get_db()
    d = request.get_json(force=True) or {}
    inst = d.get("institution") or {}
    if inst.get("institution_id") and conn.execute(
            "SELECT 1 FROM plaid_items WHERE institution_id=?", (inst["institution_id"],)).fetchone():
        return bad_request(f"{inst.get('name', 'This bank')} is already connected. Use Reconnect instead of linking it "
                           "again; each new link uses one of your 10 free Plaid Trial slots.")
    try:
        access_token, item_id = plaid_client.exchange_public_token(d["public_token"])
        products = "investments" if d.get("kind") == "investments" else "transactions"
        cur = conn.execute("INSERT INTO plaid_items (item_id, access_token, institution_name, institution_id, products) "
                           "VALUES (?,?,?,?,?)", (item_id, encrypt_token(access_token), inst.get("name"), inst.get("institution_id"), products))
        conn.commit()
        item = conn.execute("SELECT * FROM plaid_items WHERE id=?", (cur.lastrowid,)).fetchone()
        result = plaid_client.sync_item(conn, item)
    except (PlaidError, KeyError) as e:
        conn.commit()
        return bad_request(str(e))
    return jsonify({"ok": True, **result})


@bp.post("/api/plaid/sync")
def sync():
    """Start a refresh-then-sync in the background: of every connection, or with item_id only that one.
    item_id with reconnected: sync it right away (Plaid just fetched fresh data) and return the result."""
    d = request.get_json(silent=True) or {}
    try:
        if d.get("item_id") and d.get("reconnected"):
            return jsonify({"results": auto_sync.run_sync(get_db(), d["item_id"], True)})
        if d.get("item_id"):
            refused = auto_sync.refusal(get_db(), d["item_id"])
            if refused is not None:
                return jsonify({"results": refused})
            auto_sync.start_full_sync([d["item_id"]])
        else:
            auto_sync.start_full_sync()
    except auto_sync.SyncBusy as e:
        return bad_request(str(e), 409)
    return jsonify({"started": True}), 202


@bp.get("/api/plaid/sync-status")
def sync_status():
    return jsonify(auto_sync.job_status())


@bp.delete("/api/plaid/items/<int:pid>")
def remove_item(pid):
    conn = get_db()
    item = conn.execute("SELECT * FROM plaid_items WHERE id=?", (pid,)).fetchone()
    if not item:
        return bad_request("Connection not found", 404)
    warning = None
    try:
        plaid_client._post("/item/remove", {"access_token": plaid_client.token_of(item)})
    except PlaidError as e:
        # Still forget it locally, but say so: the connection may stay active at Plaid.
        warning = f"Removed here, but Plaid didn't confirm the disconnect ({e}). You can also revoke access from your bank's website."
    # Keep the accounts and their history; they just stop syncing.
    conn.execute("UPDATE accounts SET source='manual', plaid_item_id=NULL WHERE plaid_item_id=?", (item["item_id"],))
    conn.execute("DELETE FROM plaid_items WHERE id=?", (pid,))
    conn.commit()
    return jsonify({"deleted": pid, "warning": warning})
