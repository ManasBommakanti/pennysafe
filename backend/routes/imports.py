import json

from flask import Blueprint, jsonify, request

from db import get_db
from routes.accounts import create_account_row
from routes.util import bad_request
from services import investment_import as inv
from services.importers import ImportErrorMsg, _decode, parse_file
from services.ingest import insert_rows, record_balance
from services.investments import SUBTYPE_LABEL, find_investment_account, insert_investment_rows, replace_holdings

bp = Blueprint("imports", __name__)
MAX_BYTES = 20 * 1024 * 1024


def _read_upload():
    f = request.files.get("file")
    if not f:
        raise ImportErrorMsg("Choose a file to import.")
    data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ImportErrorMsg("That file is larger than 20 MB.")
    return f.filename, data


def _mapping():
    raw = request.form.get("mapping")
    return json.loads(raw) if raw else None


def _match_account(conn, meta):
    if meta.get("mask"):
        r = conn.execute("SELECT id FROM accounts WHERE mask=? ORDER BY id LIMIT 1", (meta["mask"],)).fetchone()
        if r:
            return r["id"]
    return None


def _investment_preview(conn, filename, text, fmt):
    if fmt == "fidelity_positions":
        p = inv.parse_positions(text, filename)
        accounts = p["accounts"]
        sample = [{"account": a["name"], "symbol": h["symbol"] or "", "name": h["name"], "quantity": h["quantity"],
                   "value": h["value"], "asset_class": h["asset_class"]} for a in accounts for h in a["holdings"]][:15]
        label, as_of = "Fidelity positions", p["as_of"]
    else:
        p = inv.parse_activity(text, filename)
        accounts = p["accounts"]
        sample = [{"account": r["account_key"], "date": r["date"], "type": r["type"], "symbol": r["symbol"] or "",
                   "description": r["description"], "amount": r["amount"]} for r in p["rows"]][:15]
        label, as_of = "Fidelity activity history", None
    out = []
    for a in accounts:
        out.append({
            "key": a["key"], "name": a["name"], "mask": inv.mask_of(a["number"]), "subtype": a["subtype"],
            "subtype_label": SUBTYPE_LABEL.get(a["subtype"]), "value": a.get("value"),
            "holdings_count": len(a.get("holdings", [])), "txn_count": a.get("txn_count"),
            "matched_account_id": find_investment_account(conn, a["number"], a["name"]),
        })
    return {"kind": "investment", "format": fmt, "label": label, "as_of": as_of, "accounts": out, "sample": sample,
            "row_count": len(sample) if fmt == "fidelity_positions" else len(p["rows"])}


def _resolve_account(conn, key, account_map, found):
    choice = account_map.get(key) or {}
    if choice.get("account_id"):
        return int(choice["account_id"])
    new = choice.get("new") or {}
    a = found[key]
    return create_account_row(conn, {
        "name": (new.get("name") or a["name"]).strip(), "institution": "Fidelity", "type": "investment",
        "subtype": new.get("subtype") or a["subtype"], "mask": inv.mask_of(a["number"]), "source": "csv",
    })


def _investment_commit(conn, filename, text, fmt):
    account_map = json.loads(request.form.get("account_map") or "{}")
    if fmt == "fidelity_positions":
        p = inv.parse_positions(text, filename)
        found = {a["key"]: a for a in p["accounts"]}
        imp = conn.execute("INSERT INTO imports (filename, format, rows_total) VALUES (?,?,?)",
                           (filename, fmt, sum(len(a["holdings"]) for a in p["accounts"]))).lastrowid
        total = 0
        for key, a in found.items():
            if (account_map.get(key) or {}).get("skip"):
                continue
            acct_id = _resolve_account(conn, key, account_map, found)
            replace_holdings(conn, acct_id, a["holdings"], p["as_of"], a["value"])
            total += len(a["holdings"])
        conn.execute("UPDATE imports SET rows_added=? WHERE id=?", (total, imp))
        conn.commit()
        return {"import_id": imp, "added": total, "skipped": 0, "kind": "positions", "as_of": p["as_of"]}
    p = inv.parse_activity(text, filename)
    found = {a["key"]: a for a in p["accounts"]}
    imp = conn.execute("INSERT INTO imports (filename, format, rows_total) VALUES (?,?,?)",
                       (filename, fmt, len(p["rows"]))).lastrowid
    added = skipped = 0
    by_key = {}
    for r in p["rows"]:
        by_key.setdefault(r["account_key"], []).append(r)
    for key, rows in by_key.items():
        if (account_map.get(key) or {}).get("skip"):
            continue
        acct_id = _resolve_account(conn, key, account_map, found)
        a, s = insert_investment_rows(conn, acct_id, rows, "csv", imp)
        added += a
        skipped += s
    conn.execute("UPDATE imports SET rows_added=?, rows_skipped=? WHERE id=?", (added, skipped, imp))
    conn.commit()
    return {"import_id": imp, "added": added, "skipped": skipped, "kind": "activity"}


