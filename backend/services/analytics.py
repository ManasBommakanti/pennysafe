"""Read-only reporting queries for the dashboard."""
import json
import statistics
from collections import defaultdict
from datetime import date, timedelta

from db import public

# A row counts in reports unless it is excluded or is the parent of a split.
BASE = """
FROM transactions t
LEFT JOIN categories c ON c.id = t.category_id
WHERE t.excluded = 0 AND t.is_split_parent = 0
"""
KIND = "COALESCE(c.kind, 'expense')"
# Per-merchant totals net out refunds; count and average cover purchases only.
MERCHANT_COLS = (
    "COUNT(CASE WHEN t.amount < 0 THEN 1 END) AS count, -SUM(t.amount) AS total, "
    "-COALESCE(SUM(CASE WHEN t.amount < 0 THEN t.amount END), 0) AS charged, "
    "COALESCE(SUM(CASE WHEN t.amount > 0 THEN t.amount END), 0) AS refunded, "
    "COUNT(CASE WHEN t.amount > 0 THEN 1 END) AS refund_count"
)


def month_start(d):
    return d.replace(day=1)


def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, 1)


def month_range(end_month, count):
    return [add_months(end_month, -i) for i in range(count - 1, -1, -1)]


def _days(start, end):
    return (date.fromisoformat(end) - date.fromisoformat(start)).days + 1


def previous_period(start, end):
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    # Whole calendar months compare against the same number of previous months.
    if s.day == 1 and (e + timedelta(days=1)).day == 1:
        months = (e.year - s.year) * 12 + e.month - s.month + 1
        ps = add_months(s, -months)
        return ps.isoformat(), (s - timedelta(days=1)).isoformat()
    n = (e - s).days + 1
    return (s - timedelta(days=n)).isoformat(), (s - timedelta(days=1)).isoformat()


def totals(conn, start, end):
    r = conn.execute(
        f"SELECT "
        f"  COALESCE(SUM(CASE WHEN {KIND}='income' THEN t.amount END), 0) AS income, "
        f"  COALESCE(-SUM(CASE WHEN {KIND}='expense' THEN t.amount END), 0) AS spending, "
        f"  COUNT(CASE WHEN {KIND}='expense' AND t.amount < 0 THEN 1 END) AS expense_count "
        f"{BASE} AND t.date BETWEEN ? AND ?",
        (start, end),
    ).fetchone()
    income, spending = round(r["income"], 2), round(r["spending"], 2)
    net = round(income - spending, 2)
    return {
        "income": income, "spending": spending, "net": net,
        "savings_rate": round(net / income, 4) if income > 0 else None,
        "expense_count": r["expense_count"],
    }


def by_category(conn, start, end, kind="expense"):
    """Totals per category of one kind, with the previous period's. Spending is positive (net of refunds);
    so is income (net of any money taken back, such as a reversed deposit)."""
    sign = "-" if kind == "expense" else ""
    q = (f"SELECT t.category_id, COALESCE(c.name, 'Uncategorized') AS name, COALESCE(c.group_name, 'Other') AS group_name, "
         f"c.color, c.budget, {sign}SUM(t.amount) AS amount, COUNT(*) AS count "
         f"{BASE} AND {KIND}=? AND t.date BETWEEN ? AND ? GROUP BY t.category_id")
    cur = {r["category_id"]: dict(r) for r in conn.execute(q, (kind, start, end))}
    ps, pe = previous_period(start, end)
    prev = {r["category_id"]: r["amount"] for r in conn.execute(q, (kind, ps, pe))}
    out = []
    for cid, r in cur.items():
        r["amount"] = round(r["amount"], 2)
        r["prev_amount"] = round(prev.get(cid) or 0, 2)
        out.append(r)
    return sorted(out, key=lambda r: -r["amount"])


def by_group(categories):
    groups = defaultdict(lambda: {"amount": 0.0, "prev_amount": 0.0})
    for c in categories:
        g = groups[c["group_name"]]
        g["amount"] += c["amount"]
        g["prev_amount"] += c["prev_amount"]
    return sorted(
        ({"group_name": k, "amount": round(v["amount"], 2), "prev_amount": round(v["prev_amount"], 2)} for k, v in groups.items()),
        key=lambda g: -g["amount"],
    )


