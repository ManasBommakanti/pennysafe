"""Store investment data (from imported files or Plaid) and report on it."""
import hashlib
import json
from collections import Counter, defaultdict
from datetime import date, timedelta

from services.analytics import add_months, month_range, month_start
from services.ingest import record_balance
from services.investment_import import limits_for

SUBTYPE_LABEL = {
    "brokerage": "Brokerage", "roth_ira": "Roth IRA", "traditional_ira": "Traditional IRA",
    "401k": "401(k)", "roth_401k": "Roth 401(k)", "hsa": "HSA", "other": "Investment",
}


def upsert_security(conn, key, symbol, name, asset_class, price=None, as_of=None, plaid_id=None):
    row = None
    if plaid_id:
        row = conn.execute("SELECT id FROM securities WHERE plaid_security_id=?", (plaid_id,)).fetchone()
    if not row:
        row = conn.execute("SELECT id FROM securities WHERE key=?", (key,)).fetchone()
    if row:
        conn.execute(
            "UPDATE securities SET symbol=COALESCE(?, symbol), name=CASE WHEN ?!='' THEN ? ELSE name END, "
            "asset_class=?, price=COALESCE(?, price), price_as_of=COALESCE(?, price_as_of), "
            "plaid_security_id=COALESCE(plaid_security_id, ?) WHERE id=?",
            (symbol, name or "", name or "", asset_class, price, as_of if price is not None else None, plaid_id, row["id"]))
        return row["id"]
    return conn.execute(
        "INSERT INTO securities (key, symbol, name, asset_class, price, price_as_of, plaid_security_id) VALUES (?,?,?,?,?,?,?)",
        (key, symbol, name or symbol or key, asset_class, price, as_of if price is not None else None, plaid_id)).lastrowid


def replace_holdings(conn, account_id, holdings, as_of, total_value=None):
    """Replace an account's holdings with a fresh snapshot and record its value."""
    conn.execute("DELETE FROM holdings WHERE account_id=?", (account_id,))
    total = 0.0
    merged = {}
    for h in holdings:
        sid = upsert_security(conn, h["key"], h.get("symbol"), h.get("name"), h.get("asset_class", "other"),
                              h.get("price"), as_of, h.get("plaid_security_id"))
        m = merged.setdefault(sid, {"quantity": 0.0, "value": 0.0, "cost": 0.0, "cost_known": True, "price": h.get("price")})
        m["quantity"] += h.get("quantity") or 0
        m["value"] += h.get("value") or 0
        if h.get("cost_basis") is None:
            m["cost_known"] = False
        else:
            m["cost"] += h["cost_basis"]
        total += h.get("value") or 0
    for sid, m in merged.items():
        conn.execute(
            "INSERT INTO holdings (account_id, security_id, quantity, price, value, cost_basis, as_of) VALUES (?,?,?,?,?,?,?)",
            (account_id, sid, m["quantity"] or None, m["price"], round(m["value"], 2),
             round(m["cost"], 2) if m["cost_known"] else None, as_of))
    record_balance(conn, account_id, round(total_value if total_value is not None else total, 2), as_of)


def _same_activity_from_other_source(conn, account_id, source, r, sid, claimed):
    """A row imported another way (CSV vs Plaid) within 3 days with the same amount, security and quantity."""
    d = date.fromisoformat(r["date"])
    rows = conn.execute(
        "SELECT id, security_id, quantity FROM investment_transactions WHERE account_id=? AND source != ? "
        "AND abs(amount - ?) < 0.005 AND date BETWEEN ? AND ?",
        (account_id, source, round(r.get("amount") or 0, 2),
         (d - timedelta(days=3)).isoformat(), (d + timedelta(days=3)).isoformat())).fetchall()
    for row in rows:
        if row["id"] in claimed or (sid and row["security_id"] and row["security_id"] != sid):
            continue
        q = r.get("quantity")
        if q is not None and row["quantity"] is not None and abs(abs(q) - abs(row["quantity"])) > 0.0001:
            continue
        return row["id"]
    return None


def insert_investment_rows(conn, account_id, rows, source="csv", import_id=None):
    added = skipped = 0
    seen = Counter()
    claimed = set()
    for r in rows:
        sid = None
        if r.get("symbol") or r.get("security_name"):
            from services.investment_import import classify_security, security_key
            key = r.get("security_key") or security_key(r.get("symbol"), r.get("security_name"))
            sid = upsert_security(conn, key, r.get("symbol"), r.get("security_name") or r.get("symbol"),
                                  r.get("asset_class") or classify_security(r.get("symbol"), r.get("security_name")),
                                  plaid_id=r.get("plaid_security_id"))
        ext = r.get("external_id")
        h = None
        if not ext:
            k = (r["date"], r["type"], r.get("symbol"), round(r.get("amount") or 0, 2), r.get("quantity"), r.get("description"))
            occ = seen[k]
            seen[k] += 1
            h = hashlib.sha1(f"{account_id}|{k}|{occ}".encode()).hexdigest()
        exists = conn.execute(
            "SELECT 1 FROM investment_transactions WHERE account_id=? AND (external_id=? OR import_hash=?)",
            (account_id, ext, h)).fetchone()
        if not exists:
            exists = _same_activity_from_other_source(conn, account_id, source, r, sid, claimed)
            if exists:
                claimed.add(exists)
        if exists:
            skipped += 1
            continue
        cur = conn.execute(
            "INSERT INTO investment_transactions (account_id, date, type, contribution_year, security_id, quantity, price, "
            "amount, fees, description, source, external_id, import_hash, import_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (account_id, r["date"], r["type"], r.get("contribution_year"), sid, r.get("quantity"), r.get("price"),
             round(r.get("amount") or 0, 2), r.get("fees"), r.get("description") or "", source, ext, h, import_id))
        claimed.add(cur.lastrowid)
        added += 1
    return added, skipped


