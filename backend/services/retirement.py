"""The Coast FIRE page: which accounts count, what they hold by tax treatment, and your saved plan.

The calculator itself runs in the browser (frontend/src/retirement.js) so the sliders answer
instantly; this module supplies the starting numbers and stores the inputs you change.
"""
import json
from datetime import date, timedelta

from db import public
from services import investments
from services.analytics import add_months, balance_on, month_range, month_start, totals
from services.investment_import import limits_for

# When an account's money can be withdrawn without the 10% early-withdrawal penalty. The page turns these
# into ages: 401(k)s at 59½ (55 with the Rule of 55), IRAs at 59½, HSAs at 65 (any time for medical costs).
ACCESS = {"401k": "401k", "roth_401k": "401k", "traditional_ira": "ira", "roth_ira": "ira", "hsa": "hsa"}
TAX = {"roth_ira": "roth", "roth_401k": "roth", "traditional_ira": "pretax", "401k": "pretax", "hsa": "hsa"}
TAX_LABEL = {"roth": "Roth (tax-free)", "pretax": "Pre-tax (taxed when withdrawn)", "hsa": "HSA", "taxable": "Taxable"}
SETTINGS_KEY = "retirement_plan"

# Every input you can change: (low, high). Anything else is rejected. The page is a Coast FIRE calculator:
# everything is in today's dollars and grows by the real return (after fees and inflation).
FIELDS = {
    "birth_year": (1900, 2100), "retire_age": (30, 90),
    "contribution": (0, 10_000_000), "return_rate": (-0.1, 0.2), "fees": (0, 0.03), "inflation": (0, 0.2),
    "spending": (0, 100_000_000), "social_security": (0, 10_000_000), "ss_age": (62, 70),
    "pension": (0, 10_000_000), "withdrawal_rate": (0.02, 0.1), "tax_rate": (0, 0.6),
    "locked_share": (0, 1),  # the part of your monthly saving that goes into retirement accounts
}
BOOL_FIELDS = {"rule_of_55"}  # leaving your job in or after the year you turn 55 opens that employer's 401(k)
FIXED_DEFAULTS = {
    "birth_year": None, "retire_age": 65, "return_rate": 0.07, "fees": 0.001, "inflation": 0.03,
    "social_security": 0, "ss_age": 67, "pension": 0, "withdrawal_rate": 0.04, "tax_rate": 0.15,
    "rule_of_55": False,
}
RENAMED = {"return_pre": "return_rate"}  # saved by the older retirement calculator


def tax_bucket(acct):
    if acct["type"] != "investment":
        return "taxable"
    return TAX.get(acct.get("subtype") or "", "taxable")


def load_plan(conn):
    row = conn.execute("SELECT value FROM settings WHERE key=?", (SETTINGS_KEY,)).fetchone()
    saved = json.loads(row["value"]) if row else {}
    # Keep only inputs this calculator still uses, and only valid ones (older versions saved others).
    plan = {"include": saved.get("include") or {}}
    for k, v in saved.items():
        k = RENAMED.get(k, k)
        if (k in FIELDS or k in BOOL_FIELDS) and k not in plan and _valid(k, v):
            plan[k] = v
    return plan


def access(acct):
    """'any', '401k', 'ira' or 'hsa'."""
    return ACCESS.get(acct.get("subtype") or "", "any") if acct["type"] == "investment" else "any"


def _valid(k, v):
    if k in BOOL_FIELDS:
        return isinstance(v, bool)
    lo, hi = FIELDS[k]
    return not isinstance(v, bool) and isinstance(v, (int, float)) and lo <= v <= hi


