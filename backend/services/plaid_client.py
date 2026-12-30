"""Minimal Plaid client using the REST API directly.

Free option: Plaid's Trial plan (dashboard.plaid.com/signup) gives real
production data for up to 10 bank logins, including banks that use
OAuth, at no cost. Put PLAID_CLIENT_ID / PLAID_SECRET in .env.
Note: each new bank login uses one of the 10 slots forever (removing it does
not free the slot), so the app refuses to link the same institution twice.
"""
from datetime import date, timedelta

import requests

import config
from services.ingest import insert_rows, record_balance
from services.pipeline import recategorize_all
from services.tags import carry_over as carry_over_tags

HOSTS = {
    "sandbox": "https://sandbox.plaid.com",
    "production": "https://production.plaid.com",
}


class PlaidError(Exception):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


# Errors that only the user can fix, by signing in again through Link update mode (Reconnect). Until they do,
# refreshing or syncing just fails again, so we leave those connections alone.
RECONNECT_CODES = {
    "ITEM_LOGIN_REQUIRED", "INVALID_CREDENTIALS", "INVALID_MFA", "INSUFFICIENT_CREDENTIALS", "INVALID_UPDATED_USERNAME",
    "ITEM_LOCKED", "USER_SETUP_REQUIRED", "ACCESS_NOT_GRANTED", "NO_ACCOUNTS", "USER_PERMISSION_REVOKED",
}


def needs_reconnect(item):
    """True if the connection's last error (stored as "CODE message") means the user has to reconnect."""
    err = item["last_error"] or ""
    return err.split(" ", 1)[0] in RECONNECT_CODES


def token_of(item):
    """The item's access token, decrypted (they are stored encrypted; see security.py)."""
    from security import TokenKeyError, decrypt_token
    try:
        return decrypt_token(item["access_token"])
    except TokenKeyError as e:
        raise PlaidError(str(e), "TOKEN_KEY_MISSING")


def configured():
    return bool(config.PLAID_CLIENT_ID and config.PLAID_SECRET)


def _post(path, body):
    if not configured():
        raise PlaidError("Plaid keys are not set. Add PLAID_CLIENT_ID and PLAID_SECRET to .env.")
    url = HOSTS.get(config.PLAID_ENV, HOSTS["production"]) + path
    # Keys go in headers so the body can be logged while debugging without exposing the secret.
    headers = {"PLAID-CLIENT-ID": config.PLAID_CLIENT_ID, "PLAID-SECRET": config.PLAID_SECRET}
    try:
        resp = requests.post(url, json=body, headers=headers, timeout=60)
    except requests.RequestException as e:
        raise PlaidError(f"Couldn't reach Plaid ({type(e).__name__}). Check your internet connection and try again.",
                         "NETWORK_ERROR") from None
    try:
        data = resp.json()
    except ValueError:  # an outage page or proxy error instead of Plaid's JSON
        raise PlaidError(f"Plaid sent an unexpected reply (HTTP {resp.status_code}). Try again in a few minutes.",
                         "BAD_RESPONSE") from None
    if resp.status_code != 200:
        raise PlaidError(data.get("error_message") or data.get("display_message") or "Plaid request failed",
                         data.get("error_code"))
    return data


def create_link_token(access_token=None, kind="banking"):
    body = {
        "client_name": "Personal Finance",
        "user": {"client_user_id": "local-user"},
        "country_codes": ["US"],
        "language": "en",
    }
    if access_token:  # update mode: re-authenticate an existing login
        body["access_token"] = access_token
    elif kind == "investments":
        body["products"] = ["investments"]
    else:
        body["products"] = ["transactions"]
        body["transactions"] = {"days_requested": 730}
    return _post("/link/token/create", body)["link_token"]


def exchange_public_token(public_token):
    data = _post("/item/public_token/exchange", {"public_token": public_token})
    return data["access_token"], data["item_id"]


ACCOUNT_TYPES = {"depository": "checking", "credit": "credit", "investment": "investment", "brokerage": "investment"}
PLAID_SUBTYPES = {
    "401k": "401k", "403b": "401k", "457b": "401k", "401a": "401k", "roth 401k": "roth_401k", "roth": "roth_ira",
    "ira": "traditional_ira", "sep ira": "traditional_ira", "simple ira": "traditional_ira", "rollover ira": "traditional_ira",
    "hsa": "hsa", "brokerage": "brokerage", "non-taxable brokerage account": "brokerage",
}


