"""Data health: notice when an account's data doesn't add up.

The app can't fix a bank connection, but it can spot the symptoms of a broken one:

1. Balance gaps. Between two balance snapshots (Plaid syncs, file imports, balances you typed), the balance
   should change by exactly the sum of the transactions in between. When it doesn't, transactions are probably
   missing (or one was counted twice).
2. Possible duplicates. The same purchase on the same account twice, arriving by two different routes.
3. Gone quiet. An account whose newest transaction is unusually old for that account, so a month would look
   cheaper than it was just because a card wasn't imported or a connection stopped delivering.

Each check prefers a few confident flags over many noisy ones; the thresholds below say how.
Dismissed flags are kept in the settings table (key DISMISSED_KEY) as {flag id: fingerprint}. A flag stays hidden
while its fingerprint (the numbers it reports) is unchanged and comes back if they change.
"""
import json
import re
from bisect import bisect_right
from collections import defaultdict
from datetime import date, datetime, timedelta

from services.plaid_client import needs_reconnect

DISMISSED_KEY = "data_health_dismissed"

# ---- Balance gaps ----
SLACK_DAYS = 2        # banks disagree about which side of a snapshot a same-day transaction falls on
GAP_MIN = 1.00        # never flag less than a dollar
GAP_PCT = 0.0025      # ...or less than 0.25% of the money that moved in the window
SETTLE_DAYS = 2       # a snapshot from today or yesterday may be ahead of transactions still on their way

# ---- Duplicates ----
DUP_DAYS = 2          # the two rows are at most this many days apart
REISSUE_DAYS = 2      # same-source Plaid pair: arrived at least this far apart (not in the same sync)

# ---- Gone quiet ----
QUIET_MIN_DAYS = 14   # never call an account quiet sooner than two weeks
QUIET_MAX_DAYS = 180  # a rarely used account is still flagged after six months of nothing
QUIET_FACTOR = 2      # quiet = more than twice the account's usual longest gap
RHYTHM_MIN_DATES = 5  # need this many active days to know an account's rhythm
SYNC_STALE_DAYS = 7   # Plaid syncs twice a day; a week without one means something stopped


def _d(s):
    return date.fromisoformat(s[:10])


def _label(d):
    return f"{d:%b} {d.day}, {d.year}" if isinstance(d, date) else d


def _money(x):
    return f"${abs(x):,.2f}"


def _signed(x):
    return f"{'-' if x < 0 else '+'}${abs(x):,.2f}"


# ---------------------------------------------------------------- balance gaps

def _window_sum(txns, dates, lo, hi, with_excluded, with_pending):
    """Sum of transactions dated after lo and up to hi (ISO strings)."""
    total = 0.0
    for t in txns[bisect_right(dates, lo):bisect_right(dates, hi)]:
        if t["pending"] and not with_pending:
            continue
        if t["excluded"] and not with_excluded:
            continue
        total += t["amount"]
    return total


def _evaluate(txns, dates, start, end, change):
    """Best explanation of a balance change between snapshot dates start and end.

    Tries every start/end shifted by up to SLACK_DAYS, with and without excluded rows (you may have excluded a
    transfer from reports; the money still moved) and pending rows (some banks count them in the balance).
    Returns (ok, recorded_sum, difference, tolerance) for the closest match.
    """
    s, e = _d(start), _d(end)
    core = txns[bisect_right(dates, start):bisect_right(dates, end)]
    gross = sum(abs(t["amount"]) for t in core if not t["pending"])
    tol = max(GAP_MIN, GAP_PCT * gross)
    nominal = _window_sum(txns, dates, start, end, False, False)
    best = (abs(change - nominal), nominal)
    for ds in range(-SLACK_DAYS, SLACK_DAYS + 1):
        lo = (s + timedelta(days=ds)).isoformat()
        for de in range(-SLACK_DAYS, SLACK_DAYS + 1):
            hi = (e + timedelta(days=de)).isoformat()
            if hi <= lo:
                continue
            for with_excluded in (False, True):
                for with_pending in (False, True):
                    total = _window_sum(txns, dates, lo, hi, with_excluded, with_pending)
                    if abs(change - total) < best[0] - 0.004:
                        best = (abs(change - total), total)
    recorded = round(best[1], 2)
    return best[0] <= tol, recorded, round(change - recorded, 2), round(tol, 2)


