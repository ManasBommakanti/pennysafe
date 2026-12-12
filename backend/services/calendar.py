"""Bills and paychecks by day for one month, and a balance line from today forward.

The line covers detected recurring bills and paychecks only: no credit card payments and no
everyday spending, so it shows what's scheduled, not a full forecast.
"""
import calendar as cal
from datetime import date, timedelta

from services.analytics import add_months, recurring

STEP_DAYS = {"weekly": 7, "biweekly": 14}
STEP_MONTHS = {"monthly": 1, "quarterly": 3, "yearly": 12}
FORECAST_TYPES = ("checking", "savings", "credit", "other")  # accounts you can pick for the line


def _same_day(d, months):
    """d moved by whole months, keeping the day of the month (the 31st becomes the 30th in a 30-day month)."""
    first = add_months(d.replace(day=1), months)
    return first.replace(day=min(d.day, cal.monthrange(first.year, first.month)[1]))


def occurrences(item, until):
    """Expected dates after the item's last payment, up to and including until."""
    last = date.fromisoformat(item["last_date"])
    out, n = [], 1
    while True:
        if item["cadence"] in STEP_DAYS:
            d = last + timedelta(days=STEP_DAYS[item["cadence"]] * n)
        else:
            d = _same_day(last, STEP_MONTHS[item["cadence"]] * n)
        if d > until:
            return out
        out.append(d)
        n += 1


def month_calendar(conn, month, account_ids=None):
    today = date.today()
    start = date.fromisoformat(month + "-01")
    end = add_months(start, 1) - timedelta(days=1)

    accts = [dict(r) for r in conn.execute(
        f"SELECT id, name, type, current_balance, balance_updated_at FROM accounts WHERE hidden=0 "
        f"AND type IN ({','.join('?' * len(FORECAST_TYPES))}) ORDER BY type, name", FORECAST_TYPES)]
    if account_ids is None:
        account_ids = {a["id"] for a in accts if a["type"] == "checking"}
    names = {a["id"]: a["name"] for a in accts}
    names.update({r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM accounts")})

    items = [r for r in recurring(conn) if r["active"]]
    by_key = {(name, r["direction"]): r for r in items for name in [r["payee"], *r.get("aliases", [])]}

    def event(item, d, amount, status, account_id, day=None):
        # date: when it was paid or expected. day: which calendar cell shows it (late ones show today).
        return {"date": d.isoformat(), "day": (day or d).isoformat(), "payee": item["payee"], "amount": round(amount, 2), "status": status,
                "direction": item["direction"], "cadence": item["cadence"], "category": item["category"],
                "color": item["color"], "account_id": account_id, "account_name": names.get(account_id),
                "counted": account_id in account_ids}

    # Already paid this month: the actual transactions of recurring payees, up to today.
    events = []
    if start <= today:
        for t in conn.execute(
                "SELECT t.payee, t.date, t.amount, t.account_id FROM transactions t LEFT JOIN categories c ON c.id=t.category_id "
                "WHERE t.excluded=0 AND t.is_split_parent=0 AND COALESCE(c.kind,'expense') IN ('expense','income') "
                "AND t.date BETWEEN ? AND ? ORDER BY t.date", (start.isoformat(), min(end, today).isoformat())):
            item = by_key.get((t["payee"], "out" if t["amount"] < 0 else "in"))
            if item:
                events.append(event(item, date.fromisoformat(t["date"]), t["amount"], "paid", t["account_id"]))

    # Still to come: expected dates from today on. Ones that should have happened already but haven't are "late";
    # the line counts them today.
    upcoming = []
    if end >= today:
        for item in items:
            sign = -1 if item["direction"] == "out" else 1
            for d in occurrences(item, end):
                status = "late" if d < today else "expected"
                upcoming.append((max(d, today), event(item, d, sign * item["amount"], status, item["account_id"], max(d, today))))
        events += [e for _, e in upcoming if start <= date.fromisoformat(e["day"]) <= end]

    # Balance line: today's balance of the chosen accounts, changed only by counted bills and paychecks.
    picked = [a for a in accts if a["id"] in account_ids]
    balance = sum(a["current_balance"] or 0 for a in picked)
    days, low = [], None
    if end >= today:
        change = {}
        for d, e in upcoming:
            if e["counted"]:
                change[d] = change.get(d, 0) + e["amount"]
        d = today
        while d <= end:
            balance += change.get(d, 0)
            if d >= start:
                days.append({"date": d.isoformat(), "balance": round(balance, 2)})
                if low is None or balance < low["balance"]:
                    low = {"date": d.isoformat(), "balance": round(balance, 2)}
            d += timedelta(days=1)

    return {
        "month": month, "today": today.isoformat(),
        "accounts": [{**a, "selected": a["id"] in account_ids} for a in accts],
        "start_balance": round(sum(a["current_balance"] or 0 for a in picked), 2),
        "events": sorted(events, key=lambda e: (e["day"], e["direction"] == "out", e["payee"])),
        "days": days, "low": low,
        "totals": {"in": round(sum(e["amount"] for e in events if e["amount"] > 0), 2),
                   "out": round(-sum(e["amount"] for e in events if e["amount"] < 0), 2)},
    }