def _account_type(acct):
    sub = (acct.get("subtype") or "").lower()
    if acct.get("type") in ("investment", "brokerage"):
        return "investment"
    if sub in ("savings", "money market", "hsa"):
        return "savings"
    if sub == "cd":
        return "cd"
    return ACCOUNT_TYPES.get(acct.get("type"), "other")


def _signed_balance(acct):
    cur = (acct.get("balances") or {}).get("current")
    if cur is None:
        return None
    # Plaid reports credit balances as a positive amount owed; we store debt as negative.
    return -cur if acct.get("type") in ("credit", "loan") else cur


def _matching_unlinked_account(conn, mask, typ, subtype):
    """An account not yet on Plaid with the same last four digits and type, if exactly one exists."""
    if not mask:
        return None
    rows = conn.execute(
        "SELECT id, subtype FROM accounts WHERE plaid_account_id IS NULL AND mask=? AND type=?", (mask, typ)).fetchall()
    rows = [r for r in rows if not (subtype and r["subtype"] and r["subtype"] != subtype)]
    return rows[0] if len(rows) == 1 else None


def upsert_accounts(conn, item_id, institution_name, access_token):
    data = _post("/accounts/get", {"access_token": access_token})
    mapping = {}
    for a in data["accounts"]:
        row = conn.execute("SELECT id FROM accounts WHERE plaid_account_id=?", (a["account_id"],)).fetchone()
        typ = _account_type(a)
        subtype = PLAID_SUBTYPES.get((a.get("subtype") or "").lower(), "other") if typ == "investment" else None
        if not row:
            row = _matching_unlinked_account(conn, a.get("mask"), typ, subtype)
            if row:
                # Same account already imported from files: link it so its history isn't duplicated.
                conn.execute("UPDATE accounts SET source='plaid', plaid_item_id=?, plaid_account_id=? WHERE id=?",
                             (item_id, a["account_id"], row["id"]))
        if row:
            acct_id = row["id"]
        else:
            name = a.get("official_name") or a.get("name") or "Account"
            cur = conn.execute(
                "INSERT INTO accounts (name, institution, type, subtype, mask, source, plaid_item_id, plaid_account_id, credit_limit) "
                "VALUES (?,?,?,?,?, 'plaid', ?, ?, ?)",
                (name, institution_name or "", typ, subtype, a.get("mask"), item_id, a["account_id"],
                 (a.get("balances") or {}).get("limit")),
            )
            acct_id = cur.lastrowid
        bal = _signed_balance(a)
        if bal is not None and _account_type(a) != "investment":
            record_balance(conn, acct_id, bal, date.today().isoformat())
        mapping[a["account_id"]] = acct_id
    return mapping


def _row_from_plaid(t):
    pfc = (t.get("personal_finance_category") or {}).get("detailed")
    return {
        "date": t.get("date"),
        "amount": -float(t["amount"]),  # Plaid: positive = money out
        "description": t.get("original_description") or t.get("name") or "",
        "merchant": t.get("merchant_name"),
        "bank_category": pfc,
        "external_id": t["transaction_id"],
        "pending": t.get("pending"),
    }


PLAID_SECURITY_CLASS = {"equity": "stock", "etf": "etf", "mutual fund": "mutual_fund", "cash": "cash",
                        "fixed income": "bond", "derivative": "other", "cryptocurrency": "other"}
PLAID_INV_TYPES = {
    ("buy", None): "buy", ("sell", None): "sell", ("fee", None): "fee",
    ("cash", "dividend"): "dividend", ("cash", "qualified dividend"): "dividend", ("cash", "non-qualified dividend"): "dividend",
    ("cash", "long-term capital gain"): "dividend", ("cash", "short-term capital gain"): "dividend",
    ("cash", "interest"): "interest", ("cash", "contribution"): "contribution", ("cash", "deposit"): "contribution",
    ("cash", "withdrawal"): "withdrawal", ("cash", "distribution"): "withdrawal",
    ("buy", "dividend reinvestment"): "reinvest", ("buy", "contribution"): "contribution",
    ("transfer", "contribution"): "contribution", ("transfer", "deposit"): "contribution",
    ("transfer", "withdrawal"): "withdrawal",
}