def balance_gaps(conn, acct, today):
    snaps = conn.execute("SELECT date, balance FROM balance_snapshots WHERE account_id=? ORDER BY date",
                         (acct["id"],)).fetchall()
    if len(snaps) < 2:
        return []
    # Top-level rows only: a split's parts add up to its parent (the split API enforces it), so counting the
    # parent once is the same money without double counting.
    txns = [dict(r) for r in conn.execute(
        "SELECT date, amount, pending, excluded FROM transactions WHERE account_id=? AND parent_id IS NULL ORDER BY date",
        (acct["id"],))]
    dates = [t["date"] for t in txns]
    settled = (today - timedelta(days=SETTLE_DAYS - 1)).isoformat()
    windows = []
    for a, b in zip(snaps, snaps[1:]):
        if b["date"] >= settled:
            break
        change = round(b["balance"] - a["balance"], 2)
        ok = _evaluate(txns, dates, a["date"], b["date"], change)[0]
        windows.append({"a": a, "b": b, "ok": ok})

    # Merge runs of neighbouring bad windows and judge the run as a whole. A transaction dated a few days past a
    # snapshot makes one window short and the next one long by the same amount; together they add up, so no flag.
    flags, run = [], []
    for w in windows + [{"ok": True, "end": True}]:
        if not w["ok"]:
            run.append(w)
            continue
        if run:
            a, b = run[0]["a"], run[-1]["b"]
            change = round(b["balance"] - a["balance"], 2)
            ok, recorded, diff, tol = _evaluate(txns, dates, a["date"], b["date"], change)
            if not ok:
                flags.append(_gap_flag(acct, a, b, change, recorded, diff))
            run = []
    return flags


def _gap_flag(acct, a, b, change, recorded, diff):
    start, end = _d(a["date"]), _d(b["date"])
    if diff < 0:
        likely = "Most likely money went out that isn't here, such as a purchase, fee or payment that never came through."
    else:
        likely = "Most likely money came in that isn't here (a deposit, refund or interest), or a charge was counted twice."
    return {
        "id": f"gap:{acct['id']}:{a['date']}:{b['date']}",
        "fingerprint": f"{a['balance']:.2f}|{b['balance']:.2f}|{recorded:.2f}",
        "kind": "balance_gap",
        "account_id": acct["id"],
        "start": a["date"], "end": b["date"],
        "start_balance": a["balance"], "end_balance": b["balance"],
        "expected_change": change, "recorded_change": recorded, "difference": diff,
        "title": f"About {_money(diff)} unaccounted for between {_label(start)} and {_label(end)}",
        "detail": (f"The balance went from {_money(a['balance'])} to {_money(b['balance'])} ({_signed(change)}), "
                   f"but the transactions recorded in between add up to {_signed(recorded)}. {likely}"),
    }


# ---------------------------------------------------------------- duplicates

STOPWORDS = {
    "POS", "PURCHASE", "DEBIT", "CREDIT", "CARD", "PAYMENT", "ONLINE", "THE", "AND", "WWW", "COM", "INC", "LLC",
    "ACH", "RECURRING", "CHECKCARD", "VISA", "MASTERCARD", "WITHDRAWAL", "DEPOSIT", "TRANSFER", "FROM", "WEB",
    "PPD", "TST", "SQU", "STORE", "PENDING", "AUTH", "DES", "INDN", "XXXX",
}


def _tokens(*texts):
    words = set()
    for text in texts:
        for w in re.sub(r"[^A-Z]+", " ", (text or "").upper()).split():
            if len(w) >= 3 and w not in STOPWORDS:
                words.add(w)
    return words


def _norm(text):
    return " ".join((text or "").upper().split())


def _similar_payee(a, b):
    if a["payee"] and a["payee"].lower() == (b["payee"] or "").lower():
        return True
    if a["merchant_hint"] and a["merchant_hint"].lower() == (b["merchant_hint"] or "").lower():
        return True
    return bool(_tokens(a["payee"], a["imported_payee"], a["merchant_hint"])
                & _tokens(b["payee"], b["imported_payee"], b["merchant_hint"]))


def _is_duplicate(a, b):
    """Same account and amount, dates close (checked by the caller). Is it one purchase recorded twice?"""
    if a["source"] != b["source"]:
        # A CSV row and a Plaid row (or one you typed in): two routes in, so the same purchase can arrive twice.
        return _similar_payee(a, b)
    if a["source"] == "plaid" and a["external_id"] and b["external_id"] and a["external_id"] != b["external_id"]:
        # Plaid occasionally re-issues a transaction under a new id. Two real coffees on one day look the same,
        # but they arrive together; a re-issued row turns up in a later sync. So: identical description, same
        # date, and fetched at least REISSUE_DAYS apart.
        apart = abs((datetime.fromisoformat(a["created_at"]) - datetime.fromisoformat(b["created_at"])).days)
        return a["date"] == b["date"] and _norm(a["imported_payee"]) == _norm(b["imported_payee"]) and apart >= REISSUE_DAYS
    # Same file source: the importer's row hash already keeps re-imports out, and identical rows inside one
    # statement are real (two coffees). Not flagged.
    return False