def monthly(conn, end, months=12):
    end_d = date.fromisoformat(end)
    ms = month_range(month_start(end_d), months)
    start = ms[0].isoformat()
    rows = conn.execute(
        f"SELECT substr(t.date,1,7) AS month, {KIND} AS kind, COALESCE(c.group_name,'Other') AS group_name, "
        f"COALESCE(c.name,'Uncategorized') AS category, SUM(t.amount) AS amount "
        f"{BASE} AND t.date BETWEEN ? AND ? GROUP BY month, kind, group_name, category",
        (start, end),
    ).fetchall()
    data = {m.strftime("%Y-%m"): {"month": m.strftime("%Y-%m"), "income": 0.0, "spending": 0.0, "groups": defaultdict(float),
                                  "sources": defaultdict(float)} for m in ms}
    for r in rows:
        d = data.get(r["month"])
        if not d:
            continue
        if r["kind"] == "income":
            d["income"] += r["amount"]
            d["sources"][r["category"]] += r["amount"]
        elif r["kind"] == "expense":
            d["spending"] -= r["amount"]
            d["groups"][r["group_name"]] -= r["amount"]
    out = []
    for m in data.values():
        out.append({
            "month": m["month"], "income": round(m["income"], 2), "spending": round(m["spending"], 2),
            "net": round(m["income"] - m["spending"], 2),
            "groups": {k: round(v, 2) for k, v in m["groups"].items()},
            "income_sources": {k: round(v, 2) for k, v in m["sources"].items() if round(v, 2)},
        })
    return out


def monthly_by_category(conn, months=12, today=None, kind="expense"):
    """Spending (or income) per category for each of the last `months` full months (this month is left out,
    since it's unfinished). Same definition as everywhere else: rows of that kind, net of refunds. The page
    adds these up in the browser, so including or leaving out a category answers instantly."""
    sign = "-" if kind == "expense" else ""
    today = today or date.today()
    ms = month_range(add_months(month_start(today), -1), months)
    start, end = ms[0].isoformat(), (month_start(today) - timedelta(days=1)).isoformat()
    rows = conn.execute(
        f"SELECT substr(t.date,1,7) AS month, t.category_id AS cid, {sign}SUM(t.amount) AS amount "
        f"{BASE} AND {KIND}=? AND t.date BETWEEN ? AND ? GROUP BY month, cid",
        (kind, start, end),
    ).fetchall()
    by_month = {m.strftime("%Y-%m"): {} for m in ms}
    for r in rows:
        if r["month"] in by_month and round(r["amount"], 2):
            by_month[r["month"]]["none" if r["cid"] is None else str(r["cid"])] = round(r["amount"], 2)
    return {"start": start, "end": end, "months": [{"month": k, "by_category": v} for k, v in by_month.items()]}


PAYROLL_SUBTYPES = ("401k", "roth_401k")
# Contribution rows that aren't new saving (rollovers move money you already had) or that came from
# a bank account (already inside income - spending, since transfers aren't spending).
_ROLLOVER = "ROLLOVER"
_FROM_BANK = ("TRANSFER", "EFT", "ELECTRONIC FUNDS")