def _sec_row(sec):
    from services.investment_import import security_key
    cls = PLAID_SECURITY_CLASS.get((sec.get("type") or "").lower(), "other")
    if sec.get("is_cash_equivalent"):
        cls = "cash"
    key = security_key(sec.get("ticker_symbol"), sec.get("name"))
    return {"key": key, "symbol": sec.get("ticker_symbol"), "name": sec.get("name") or sec.get("ticker_symbol") or "",
            "asset_class": cls, "plaid_security_id": sec["security_id"], "price": sec.get("close_price")}


# Plaid loads investment history in the background after Link (only ~30 days are there at first) and tells us by a
# webhook we can't receive. So keep asking for the full window until a sync has run this many days after linking.
HISTORY_SETTLE_DAYS = 7


def _inv_start(item):
    """First date to ask /investments/transactions/get for."""
    linked = date.fromisoformat((item.get("created_at") or date.today().isoformat())[:10])
    synced = item.get("inv_synced_through")
    if not synced or date.fromisoformat(synced) < linked + timedelta(days=HISTORY_SETTLE_DAYS):
        return (linked - timedelta(days=730)).isoformat()  # Plaid keeps up to 2 years before linking
    return (date.fromisoformat(synced) - timedelta(days=10)).isoformat()


def sync_investments(conn, item):
    """Holdings (current snapshot) plus investment transactions for one Plaid item."""
    access_token = item["access_token"]
    acct_map = upsert_accounts(conn, item["item_id"], item["institution_name"], access_token)
    data = _post("/investments/holdings/get", {"access_token": access_token})
    secs = {s["security_id"]: _sec_row(s) for s in data.get("securities", [])}
    today = date.today().isoformat()
    by_acct = {}
    for h in data.get("holdings", []):
        sec = secs.get(h["security_id"], {"key": h["security_id"], "name": "Unknown", "asset_class": "other"})
        by_acct.setdefault(h["account_id"], []).append({
            **sec, "quantity": h.get("quantity"), "price": h.get("institution_price"),
            "value": h.get("institution_value") or 0, "cost_basis": h.get("cost_basis"),
        })
    from services.investments import insert_investment_rows, replace_holdings
    for a in data.get("accounts", []):
        acct_id = acct_map.get(a["account_id"])
        if not acct_id:
            continue
        total = (a.get("balances") or {}).get("current")
        if not by_acct.get(a["account_id"]) and total:
            # Plaid sometimes sends a balance before any positions; keep the ones we already have.
            record_balance(conn, acct_id, round(total, 2), today)
            continue
        replace_holdings(conn, acct_id, by_acct.get(a["account_id"], []), today, total)

    start = _inv_start(item)
    offset, added = 0, 0
    while True:
        try:
            page = _post("/investments/transactions/get", {"access_token": access_token, "start_date": start,
                                                          "end_date": today, "options": {"count": 500, "offset": offset}})
        except PlaidError as e:
            if e.code != "PRODUCT_NOT_READY":
                raise
            # Plaid is still loading the history. Keep the holdings, leave inv_synced_through alone, try next sync.
            conn.execute("UPDATE plaid_items SET last_synced_at=datetime('now'), last_error=NULL WHERE id=?", (item["id"],))
            conn.commit()
            return {"added": added, "modified": 0, "removed": 0, "holdings_accounts": len(data.get("accounts", [])),
                    "history_pending": True}
        for s in page.get("securities", []):
            secs.setdefault(s["security_id"], _sec_row(s))
        rows_by_acct = {}
        for t in page.get("investment_transactions", []):
            sec = secs.get(t.get("security_id")) or {}
            typ = PLAID_INV_TYPES.get(((t.get("type") or "").lower(), (t.get("subtype") or "").lower())) \
                or PLAID_INV_TYPES.get(((t.get("type") or "").lower(), None), "other")
            if sec.get("asset_class") == "cash" and typ in ("buy", "sell", "reinvest"):
                typ = "sweep"
            if "realizedgainloss" in (t.get("name") or "").lower():
                typ = "other"  # some 401(k) gain/loss entries arrive as cash deposits/withdrawals; they're neither
            rows_by_acct.setdefault(t["account_id"], []).append({
                "date": t["date"], "type": typ, "contribution_year": int(t["date"][:4]) if typ == "contribution" else None,
                "symbol": sec.get("symbol"), "security_name": sec.get("name"), "security_key": sec.get("key"),
                "asset_class": sec.get("asset_class"), "plaid_security_id": t.get("security_id"),
                "quantity": t.get("quantity"), "price": t.get("price"),
                "amount": -float(t.get("amount") or 0),  # Plaid: positive = cash out of the account
                "fees": t.get("fees"), "description": t.get("name") or "", "external_id": t["investment_transaction_id"],
            })
        for plaid_acct, rows in rows_by_acct.items():
            if acct_map.get(plaid_acct):
                a, _ = insert_investment_rows(conn, acct_map[plaid_acct], rows, "plaid")
                added += a
        offset += len(page.get("investment_transactions", []))
        if offset >= page.get("total_investment_transactions", 0) or not page.get("investment_transactions"):
            break
    conn.execute("UPDATE plaid_items SET inv_synced_through=?, last_synced_at=datetime('now'), last_error=NULL WHERE id=?",
                 (today, item["id"]))
    conn.commit()
    return {"added": added, "modified": 0, "removed": 0, "holdings_accounts": len(data.get("accounts", []))}