def _row(t):
    return {k: t[k] for k in ("id", "date", "amount", "payee", "imported_payee", "source", "pending")}


def duplicates(conn, account_ids):
    if not account_ids:
        return []
    marks = ",".join("?" * len(account_ids))
    rows = conn.execute(
        f"SELECT id, account_id, date, amount, payee, imported_payee, merchant_hint, source, external_id, pending, "
        f"created_at FROM transactions WHERE account_id IN ({marks}) AND parent_id IS NULL AND excluded=0 "
        f"AND source != 'split' AND amount != 0 ORDER BY account_id, amount, date, id", account_ids).fetchall()
    groups = defaultdict(list)
    for r in rows:
        groups[(r["account_id"], round(r["amount"], 2))].append(dict(r))
    flags, used = [], set()
    for (acct_id, amount), txns in groups.items():
        for i, a in enumerate(txns):
            if a["id"] in used:
                continue
            for b in txns[i + 1:]:
                if (_d(b["date"]) - _d(a["date"])).days > DUP_DAYS:
                    break
                if b["id"] in used or not _is_duplicate(a, b):
                    continue
                used.update((a["id"], b["id"]))
                lo, hi = sorted((a, b), key=lambda t: t["id"])
                flags.append({
                    "id": f"dup:{lo['id']}:{hi['id']}",
                    "fingerprint": f"{amount:.2f}|{lo['date']}|{hi['date']}",
                    "kind": "duplicate",
                    "account_id": acct_id,
                    "amount": amount,
                    "transactions": [_row(lo), _row(hi)],
                    "title": f"Possible duplicate: {lo['payee'] or lo['imported_payee']} {_money(amount)}",
                    "detail": _dup_detail(lo, hi),
                })
                break
    return flags


SOURCE_LABEL = {"plaid": "Plaid", "csv": "a file import", "ofx": "an OFX/QFX import", "manual": "added by hand"}


def _dup_detail(a, b):
    if a["source"] != b["source"]:
        how = (f"one came from {SOURCE_LABEL.get(a['source'], a['source'])} and the other from "
               f"{SOURCE_LABEL.get(b['source'], b['source'])}")
    else:
        how = "Plaid delivered it twice under different ids, days apart"
    when = _label(_d(a["date"])) if a["date"] == b["date"] else f"{_label(_d(a['date']))} and {_label(_d(b['date']))}"
    return (f"Two transactions for the same amount on {when}; {how}. If it's one purchase, exclude one of them so "
            f"it isn't counted twice.")


# ---------------------------------------------------------------- gone quiet

def _usual_gap(dates):
    """90th percentile of the gaps between active days, or None without enough history."""
    if len(dates) < RHYTHM_MIN_DATES:
        return None
    gaps = sorted((b - a).days for a, b in zip(dates, dates[1:]))
    return gaps[min(len(gaps) - 1, int(round(0.9 * (len(gaps) - 1))))]


def _activity(conn, acct):
    """(active days, oldest first, over the year before the newest one; newest activity date)."""
    if acct["type"] == "investment":
        rows = conn.execute("SELECT DISTINCT date FROM investment_transactions WHERE account_id=? AND type != 'valuation' "
                            "ORDER BY date", (acct["id"],)).fetchall()
        snap = conn.execute("SELECT MAX(date) FROM balance_snapshots WHERE account_id=?", (acct["id"],)).fetchone()[0]
    else:
        rows = conn.execute("SELECT DISTINCT date FROM transactions WHERE account_id=? AND parent_id IS NULL ORDER BY date",
                            (acct["id"],)).fetchall()
        snap = None
    days = [_d(r[0]) for r in rows]
    newest = max([d for d in (days[-1] if days else None, _d(snap) if snap else None) if d], default=None)
    if days:
        days = [d for d in days if d > days[-1] - timedelta(days=365)]
    return days, newest