def savings_rate(conn, end, months=12):
    """Monthly savings rate for the `months` months ending with the month of `end`.

    Definition (per calendar month):
      income      = income-kind bank transactions (paychecks are NET pay)
      spending    = expense-kind bank transactions, net of refunds (same as the dashboard)
      payroll     = contributions into 401(k) / Roth 401(k) accounts that didn't come from a bank
                    transfer. They're taken out of the paycheck before it reaches the bank, so
                    income - spending alone would miss them. 401(k) contribution rows often include
                    the employer match; that's counted too, as pay you saved.
      rate        = (income - spending + payroll) / (income + payroll)
    Transfers (card payments, moves to a brokerage) are their own kind and are neither income nor
    spending, so money sent from checking to a brokerage/IRA/HSA is already "saved" in
    income - spending. It's returned separately as `to_investments` for information only, and
    `kept` is what stayed as cash or went elsewhere (income - spending - to_investments).

    The rate is None when there's no bank income that month: with no paycheck (or no data
    imported yet) a percentage would be meaningless, and a missing month must never read as 0%.
    `rate_3mo` is the same ratio over the last three months with a rate (summed dollars, not
    an average of percentages), so one odd month doesn't dominate.
    Hidden accounts, excluded transactions and split parents are left out.
    """
    end_d = date.fromisoformat(end)
    ms = month_range(month_start(end_d), months + 2)  # two extra months to fill the first 3-month windows
    start = ms[0].isoformat()
    keys = [m.strftime("%Y-%m") for m in ms]
    data = {k: {"income": 0.0, "spending": 0.0, "payroll": 0.0, "to_inv": 0.0} for k in keys}
    for r in conn.execute(
        f"SELECT substr(t.date,1,7) AS month, {KIND} AS kind, SUM(t.amount) AS amount "
        f"FROM transactions t JOIN accounts a ON a.id = t.account_id LEFT JOIN categories c ON c.id = t.category_id "
        f"WHERE t.excluded = 0 AND t.is_split_parent = 0 AND a.hidden = 0 AND t.date BETWEEN ? AND ? "
        f"GROUP BY month, kind", (start, end)):
        d = data.get(r["month"])
        if not d:
            continue
        if r["kind"] == "income":
            d["income"] += r["amount"]
        elif r["kind"] == "expense":
            d["spending"] -= r["amount"]
    for r in conn.execute(
        "SELECT substr(it.date,1,7) AS month, a.subtype, it.description, it.amount FROM investment_transactions it "
        "JOIN accounts a ON a.id = it.account_id WHERE a.type = 'investment' AND a.hidden = 0 "
        "AND it.type = 'contribution' AND it.amount > 0 AND it.date BETWEEN ? AND ?", (start, end)):
        d = data.get(r["month"])
        desc = (r["description"] or "").upper()
        if not d or _ROLLOVER in desc:
            continue
        if r["subtype"] in PAYROLL_SUBTYPES and not any(w in desc for w in _FROM_BANK):
            d["payroll"] += r["amount"]
        else:
            d["to_inv"] += r["amount"]

    def saved_base(d):
        return d["income"] - d["spending"] + d["payroll"], d["income"] + d["payroll"]

    out = []
    for i, k in enumerate(keys):
        d = data[k]
        has_rate = round(d["income"], 2) > 0
        saved, base = saved_base(d)
        window = [data[w] for w in keys[max(0, i - 2):i + 1] if round(data[w]["income"], 2) > 0]
        w_saved = sum(saved_base(w)[0] for w in window)
        w_base = sum(saved_base(w)[1] for w in window)
        out.append({
            "month": k,
            "income": round(d["income"], 2), "spending": round(d["spending"], 2),
            "payroll_retirement": round(d["payroll"], 2), "to_investments": round(d["to_inv"], 2),
            "kept": round(d["income"] - d["spending"] - d["to_inv"], 2),
            "saved": round(saved, 2),
            "rate": round(saved / base, 4) if has_rate else None,
            "rate_3mo": round(w_saved / w_base, 4) if window and w_base > 0 else None,
        })
    return out[2:]


def daily_cumulative(conn, start, end):
    """Cumulative spending and income by day for this period and the previous one, aligned by day index."""
    def series(s, e, kind="expense"):
        sign = "-" if kind == "expense" else ""
        rows = dict(conn.execute(
            f"SELECT t.date, {sign}SUM(t.amount) {BASE} AND {KIND}=? AND t.date BETWEEN ? AND ? GROUP BY t.date",
            (kind, s, e)).fetchall())
        out, total, d = [], 0.0, date.fromisoformat(s)
        while d <= date.fromisoformat(e):
            total += rows.get(d.isoformat(), 0) or 0
            out.append(round(total, 2))
            d += timedelta(days=1)
        return out
    ps, pe = previous_period(start, end)
    today = date.today().isoformat()
    cur = series(start, min(end, today)) if start <= today else []
    inc = series(start, min(end, today), "income") if start <= today else []
    prev = series(ps, pe)
    prev_inc = series(ps, pe, "income")
    days = _days(start, end)
    return [
        {"day": i + 1, "date": (date.fromisoformat(start) + timedelta(days=i)).isoformat(),
         "current": cur[i] if i < len(cur) else None, "previous": prev[i] if i < len(prev) else None,
         "income": inc[i] if i < len(inc) else None, "previous_income": prev_inc[i] if i < len(prev_inc) else None}
        for i in range(max(days, len(prev)))
    ][:max(days, 1)]


def top_merchants(conn, start, end, limit=10, order="total"):
    order_sql = "total DESC" if order == "total" else "count DESC, total DESC"
    rows = conn.execute(
        f"SELECT t.payee, {MERCHANT_COLS}, MAX(t.date) AS last_date, MIN(t.date) AS first_date "
        f"{BASE} AND {KIND}='expense' AND t.date BETWEEN ? AND ? "
        f"GROUP BY t.payee HAVING count > 0 AND total > 0 ORDER BY {order_sql} LIMIT ?",
        (start, end, limit),
    ).fetchall()
    out = []
    for r in rows:
        d = _merchant_row(r)
        d["category"] = _top_category(conn, r["payee"], start, end)
        out.append(d)
    return out