def find_investment_account(conn, number, name):
    from services.investment_import import mask_of
    mask = mask_of(number)
    if mask:
        r = conn.execute("SELECT id FROM accounts WHERE type='investment' AND mask=? ORDER BY id LIMIT 1", (mask,)).fetchone()
        if r:
            return r["id"]
    r = conn.execute("SELECT id FROM accounts WHERE type='investment' AND name=? COLLATE NOCASE LIMIT 1", (name,)).fetchone()
    return r["id"] if r else None


# ---------------------------------------------------------------- reporting

def _month_end_value(conn, account_id, d):
    r = conn.execute("SELECT balance FROM balance_snapshots WHERE account_id=? AND date<=? ORDER BY date DESC LIMIT 1",
                     (account_id, d)).fetchone()
    return r["balance"] if r else None


FUND_COLORS = 8


def _fund_slots(conn):
    """Color slot per fund: the largest FUND_COLORS funds across all accounts, so a fund keeps its color whatever the
    account filter. Smaller funds get none (grey)."""
    rows = conn.execute(
        "SELECT h.security_id FROM holdings h JOIN accounts a ON a.id=h.account_id WHERE a.type='investment' AND a.hidden=0 "
        "GROUP BY h.security_id ORDER BY SUM(h.value) DESC, h.security_id LIMIT ?", (FUND_COLORS,)).fetchall()
    return {r["security_id"]: i for i, r in enumerate(rows)}