def sync_item(conn, item):
    """Sync one Plaid item: bank transactions and/or investments, depending on its products."""
    item = {**dict(item), "access_token": token_of(item)}
    products = item.get("products") or "transactions"
    if "investments" in products:
        return sync_investments(conn, item)
    return sync_transactions(conn, item)


def sync_transactions(conn, item):
    """Pull new/changed/removed transactions for one Plaid item using /transactions/sync."""
    access_token, cursor = item["access_token"], item["cursor"]
    acct_map = upsert_accounts(conn, item["item_id"], item["institution_name"], access_token)
    added = modified = removed = 0
    modified_ids = []
    while True:
        body = {"access_token": access_token, "count": 500, "options": {"include_original_description": True}}
        if cursor:
            body["cursor"] = cursor
        data = _post("/transactions/sync", body)

        for t in data.get("added", []):
            acct_id = acct_map.get(t["account_id"])
            if not acct_id:
                continue
            row = _row_from_plaid(t)
            # A posted transaction replacing a pending one keeps your edits.
            prev = None
            if t.get("pending_transaction_id"):
                prev = conn.execute(
                    "SELECT * FROM transactions WHERE account_id=? AND external_id=?",
                    (acct_id, t["pending_transaction_id"]),
                ).fetchone()
            a, _ = insert_rows(conn, acct_id, [row], "plaid")
            added += a
            if prev and a:
                conn.execute(
                    "UPDATE transactions SET category_id=CASE WHEN ? THEN ? ELSE category_id END, "
                    "category_locked=?, payee=CASE WHEN ? THEN ? ELSE payee END, payee_locked=?, notes=?, excluded=? "
                    "WHERE account_id=? AND external_id=?",
                    (prev["category_locked"], prev["category_id"], prev["category_locked"],
                     prev["payee_locked"], prev["payee"], prev["payee_locked"], prev["notes"], prev["excluded"],
                     acct_id, t["transaction_id"]),
                )
                posted = conn.execute("SELECT id FROM transactions WHERE account_id=? AND external_id=?",
                                      (acct_id, t["transaction_id"])).fetchone()
                if posted:
                    carry_over_tags(conn, prev["id"], posted["id"])
                conn.execute("DELETE FROM transactions WHERE id=?", (prev["id"],))

        for t in data.get("modified", []):
            acct_id = acct_map.get(t["account_id"])
            row = _row_from_plaid(t)
            cur = conn.execute(
                "UPDATE transactions SET date=?, amount=?, imported_payee=?, merchant_hint=?, bank_category=?, pending=? "
                "WHERE account_id=? AND external_id=?",
                (row["date"], row["amount"], row["description"], row["merchant"], row["bank_category"],
                 1 if row["pending"] else 0, acct_id, row["external_id"]),
            )
            modified += cur.rowcount
            modified_ids.append(row["external_id"])

        for t in data.get("removed", []):
            cur = conn.execute(
                "DELETE FROM transactions WHERE source='plaid' AND external_id=?", (t["transaction_id"],))
            removed += cur.rowcount

        cursor = data.get("next_cursor")
        if not data.get("has_more"):
            break

    for i in range(0, len(modified_ids), 500):
        chunk = modified_ids[i:i + 500]
        recategorize_all(conn, f"source='plaid' AND external_id IN ({','.join('?' * len(chunk))})", tuple(chunk))
    conn.execute(
        "UPDATE plaid_items SET cursor=?, last_synced_at=datetime('now'), last_error=NULL WHERE id=?",
        (cursor, item["id"]),
    )
    conn.commit()
    return {"added": added, "modified": modified, "removed": removed}