@bp.post("/api/import/preview")
def preview():
    conn = get_db()
    try:
        filename, data = _read_upload()
        text = _decode(data)
        fmt = inv.detect(text)
        if fmt:
            return jsonify(_investment_preview(conn, filename, text, fmt))
        parsed = parse_file(filename, data, _mapping())
    except (ImportErrorMsg, ValueError) as e:
        return bad_request(str(e))
    rows = parsed["rows"]
    meta = parsed["meta"]
    inst = meta.get("institution") or ""
    type_label = {"credit": "Credit Card", "checking": "Checking", "savings": "Savings"}.get(meta.get("type"), "Account")
    suggestion = {
        "institution": inst, "type": meta.get("type") or "checking", "mask": meta.get("mask"),
        "name": " ".join(x for x in (inst, type_label, f"…{meta['mask']}" if meta.get("mask") else "") if x),
    }
    return jsonify({
        "format": parsed["format"], "label": parsed["label"], "needs_mapping": parsed["format"] == "generic",
        "headers": parsed["headers"], "preview_grid": parsed["preview_grid"],
        "rows": rows[:15], "row_count": len(rows),
        "date_min": min((r["date"] for r in rows), default=None), "date_max": max((r["date"] for r in rows), default=None),
        "account_suggestion": suggestion, "matched_account_id": _match_account(conn, meta),
        "ending_balance": meta.get("ending_balance"), "ending_balance_date": meta.get("ending_balance_date"),
    })


@bp.post("/api/import/commit")
def commit():
    conn = get_db()
    try:
        filename, data = _read_upload()
        text = _decode(data)
        fmt = inv.detect(text)
        if fmt:
            return jsonify(_investment_commit(conn, filename, text, fmt))
        parsed = parse_file(filename, data, _mapping())
        if parsed["format"] == "generic" and not parsed["rows"]:
            raise ImportErrorMsg("No rows could be read with that column mapping.")
        if request.form.get("account_id"):
            account_id = int(request.form["account_id"])
            if not conn.execute("SELECT 1 FROM accounts WHERE id=?", (account_id,)).fetchone():
                raise ImportErrorMsg("Account not found.")
        else:
            new = json.loads(request.form.get("new_account") or "{}")
            new["source"] = "csv"
            account_id = create_account_row(conn, new)
    except (ImportErrorMsg, ValueError) as e:
        conn.rollback()
        return bad_request(str(e))

    source = "ofx" if parsed["format"] == "ofx" else "csv"
    cur = conn.execute("INSERT INTO imports (account_id, filename, format, rows_total) VALUES (?,?,?,?)",
                       (account_id, filename, parsed["format"], len(parsed["rows"])))
    import_id = cur.lastrowid
    added, skipped = insert_rows(conn, account_id, parsed["rows"], source, import_id)
    conn.execute("UPDATE imports SET rows_added=?, rows_skipped=? WHERE id=?", (added, skipped, import_id))
    meta = parsed["meta"]
    if meta.get("ending_balance") is not None:
        record_balance(conn, account_id, meta["ending_balance"], meta.get("ending_balance_date"))
    conn.commit()
    return jsonify({"import_id": import_id, "account_id": account_id, "added": added, "skipped": skipped,
                    "total": len(parsed["rows"])})


@bp.get("/api/imports")
def list_imports():
    rows = get_db().execute(
        "SELECT i.*, a.name AS account_name FROM imports i LEFT JOIN accounts a ON a.id=i.account_id ORDER BY i.id DESC LIMIT 50"
    ).fetchall()
    return jsonify([dict(r) for r in rows])


@bp.delete("/api/imports/<int:iid>")
def undo_import(iid):
    conn = get_db()
    n = conn.execute("DELETE FROM transactions WHERE import_id=?", (iid,)).rowcount
    n += conn.execute("DELETE FROM investment_transactions WHERE import_id=?", (iid,)).rowcount
    conn.execute("DELETE FROM imports WHERE id=?", (iid,))
    conn.commit()
    return jsonify({"deleted_transactions": n})