def _merchant_row(r):
    d = dict(r)
    for k in ("total", "charged", "refunded"):
        d[k] = round(d[k], 2)
    d["avg"] = round(d["charged"] / d["count"], 2) if d["count"] else 0
    return d


def _top_category(conn, payee, start, end):
    r = conn.execute(
        f"SELECT COALESCE(c.name,'Uncategorized') AS name, c.color, COUNT(*) n {BASE} AND t.payee=? "
        f"AND t.date BETWEEN ? AND ? GROUP BY t.category_id ORDER BY n DESC LIMIT 1",
        (payee, start, end),
    ).fetchone()
    return {"name": r["name"], "color": r["color"]} if r else None


def largest(conn, start, end, limit=5):
    return [dict(r) for r in conn.execute(
        f"SELECT t.id, t.date, t.payee, t.amount, COALESCE(c.name,'Uncategorized') AS category "
        f"{BASE} AND {KIND}='expense' AND t.amount < 0 AND t.date BETWEEN ? AND ? ORDER BY t.amount ASC LIMIT ?",
        (start, end, limit))]


def insights(conn, start, end, cats, tot, prev_tot):
    """Short plain-language observations about the period."""
    out = []
    # Category vs its own 6-month average (monthly-normalized).
    s = date.fromisoformat(start)
    hist_start = add_months(month_start(s), -6).isoformat()
    hist_end = (month_start(s) - timedelta(days=1)).isoformat()
    hist = {r["category_id"]: r["amount"] / 6 for r in conn.execute(
        f"SELECT t.category_id, -SUM(t.amount) AS amount {BASE} AND {KIND}='expense' AND t.date BETWEEN ? AND ? GROUP BY t.category_id",
        (hist_start, hist_end))}
    months_in_period = max(_days(start, end) / 30.4, 1 / 30.4)
    flagged = []
    for c in cats:
        avg = hist.get(c["category_id"])
        if not avg or avg < 25:
            continue
        monthly_rate = c["amount"] / months_in_period
        change = (monthly_rate - avg) / avg
        if abs(change) >= 0.3 and abs(monthly_rate - avg) >= 40:
            flagged.append((abs(monthly_rate - avg), c["name"], change, avg))
    for _, name, change, avg in sorted(flagged, reverse=True)[:3]:
        direction = "more" if change > 0 else "less"
        out.append({
            "tone": "warn" if change > 0 else "good",
            "text": f"{name} is running {abs(change):.0%} {direction} than your 6-month average of ${avg:,.0f}/mo.",
        })
    freq = top_merchants(conn, start, end, limit=1, order="count")
    if freq and freq[0]["count"] >= 3:
        f = freq[0]
        out.append({"tone": "info", "text": f"Most frequent: {f['payee']}, {f['count']} times for ${f['total']:,.2f} (about ${f['avg']:,.2f} each)."})
    new_merchants = conn.execute(
        f"SELECT t.payee, -SUM(t.amount) total {BASE} AND {KIND}='expense' AND t.date BETWEEN ? AND ? "
        f"AND t.payee NOT IN (SELECT payee FROM transactions WHERE date < ?) GROUP BY t.payee HAVING total > 0 "
        f"ORDER BY total DESC LIMIT 3",
        (start, end, start)).fetchall()
    if new_merchants and conn.execute("SELECT 1 FROM transactions WHERE date < ? LIMIT 1", (start,)).fetchone():
        names = ", ".join(r["payee"] for r in new_merchants)
        out.append({"tone": "info", "text": f"New places this period: {names}."})
    unsorted = conn.execute(
        "SELECT COALESCE(SUM(t.amount), 0), COUNT(*) FROM transactions t JOIN categories c ON c.id = t.category_id "
        "WHERE c.name = 'Person-to-Person' AND t.amount > 0 AND t.excluded = 0 AND t.date BETWEEN ? AND ?",
        (start, end)).fetchone()
    if unsorted[1]:
        out.append({"tone": "info", "link": "/people",
                    "text": f"${unsorted[0]:,.2f} from people ({unsorted[1]} payments) isn't counted yet. Sort it on People."})
    if prev_tot["spending"] > 0 and tot["spending"] > 0 and end < date.today().isoformat():
        ch = (tot["spending"] - prev_tot["spending"]) / prev_tot["spending"]
        if abs(ch) >= 0.1:
            out.append({"tone": "warn" if ch > 0 else "good",
                        "text": f"Total spending was {abs(ch):.0%} {'higher' if ch > 0 else 'lower'} than the previous period."})
    return out