def quiet(conn, acct, item, today):
    """A 'gone quiet' flag for one account, or None. Also returns what the UI shows as last activity."""
    days, newest = _activity(conn, acct)
    usual = _usual_gap(days)
    info = {"last_activity": newest.isoformat() if newest else None, "usual_gap_days": usual}
    reasons = []
    since = (today - newest).days if newest else None
    limit = None
    if usual is not None and since is not None:
        limit = min(QUIET_MAX_DAYS, max(QUIET_MIN_DAYS, QUIET_FACTOR * usual))
        if since > limit:
            rhythm = "every day or two" if usual <= 2 else f"at least every {usual} days"
            reasons.append(f"Nothing new since {_label(newest)} ({since} days), but this account usually has activity "
                           f"{rhythm}.")
    synced_days = None
    if item is not None:
        if item["last_synced_at"]:
            synced_days = (today - _d(item["last_synced_at"])).days
            if synced_days > SYNC_STALE_DAYS:
                reasons.append(f"Plaid last synced it {synced_days} days ago.")
        if item["last_error"] and reasons:
            reasons.append("The last sync reported an error: " + item["last_error"].split(" ", 1)[-1].rstrip(".") + ".")
    info["last_synced_days"] = synced_days
    if not reasons:
        return None, info
    if acct["source"] == "plaid":
        fix = "Try Sync on the Plaid panel; if nothing arrives, the connection may need attention."
    else:
        fix = "Import a newer file for this account so recent spending isn't missing from your totals."
    return {
        "id": f"quiet:{acct['id']}",
        "fingerprint": f"{info['last_activity']}|{item['last_synced_at'][:10] if item and item['last_synced_at'] else ''}",
        "kind": "quiet",
        "account_id": acct["id"],
        "last_activity": info["last_activity"],
        "days_since": since,
        "usual_gap_days": usual,
        "title": f"Gone quiet: nothing since {_label(newest)}" if newest else "Gone quiet",
        "detail": " ".join(reasons + [fix]),
    }, info


# ---------------------------------------------------------------- putting it together

def load_dismissed(conn):
    row = conn.execute("SELECT value FROM settings WHERE key=?", (DISMISSED_KEY,)).fetchone()
    try:
        data = json.loads(row["value"]) if row and row["value"] else {}
    except ValueError:
        data = {}
    return data if isinstance(data, dict) else {}


def _all_flags(conn, today):
    accts = [dict(r) for r in conn.execute(
        "SELECT a.id, a.name, a.institution, a.type, a.source, a.plaid_item_id FROM accounts a WHERE a.hidden=0 "
        "ORDER BY a.institution, a.type, a.name")]
    items = {r["item_id"]: dict(r) for r in conn.execute("SELECT item_id, last_synced_at, last_error FROM plaid_items")}
    statuses, flags = [], []
    for a in accts:
        item = items.get(a["plaid_item_id"]) if a["plaid_item_id"] else None
        reconnect = bool(item and needs_reconnect(item))
        own = []
        if not reconnect:
            # A connection that needs signing in again already says so on the Plaid panel; repeating it as
            # "gone quiet" or "missing transactions" would just be the same news twice.
            if a["type"] != "investment":  # values move with the market, so balances can't be reconciled
                own += balance_gaps(conn, a, today)
            q, info = quiet(conn, a, item, today)
            if q:
                own.append(q)
        else:
            info = quiet(conn, a, None, today)[1]
        flags += own
        statuses.append({
            "id": a["id"], "name": a["name"], "institution": a["institution"], "type": a["type"], "source": a["source"],
            "reconnect": reconnect, "last_activity": info["last_activity"], "usual_gap_days": info["usual_gap_days"],
            "last_synced_at": item["last_synced_at"] if item else None,
        })
    flags += duplicates(conn, [a["id"] for a in accts if a["type"] != "investment"])
    return statuses, flags


def report(conn, today=None):
    today = today or date.today()
    statuses, flags = _all_flags(conn, today)
    dismissed = load_dismissed(conn)
    visible = [f for f in flags if dismissed.get(f["id"]) != f["fingerprint"]]
    by_acct = defaultdict(list)
    for f in visible:
        by_acct[f["account_id"]].append(f["id"])
    for s in statuses:
        s["flags"] = by_acct.get(s["id"], [])
        s["status"] = "reconnect" if s["reconnect"] else "review" if s["flags"] else "ok"
    kinds = defaultdict(set)
    for f in visible:
        kinds[f["kind"]].add(f["account_id"])
    return {
        "accounts": statuses,
        "flags": visible,
        "dismissed_count": len(flags) - len(visible),
        "summary": {
            "needs_review": sum(s["status"] == "review" for s in statuses),
            "needs_reconnect": sum(s["status"] == "reconnect" for s in statuses),
            "missing_accounts": len(kinds["balance_gap"] | kinds["quiet"]),
            "balance_gap_accounts": len(kinds["balance_gap"]),
            "quiet_accounts": len(kinds["quiet"]),
            "duplicates": sum(f["kind"] == "duplicate" for f in visible),
        },
    }


def dismiss(conn, flag_id, today=None):
    """Hide one flag until its numbers change. Returns False if no such flag is showing."""
    _, flags = _all_flags(conn, today or date.today())
    current = {f["id"]: f["fingerprint"] for f in flags}
    if flag_id not in current:
        return False
    # Forget dismissals of flags that no longer exist, so the setting doesn't grow forever.
    kept = {k: v for k, v in load_dismissed(conn).items() if k in current}
    kept[flag_id] = current[flag_id]
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (DISMISSED_KEY, json.dumps(kept)))
    return True


def restore(conn):
    conn.execute("DELETE FROM settings WHERE key=?", (DISMISSED_KEY,))
