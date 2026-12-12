"""The Retirement page: which accounts count, what they hold by tax treatment, and your saved plan.

The calculators themselves run in the browser (frontend/src/retirement.js) so the sliders answer
instantly; this module supplies the starting numbers and stores the inputs you change.
"""
import json
from datetime import date, timedelta

from db import public
from services import investments
from services.analytics import add_months, balance_on, month_range, month_start, totals
from services.investment_import import limits_for

RETIREMENT_SUBTYPES = ("roth_ira", "traditional_ira", "401k", "roth_401k", "hsa")  # counted unless you untick them
TAX = {"roth_ira": "roth", "roth_401k": "roth", "traditional_ira": "pretax", "401k": "pretax", "hsa": "hsa"}
TAX_LABEL = {"roth": "Roth (tax-free)", "pretax": "Pre-tax (taxed when withdrawn)", "hsa": "HSA", "taxable": "Taxable"}
SETTINGS_KEY = "retirement_plan"

# Every input you can change: (low, high). Anything else is rejected.
FIELDS = {
    "birth_year": (1900, 2100), "retire_age": (30, 90), "plan_to_age": (50, 110),
    "contribution": (0, 10_000_000), "contribution_growth": (0, 0.2),
    "return_pre": (-0.1, 0.2), "return_post": (-0.1, 0.2), "inflation": (0, 0.2),
    "spending": (0, 100_000_000), "social_security": (0, 10_000_000), "ss_age": (50, 80),
    "withdrawal_rate": (0.01, 0.1), "tax_rate": (0, 0.6),
}
FIXED_DEFAULTS = {
    "birth_year": None, "retire_age": 65, "plan_to_age": 95, "contribution_growth": 0.02,
    "return_pre": 0.07, "return_post": 0.05, "inflation": 0.03, "social_security": 0, "ss_age": 67,
    "withdrawal_rate": 0.04, "tax_rate": 0.15,
}


def tax_bucket(acct):
    if acct["type"] != "investment":
        return "taxable"
    return TAX.get(acct.get("subtype") or "", "taxable")


def load_plan(conn):
    row = conn.execute("SELECT value FROM settings WHERE key=?", (SETTINGS_KEY,)).fetchone()
    plan = json.loads(row["value"]) if row else {}
    plan.setdefault("include", {})
    return plan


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
        if k not in FIELDS:
            raise ValueError(f"unknown field: {k}")
        if v is None:
            plan.pop(k, None)
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError(f"{k} must be a number")
        lo, hi = FIELDS[k]
        if not lo <= v <= hi:
            raise ValueError(f"{k} must be between {lo} and {hi}")
        plan[k] = v
    if plan.get("plan_to_age", FIXED_DEFAULTS["plan_to_age"]) <= plan.get("retire_age", FIXED_DEFAULTS["retire_age"]):
        raise ValueError("plan_to_age must be after retire_age")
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
        default_on = a["type"] == "investment" and a.get("subtype") in RETIREMENT_SUBTYPES
        choice = plan["include"].get(str(a["id"]))
        i = inv.get(a["id"], {})
        accounts.append({
            "id": a["id"], "name": a["name"], "institution": a["institution"], "type": a["type"],
            "subtype": a.get("subtype"), "tax": tax_bucket(a), "balance": round(a["current_balance"] or 0, 2),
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
    defaults = {**FIXED_DEFAULTS, "contribution": round(contribution, -2), "spending": round(spent, -2)}

    return {
        "year": today.year, "today": today.isoformat(), "limits": limits_for(today.year),
        "accounts": accounts, "total": round(sum(a["balance"] for a in chosen), 2),
        "by_tax": {k: round(v, 2) for k, v in by_tax.items()}, "tax_labels": TAX_LABEL,
        "contributions_ytd": round(ytd, 2), "spending_12m": round(spent, 2),
        "history": history, "defaults": defaults, "plan": plan,
    }