def summary(conn, start, end):
    ps, pe = previous_period(start, end)
    tot, prev_tot = totals(conn, start, end), totals(conn, ps, pe)
    cats = by_category(conn, start, end)
    uncategorized = conn.execute(
        "SELECT COUNT(*) FROM transactions WHERE category_id IS NULL AND excluded=0 AND is_split_parent=0 AND date BETWEEN ? AND ?",
        (start, end)).fetchone()[0]
    return {
        "period": {"start": start, "end": end, "prev_start": ps, "prev_end": pe, "days": _days(start, end)},
        "totals": tot,
        "prev_totals": prev_tot,
        "categories": cats,
        "groups": by_group(cats),
        "monthly": monthly(conn, end),
        "savings_rate": savings_rate(conn, end),
        "daily": daily_cumulative(conn, start, end),
        "top_merchants": top_merchants(conn, start, end, 8, "total"),
        "frequent_merchants": top_merchants(conn, start, end, 8, "count"),
        "largest": largest(conn, start, end),
        "insights": insights(conn, start, end, cats, tot, prev_tot),
        "uncategorized": uncategorized,
        "budget_total": conn.execute(
            "SELECT COALESCE(SUM(budget),0) FROM categories WHERE kind='expense' AND hidden=0 AND budget > 0").fetchone()[0],
        "upcoming": [r for r in recurring(conn) if r["active"]][:6],
    }


def _income_detail(conn, cond, p, start, end):
    ms = month_range(month_start(date.fromisoformat(end)), 12)
    rows = dict(conn.execute(
        f"SELECT substr(t.date,1,7), SUM(t.amount) {BASE} AND {cond} AND t.date BETWEEN ? AND ? GROUP BY 1",
        (*p, ms[0].isoformat(), end)).fetchall())
    trend = [{"month": m.strftime("%Y-%m"), "amount": round(rows.get(m.strftime("%Y-%m"), 0) or 0, 2)} for m in ms]
    sources = [{"payee": r["payee"], "count": r["count"], "total": round(r["total"], 2)} for r in conn.execute(
        f"SELECT t.payee, COUNT(CASE WHEN t.amount > 0 THEN 1 END) AS count, SUM(t.amount) AS total "
        f"{BASE} AND {cond} AND t.date BETWEEN ? AND ? GROUP BY t.payee ORDER BY total DESC LIMIT 15", (*p, start, end))]
    return {"trend": trend, "merchants": sources}


def income_summary(conn, start, end):
    """The Income page: income per category for the period, against the previous period."""
    ps, pe = previous_period(start, end)
    return {
        "period": {"start": start, "end": end, "prev_start": ps, "prev_end": pe},
        "total": totals(conn, start, end)["income"], "prev_total": totals(conn, ps, pe)["income"],
        "categories": by_category(conn, start, end, kind="income"),
    }


def merchants(conn, start, end, q=None):
    params = [start, end]
    extra = ""
    if q:
        extra = " AND t.payee LIKE ?"
        params.append(f"%{q}%")
    rows = conn.execute(
        f"SELECT t.payee, {MERCHANT_COLS}, MIN(t.date) AS first_date, MAX(t.date) AS last_date, "
        f"COUNT(DISTINCT substr(t.date,1,7)) AS months_active "
        f"{BASE} AND {KIND}='expense' AND t.date BETWEEN ? AND ?{extra} GROUP BY t.payee "
        f"HAVING count > 0 AND total > 0 ORDER BY total DESC",
        params).fetchall()
    months_span = max(_days(start, end) / 30.4, 1)
    out = []
    for r in rows:
        d = _merchant_row(r)
        d["per_month"] = round(d["count"] / months_span, 1)
        d["category"] = _top_category(conn, r["payee"], start, end)
        out.append(d)
    return out


CADENCES = [("weekly", 7, 2), ("biweekly", 14, 3), ("monthly", 30.4, 5), ("quarterly", 91, 10), ("yearly", 365, 20)]