def save_plan(conn, changes):
    """Merge changes into the saved plan. A field set to null goes back to its default.
    include: {account_id: true/false/null} adds, removes, or resets one account. Raises ValueError."""
    if not isinstance(changes, dict):
        raise ValueError("expected an object")
    plan = load_plan(conn)
    for k, v in changes.items():
        if k == "include":
            if not isinstance(v, dict):
                raise ValueError("include must map account ids to true, false or null")
            for aid, on in v.items():
                if not str(aid).isdigit() or on not in (True, False, None):
                    raise ValueError("include must map account ids to true, false or null")
                if on is None:
                    plan["include"].pop(str(aid), None)
                else:
                    plan["include"][str(aid)] = on
            continue
        if k not in FIELDS and k not in BOOL_FIELDS:
            raise ValueError(f"unknown field: {k}")
        if v is None:
            plan.pop(k, None)
            continue
        if k in BOOL_FIELDS:
            if not isinstance(v, bool):
                raise ValueError(f"{k} must be true or false")
            plan[k] = v
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError(f"{k} must be a number")
        if not _valid(k, v):
            lo, hi = FIELDS[k]
            raise ValueError(f"{k} must be between {lo} and {hi}")
        plan[k] = v
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (SETTINGS_KEY, json.dumps(plan)))
    conn.commit()
    return plan


def reset_plan(conn):
    conn.execute("DELETE FROM settings WHERE key=?", (SETTINGS_KEY,))
    conn.commit()


def summary(conn):
    today = date.today()
    plan = load_plan(conn)
    inv = {a["id"]: a for a in investments.summary(conn)["accounts"]}
    accounts = []
    for r in conn.execute("SELECT * FROM accounts WHERE hidden=0 AND type != 'credit' ORDER BY type, institution, name"):
        a = public(r)
        default_on = a["type"] == "investment"  # investments count; cash is your emergency fund unless you tick it
        choice = plan["include"].get(str(a["id"]))
        i = inv.get(a["id"], {})
        accounts.append({
            "id": a["id"], "name": a["name"], "institution": a["institution"], "type": a["type"],
            "subtype": a.get("subtype"), "tax": tax_bucket(a), "access": access(a), "balance": round(a["current_balance"] or 0, 2),
            "updated": a["balance_updated_at"], "default_included": default_on,
            "included": default_on if choice is None else choice,
            "contributions_ytd": i.get("contributions_ytd"), "limit": i.get("limit"), "limit_kind": i.get("limit_kind"),
        })
    chosen = [a for a in accounts if a["included"]]

    by_tax = {k: 0.0 for k in TAX_LABEL}
    for a in chosen:
        by_tax[a["tax"]] += a["balance"]

    # Month-end totals of the chosen accounts over the last two years (months before any were tracked are skipped).
    history = []
    for m in month_range(month_start(today), 24):
        end = min(add_months(m, 1) - timedelta(days=1), today).isoformat()
        vals = [balance_on(conn, a, end) for a in chosen]
        if any(v is not None for v in vals):
            history.append({"month": m.strftime("%Y-%m"), "total": round(sum(v or 0 for v in vals), 2)})

    # Starting points for the calculator: this year's contributions to the chosen accounts, scaled to a full
    # year once enough of it has passed, and what you actually spent over the last 12 full months.
    ytd = sum(a["contributions_ytd"] or 0 for a in chosen)
    day = today.timetuple().tm_yday
    contribution = ytd * 365 / day if day >= 90 else ytd
    last_full = month_start(today) - timedelta(days=1)
    spent = totals(conn, add_months(month_start(today), -12).isoformat(), last_full.isoformat())["spending"]
    # Until you say how your saving splits, assume it follows your balances: the share already in retirement accounts.
    total = sum(a["balance"] for a in chosen)
    locked = sum(a["balance"] for a in chosen if a["access"] != "any")
    locked_share = round(locked / total, 2) if total > 0 else 1
    defaults = {**FIXED_DEFAULTS, "contribution": round(contribution, -2), "spending": round(spent, -2), "locked_share": locked_share}

    return {
        "year": today.year, "today": today.isoformat(), "limits": limits_for(today.year),
        "accounts": accounts, "total": round(sum(a["balance"] for a in chosen), 2),
        "by_tax": {k: round(v, 2) for k, v in by_tax.items()}, "tax_labels": TAX_LABEL,
        "contributions_ytd": round(ytd, 2), "spending_12m": round(spent, 2),
        "history": history, "defaults": defaults, "plan": plan,
    }