def summary(conn, account_id=None):
    """Everything on the Investments page; with account_id, only that account's numbers."""
    today = date.today()
    year = today.year
    all_accts = [dict(r) for r in conn.execute("SELECT * FROM accounts WHERE type='investment' AND hidden=0 ORDER BY name")]
    accts = [a for a in all_accts if account_id is None or a["id"] == account_id]
    # SQL filter for the queries below that join accounts as "a".
    only, only_args = ("AND a.id=?", (account_id,)) if account_id is not None else ("", ())
    holdings = [dict(r) for r in conn.execute(
        "SELECT h.*, s.symbol, s.name, s.asset_class, s.key, a.name AS account_name FROM holdings h "
        "JOIN securities s ON s.id=h.security_id JOIN accounts a ON a.id=h.account_id "
        f"WHERE a.type='investment' AND a.hidden=0 {only}", only_args)]
    by_acct = defaultdict(list)
    for h in holdings:
        by_acct[h["account_id"]].append(h)

    limits = limits_for(year)
    contrib = defaultdict(float)
    for r in conn.execute(
            "SELECT account_id, SUM(amount) amt FROM investment_transactions WHERE type='contribution' "
            "AND COALESCE(contribution_year, CAST(substr(date,1,4) AS INTEGER))=? GROUP BY account_id", (year,)):
        contrib[r["account_id"]] = r["amt"]
    overrides = {}
    for r in conn.execute("SELECT key, value FROM settings WHERE key LIKE ?", (f"contrib:{year}:%",)):
        overrides[int(r["key"].split(":")[2])] = float(r["value"])

    total_value = 0.0
    out_accts = []
    for a in accts:
        hs = by_acct.get(a["id"], [])
        value = a["current_balance"] or 0.0
        cost_known = [h for h in hs if h["cost_basis"] is not None]
        cost = sum(h["cost_basis"] for h in cost_known)
        known_value = sum(h["value"] for h in cost_known)
        sub = a["subtype"] or "other"
        limit_kind = "ira" if sub in ("roth_ira", "traditional_ira") else "401k" if sub in ("401k", "roth_401k") else None
        c = overrides.get(a["id"], contrib.get(a["id"], 0.0))
        # 401(k) "Contributions" rows usually include the employer match, so without your own
        # pay-stub number we can only compare against the combined (you + employer) limit.
        if limit_kind == "401k" and a["id"] not in overrides:
            limit_kind = "401k_total"
        prev_month_end = (month_start(today) - timedelta(days=1)).isoformat()
        prev = _month_end_value(conn, a["id"], prev_month_end)
        out_accts.append({
            "id": a["id"], "name": a["name"], "institution": a["institution"], "subtype": sub,
            "subtype_label": SUBTYPE_LABEL.get(sub, "Investment"), "mask": a["mask"], "source": a["source"],
            "value": round(value, 2), "cost_basis": round(cost, 2) if cost_known else None,
            "gain": round(known_value - cost, 2) if cost_known else None,
            "holdings_count": len(hs), "updated": a["balance_updated_at"],
            "prev_month_value": prev,
            "contributions_ytd": round(c, 2), "contribution_override": a["id"] in overrides,
            "limit_kind": limit_kind, "limit": limits.get(limit_kind) if limit_kind else None,
        })
        total_value += value

    # Allocation by asset class and top holdings (merged across accounts by security).
    alloc = defaultdict(float)
    merged = {}
    for h in holdings:
        alloc[h["asset_class"]] += h["value"]
        m = merged.setdefault(h["security_id"], {"security_id": h["security_id"], "symbol": h["symbol"], "name": h["name"],
                                                  "asset_class": h["asset_class"], "value": 0.0, "quantity": 0.0,
                                                  "cost_basis": 0.0, "cost_known": True, "accounts": [], "price": h["price"]})
        m["value"] += h["value"]
        m["quantity"] += h["quantity"] or 0
        if h["cost_basis"] is None:
            m["cost_known"] = False
        else:
            m["cost_basis"] += h["cost_basis"]
        m["accounts"].append(h["account_name"])
    held_total = sum(alloc.values()) or 1
    positions = []
    for m in merged.values():
        m["value"] = round(m["value"], 2)
        m["share"] = round(m["value"] / held_total, 4)
        if m["cost_known"] and m["asset_class"] != "cash":
            m["gain"] = round(m["value"] - m["cost_basis"], 2)
            m["gain_pct"] = round(m["gain"] / m["cost_basis"], 4) if m["cost_basis"] else None
        else:
            m["gain"] = m["gain_pct"] = None
            if not m["cost_known"]:
                m["cost_basis"] = None
        m["accounts"] = sorted(set(m["accounts"]))
        positions.append(m)
    positions.sort(key=lambda m: -m["value"])

    # Income (dividends + interest), last 12 months.
    inc_start = add_months(month_start(today), -11).isoformat()
    income_rows = dict(conn.execute(
        "SELECT substr(t.date,1,7), SUM(t.amount) FROM investment_transactions t JOIN accounts a ON a.id=t.account_id "
        f"WHERE t.type IN ('dividend','interest') AND t.date >= ? AND a.hidden=0 {only} GROUP BY 1", (inc_start, *only_args)).fetchall())
    income = [{"month": m.strftime("%Y-%m"), "amount": round(income_rows.get(m.strftime("%Y-%m"), 0) or 0, 2)}
              for m in month_range(month_start(today), 12)]

    activity = [dict(r) for r in conn.execute(
        "SELECT t.id, t.date, t.type, t.amount, t.quantity, t.price, t.description, s.symbol, s.name AS security_name, "
        "a.name AS account_name FROM investment_transactions t JOIN accounts a ON a.id=t.account_id "
        f"LEFT JOIN securities s ON s.id=t.security_id WHERE t.type NOT IN ('sweep','valuation') AND a.hidden=0 {only} "
        "ORDER BY t.date DESC, t.id DESC LIMIT 40", only_args)]

    cost_total = sum(p["cost_basis"] for p in positions if p["gain"] is not None)
    gain_total = sum(p["gain"] for p in positions if p["gain"] is not None)
    prev_total = sum(a["prev_month_value"] or 0 for a in out_accts) if all(a["prev_month_value"] is not None for a in out_accts) else None
    ira_used = sum(a["contributions_ytd"] for a in out_accts if a["limit_kind"] == "ira")
    return {
        "year": year, "limits": limits,
        "total_value": round(total_value, 2), "prev_month_total": round(prev_total, 2) if prev_total is not None else None,
        "cost_basis": round(cost_total, 2), "unrealized_gain": round(gain_total, 2),
        "unrealized_pct": round(gain_total / cost_total, 4) if cost_total else None,
        "income_12m": round(sum(i["amount"] for i in income), 2),
        "ira_contributions": round(ira_used, 2),
        "accounts": out_accts,
        "all_accounts": [{"id": a["id"], "name": a["name"]} for a in all_accts],  # for the filter and fixed colors
        "fund_slots": _fund_slots(conn),
        "allocation": sorted(({"asset_class": k, "value": round(v, 2), "share": round(v / held_total, 4)} for k, v in alloc.items()),
                             key=lambda x: -x["value"]),
        "positions": positions,
        "holdings": holdings,
        "income": income,
        "activity": activity,
    }


def set_contribution_override(conn, account_id, year, amount):
    key = f"contrib:{year}:{account_id}"
    if amount is None:
        conn.execute("DELETE FROM settings WHERE key=?", (key,))
    else:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?,?)", (key, json.dumps(float(amount))))
    conn.commit()