def recurring(conn):
    """Detect subscriptions and bills from regular, similar-sized charges."""
    today = date.today()
    since = (today - timedelta(days=400)).isoformat()
    ignored = set(json.loads((conn.execute("SELECT value FROM settings WHERE key='recurring_ignored'").fetchone() or ["[]"])[0]))
    rows = conn.execute(
        f"SELECT t.payee, t.date, t.amount, t.account_id, t.category_id, COALESCE(c.name,'Uncategorized') AS category, c.color, {KIND} AS kind "
        f"{BASE} AND {KIND} IN ('expense','income') AND t.date >= ? ORDER BY t.date",
        (since,)).fetchall()
    groups = defaultdict(list)
    for r in rows:
        groups[(r["payee"], r["amount"] < 0)].append(r)
    out = []
    for (payee, is_out), txns in groups.items():
        if payee in ignored or len(txns) < 2:
            continue
        # Collapse same-day duplicates (e.g. two coffees) into one occurrence.
        by_day = defaultdict(float)
        for t in txns:
            by_day[t["date"]] += abs(t["amount"])
        dates = sorted(by_day)
        if len(dates) < 2:
            continue
        ds = [date.fromisoformat(d) for d in dates]
        gaps = [(b - a).days for a, b in zip(ds, ds[1:])]
        med_gap = statistics.median(gaps)
        cadence = next((c for c in CADENCES if abs(med_gap - c[1]) <= c[2]), None)
        if not cadence:
            continue
        name, period, tol = cadence
        min_count = 2 if name == "yearly" else 3
        if len(dates) < min_count:
            continue
        regular = sum(1 for g in gaps if abs(g - period) <= tol * 1.5) / len(gaps)
        amounts = [by_day[d] for d in dates]
        recent = amounts[-6:]
        typical = statistics.median(recent)
        spread = (statistics.pstdev(recent) / typical) if typical else 1
        if regular < 0.7 or spread > 0.35:
            continue
        # Frequent everyday spending (e.g. weekly groceries) with varied amounts is not a subscription.
        if name in ("weekly", "biweekly") and spread > 0.1 and is_out:
            continue
        last = ds[-1]
        next_date = last + timedelta(days=round(period))
        active = (today - last).days <= period * 1.6 + tol
        per_year = 365 / period
        out.append({
            "payee": payee, "cadence": name, "amount": round(typical, 2), "direction": "out" if is_out else "in",
            "variable": spread > 0.05, "count": len(dates), "last_date": last.isoformat(),
            "next_date": next_date.isoformat(), "active": active,
            "annual": round(typical * per_year, 2), "category": txns[-1]["category"], "color": txns[-1]["color"],
            "account_id": txns[-1]["account_id"],  # the account that paid (or received) it most recently
            "aliases": [], "_category_id": txns[-1]["category_id"], "_period": period, "_tol": tol,
        })
    out = _follow_renames(out, rows, today)
    for r in out:
        for k in ("_category_id", "_period", "_tol"):
            r.pop(k)
    return sorted(out, key=lambda r: (not r["active"], r["next_date"]))


def _follow_renames(items, rows, today):
    """Banks sometimes change how a payee is written (e.g. "Example Apts Rent" becomes "Example Apts").
    A later payment in the same category and direction, for about the same amount, under another name,
    continues the bill instead of leaving it looking unpaid. If the new name is itself detected as
    recurring, the old entry is dropped in favour of it."""
    detected = {(r["payee"], r["direction"]) for r in items}
    first_seen = {}
    for t in rows:  # rows come in date order
        first_seen.setdefault((t["payee"], "out" if t["amount"] < 0 else "in"), t["date"])

    # Which old bills each new name could be continuing. Only a name first seen after the bill's last payment
    # can be its new name; one paid alongside it is a different bill that happens to cost the same.
    fits = defaultdict(list)
    for i, item in enumerate(items):
        for t in rows:
            key = (t["payee"], "out" if t["amount"] < 0 else "in")
            if (t["payee"] != item["payee"] and key[1] == item["direction"] and t["category_id"] is not None
                    and t["category_id"] == item["_category_id"] and first_seen[key] > item["last_date"]
                    and abs(abs(t["amount"]) - item["amount"]) <= item["amount"] * 0.05 and i not in fits[key]):
                fits[key].append(i)

    def first_word(name):
        return (name.split() or [""])[0].lower()

    later = defaultdict(list)  # item index -> its payments under new names
    for key, idx in fits.items():
        if len(idx) > 1:  # several bills fit: a shared first word decides, otherwise leave it alone
            idx = [i for i in idx if first_word(items[i]["payee"]) == first_word(key[0])]
        if len(idx) == 1:
            later[idx[0]] += [t for t in rows if (t["payee"], "out" if t["amount"] < 0 else "in") == key
                              and abs(abs(t["amount"]) - items[idx[0]]["amount"]) <= items[idx[0]]["amount"] * 0.05]

    out = []
    for i, item in enumerate(items):
        found = sorted(later.get(i, []), key=lambda t: t["date"])
        if not found:
            out.append(item)
            continue
        names = sorted({t["payee"] for t in found})
        if any((n, item["direction"]) in detected for n in names):
            continue  # the renamed payee has its own entry now
        last = date.fromisoformat(found[-1]["date"])
        period, tol = item["_period"], item["_tol"]
        item.update({
            "aliases": names, "count": item["count"] + len({t["date"] for t in found}),
            "last_date": last.isoformat(), "next_date": (last + timedelta(days=round(period))).isoformat(),
            "active": (today - last).days <= period * 1.6 + tol, "account_id": found[-1]["account_id"],
        })
        out.append(item)
    return out


def budgets(conn, month):
    m = date.fromisoformat(month + "-01")
    start, end = m.isoformat(), (add_months(m, 1) - timedelta(days=1)).isoformat()
    spent = {r["category_id"]: r["amount"] for r in conn.execute(
        f"SELECT t.category_id, -SUM(t.amount) AS amount {BASE} AND {KIND}='expense' AND t.date BETWEEN ? AND ? GROUP BY t.category_id",
        (start, end))}

    def avg_over(n):
        s = add_months(m, -n).isoformat()
        e = (m - timedelta(days=1)).isoformat()
        return {r["category_id"]: r["amount"] / n for r in conn.execute(
            f"SELECT t.category_id, -SUM(t.amount) AS amount {BASE} AND {KIND}='expense' AND t.date BETWEEN ? AND ? GROUP BY t.category_id",
            (s, e))}
    a3, a6 = avg_over(3), avg_over(6)
    today = date.today()
    days_in_month = (add_months(m, 1) - m).days
    if today < m:
        elapsed = 0.0
    elif today >= add_months(m, 1):
        elapsed = 1.0
    else:
        elapsed = today.day / days_in_month
    cats = conn.execute("SELECT * FROM categories WHERE kind='expense' AND hidden=0 ORDER BY sort_order").fetchall()
    out = []
    for c in cats:
        s = round(spent.get(c["id"], 0) or 0, 2)
        if not c["budget"] and not s and not a6.get(c["id"]):
            continue
        out.append({
            "category_id": c["id"], "name": c["name"], "group_name": c["group_name"], "color": c["color"],
            "budget": c["budget"], "spent": s,
            "avg3": round(a3.get(c["id"], 0) or 0, 2), "avg6": round(a6.get(c["id"], 0) or 0, 2),
        })
    unc = spent.get(None)
    if unc:
        out.append({"category_id": None, "name": "Uncategorized", "group_name": "Other", "color": "#898781",
                    "budget": None, "spent": round(unc, 2), "avg3": 0, "avg6": 0})
    budgeted = [b for b in out if b["budget"]]
    return {
        "month": month, "elapsed": round(elapsed, 4), "categories": out,
        "total_budget": round(sum(b["budget"] for b in budgeted), 2),
        "total_spent_budgeted": round(sum(b["spent"] for b in budgeted), 2),
        "total_spent": round(sum(b["spent"] for b in out), 2),
    }


# Money you can't spend today without penalties: retirement accounts, HSAs, CDs.
LOCKED_SUBTYPES = {"roth_ira", "traditional_ira", "401k", "roth_401k", "hsa"}


def liquid_by_default(acct):
    if acct.get("type") == "cd":
        return False
    if acct.get("type") == "investment":
        return (acct.get("subtype") or "other") not in LOCKED_SUBTYPES
    return True


def in_liquid(acct):
    """Counts toward liquid net worth: your checkbox if you set one, otherwise the default."""
    return liquid_by_default(acct) if acct.get("liquid") is None else bool(acct["liquid"])


def with_liquid(acct):
    return {**acct, "in_liquid": in_liquid(acct), "liquid_default": liquid_by_default(acct)}


def net_worth(conn, months=12):
    accts = [with_liquid(public(r)) for r in conn.execute("SELECT * FROM accounts WHERE hidden=0 ORDER BY type, name")]
    end_m = month_start(date.today())
    ms = month_range(end_m, months)
    history = []
    for m in ms:
        month_end = min(add_months(m, 1) - timedelta(days=1), date.today())
        assets = liabilities = liquid = 0.0
        tracked = False
        for a in accts:
            bal = balance_on(conn, a, month_end.isoformat())
            if bal is None:
                continue
            tracked = True
            if bal >= 0:
                assets += bal
            else:
                liabilities += -bal
            if a["in_liquid"]:
                liquid += bal
        if not tracked:
            continue  # nothing was being tracked yet; don't draw a fake $0
        history.append({"month": m.strftime("%Y-%m"), "assets": round(assets, 2), "liabilities": round(liabilities, 2),
                        "net": round(assets - liabilities, 2), "liquid": round(liquid, 2)})
    investments = sum(a["current_balance"] or 0 for a in accts if a["type"] == "investment")
    assets = sum(a["current_balance"] for a in accts if (a["current_balance"] or 0) > 0)
    liabilities = -sum(a["current_balance"] for a in accts if (a["current_balance"] or 0) < 0)
    liquid_accts = [a for a in accts if a["in_liquid"]]
    liquid_assets = sum(a["current_balance"] for a in liquid_accts if (a["current_balance"] or 0) > 0)
    liquid_liabilities = -sum(a["current_balance"] for a in liquid_accts if (a["current_balance"] or 0) < 0)
    return {"accounts": accts, "history": history, "assets": round(assets, 2), "liabilities": round(liabilities, 2),
            "investments": round(investments, 2), "cash": round(assets - investments, 2),
            "net": round(assets - liabilities, 2),
            "liquid": {"net": round(liquid_assets - liquid_liabilities, 2), "assets": round(liquid_assets, 2),
                       "liabilities": round(liquid_liabilities, 2), "accounts": len(liquid_accts),
                       "excluded": round(sum(a["current_balance"] or 0 for a in accts if not a["in_liquid"]), 2)}}


def balance_on(conn, acct, d):
    """Balance at end of day d: nearest snapshot, rolled forward/back with transactions.

    Investment accounts change with the market, so they use the latest snapshot
    on or before d instead (and count as untracked before their first snapshot).
    """
    if acct.get("type") == "investment":
        r = conn.execute("SELECT balance FROM balance_snapshots WHERE account_id=? AND date<=? ORDER BY date DESC LIMIT 1",
                         (acct["id"], d)).fetchone()
        return r["balance"] if r else None
    snap = conn.execute(
        "SELECT date, balance FROM balance_snapshots WHERE account_id=? ORDER BY abs(julianday(date) - julianday(?)) LIMIT 1",
        (acct["id"], d)).fetchone()
    if not snap:
        return None
    if snap["date"] == d:
        return snap["balance"]
    if snap["date"] > d:
        delta = conn.execute(
            "SELECT COALESCE(SUM(amount),0) FROM transactions WHERE account_id=? AND is_split_parent=0 AND parent_id IS NULL "
            "AND date > ? AND date <= ?", (acct["id"], d, snap["date"])).fetchone()[0]
        return round(snap["balance"] - delta, 2)
    delta = conn.execute(
        "SELECT COALESCE(SUM(amount),0) FROM transactions WHERE account_id=? AND is_split_parent=0 AND parent_id IS NULL "
        "AND date > ? AND date <= ?", (acct["id"], snap["date"], d)).fetchone()[0]
    return round(snap["balance"] + delta, 2)


def category_detail(conn, category_id, start, end):
    """Monthly trend and merchant breakdown for one category (None = uncategorized).
    For an income category the amounts are money in, and the "merchants" are who paid you."""
    cond = "t.category_id IS NULL" if category_id is None else "t.category_id = ?"
    p = () if category_id is None else (category_id,)
    kind = None if category_id is None else conn.execute("SELECT kind FROM categories WHERE id=?", p).fetchone()
    if kind and kind["kind"] == "income":
        return _income_detail(conn, cond, p, start, end)
    end_d = date.fromisoformat(end)
    ms = month_range(month_start(end_d), 12)
    rows = dict(conn.execute(
        f"SELECT substr(t.date,1,7), -SUM(t.amount) {BASE} AND {cond} AND t.date BETWEEN ? AND ? GROUP BY 1",
        (*p, ms[0].isoformat(), end)).fetchall())
    trend = [{"month": m.strftime("%Y-%m"), "amount": round(rows.get(m.strftime("%Y-%m"), 0) or 0, 2)} for m in ms]
    merch = [_merchant_row(r) for r in conn.execute(
        f"SELECT t.payee, {MERCHANT_COLS} {BASE} AND {cond} AND t.date BETWEEN ? AND ? "
        f"GROUP BY t.payee ORDER BY total DESC LIMIT 15", (*p, start, end))]
    return {"trend": trend, "merchants": merch}
