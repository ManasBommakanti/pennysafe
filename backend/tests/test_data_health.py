"""Data health checks. Every account, payee and amount here is invented."""
from datetime import date, timedelta

import config
from db import connect

TODAY = date.today()


def ago(n):
    return (TODAY - timedelta(days=n)).isoformat()


def _db():
    return connect(config.DB_PATH)


def _acct(conn, name, typ="checking", source="csv", hidden=0, plaid_item_id=None):
    cur = conn.execute("INSERT INTO accounts (name, institution, type, source, hidden, plaid_item_id) VALUES (?,?,?,?,?,?)",
                       (name, "Example Bank", typ, source, hidden, plaid_item_id))
    conn.commit()
    return cur.lastrowid


def _tx(conn, acct, d, amount, payee="Corner Bakery", imported=None, source="csv", external_id=None, pending=0,
        excluded=0, created_at=None, import_id=None):
    cur = conn.execute(
        "INSERT INTO transactions (account_id, date, amount, payee, imported_payee, source, external_id, pending, excluded, "
        "import_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?, COALESCE(?, datetime('now')))",
        (acct, d, amount, payee, imported if imported is not None else payee.upper(), source, external_id, pending,
         excluded, import_id, created_at))
    conn.commit()
    return cur.lastrowid


def _snap(conn, acct, d, bal):
    conn.execute("INSERT INTO balance_snapshots (account_id, date, balance) VALUES (?,?,?)", (acct, d, bal))
    conn.commit()


def _report(client):
    r = client.get("/api/data-health")
    assert r.status_code == 200
    return r.get_json()


def _flags(report, kind, acct=None):
    return [f for f in report["flags"] if f["kind"] == kind and (acct is None or f["account_id"] == acct)]


def test_balance_gap_is_found_and_sized(client):
    conn = _db()
    a = _acct(conn, "Everyday Checking")
    _snap(conn, a, ago(30), 1000.00)
    _snap(conn, a, ago(20), 900.00)
    _tx(conn, a, ago(25), -30.00)
    _tx(conn, a, ago(22), -26.90, payee="Maple Hardware")
    rep = _report(client)
    [gap] = _flags(rep, "balance_gap", a)
    assert gap["expected_change"] == -100.00
    assert gap["recorded_change"] == -56.90
    assert gap["difference"] == -43.10
    assert (gap["start"], gap["end"]) == (ago(30), ago(20))
    assert "$43.10" in gap["title"]
    status = next(s for s in rep["accounts"] if s["id"] == a)
    assert status["status"] == "review" and gap["id"] in status["flags"]
    assert rep["summary"]["balance_gap_accounts"] == 1


def test_no_flag_when_transactions_explain_the_change(client):
    conn = _db()
    a = _acct(conn, "Everyday Checking")
    _snap(conn, a, ago(30), 1000.00)
    _snap(conn, a, ago(20), 900.00)
    _snap(conn, a, ago(10), 650.00)
    _tx(conn, a, ago(25), -60.00)
    # The bank counted this one in the earlier balance but dated it the day after the snapshot.
    _tx(conn, a, ago(19), -40.00, payee="Juniper Gas")
    # A transfer you excluded from reports still left the account.
    _tx(conn, a, ago(15), -250.00, payee="Transfer To Savings", excluded=1)
    assert _flags(_report(client), "balance_gap") == []


def test_pending_transactions_do_not_cause_false_flags(client):
    conn = _db()
    counted = _acct(conn, "Bank That Counts Pending")
    _snap(conn, counted, ago(30), 500.00)
    _snap(conn, counted, ago(10), 375.00)
    _tx(conn, counted, ago(20), -100.00)
    _tx(conn, counted, ago(11), -25.00, payee="Lakeside Diner", pending=1)
    ignored = _acct(conn, "Bank That Ignores Pending")
    _snap(conn, ignored, ago(30), 500.00)
    _snap(conn, ignored, ago(10), 400.00)
    _tx(conn, ignored, ago(20), -100.00)
    _tx(conn, ignored, ago(11), -25.00, payee="Lakeside Diner", pending=1)
    # Today's snapshot is ahead of a purchase that hasn't arrived yet: too early to judge.
    _snap(conn, ignored, ago(0), 380.00)
    assert _flags(_report(client), "balance_gap") == []


def test_adjacent_bad_windows_that_cancel_out_are_not_flagged(client):
    conn = _db()
    a = _acct(conn, "Everyday Checking")
    _snap(conn, a, ago(40), 800.00)
    _snap(conn, a, ago(30), 700.00)
    _snap(conn, a, ago(20), 700.00)
    _tx(conn, a, ago(25), -100.00, payee="Late Posting Utility")  # five days late: wrong window, right total
    assert _flags(_report(client), "balance_gap") == []


def test_csv_plaid_duplicate_found_but_genuine_repeats_are_not(client):
    conn = _db()
    card = _acct(conn, "Rewards Card", typ="credit", source="plaid")
    csv_id = _tx(conn, card, ago(6), -42.18, payee="Lantern Books", imported="LANTERN BOOKS #0412 RIVERTON", source="csv")
    plaid_id = _tx(conn, card, ago(5), -42.18, payee="Lantern Books", imported="Lantern Books", source="plaid",
                   external_id="tx-invented-1")
    # Two real coffees on one day, from one file.
    _tx(conn, card, ago(8), -4.50, payee="Blue Heron Coffee", source="csv", import_id=None)
    _tx(conn, card, ago(8), -4.50, payee="Blue Heron Coffee", source="csv", import_id=None)
    # Two real coffees on one day from Plaid, fetched in the same sync.
    _tx(conn, card, ago(9), -3.75, payee="Blue Heron Coffee", source="plaid", external_id="tx-invented-2")
    _tx(conn, card, ago(9), -3.75, payee="Blue Heron Coffee", source="plaid", external_id="tx-invented-3")
    # Same amount, different shops, different sources: not a duplicate.
    _tx(conn, card, ago(12), -20.00, payee="Pine Street Florist", source="csv")
    _tx(conn, card, ago(12), -20.00, payee="Harbor Car Wash", source="plaid", external_id="tx-invented-4")
    rep = _report(client)
    [dup] = _flags(rep, "duplicate")
    assert sorted(t["id"] for t in dup["transactions"]) == sorted([csv_id, plaid_id])
    assert dup["amount"] == -42.18
    assert "external_id" not in dup["transactions"][0]

    # Excluding one of them (the existing transaction API) resolves it.
    assert client.patch(f"/api/transactions/{plaid_id}", json={"excluded": True}).status_code == 200
    assert _flags(_report(client), "duplicate") == []


def test_plaid_reissued_transaction_is_a_duplicate(client):
    conn = _db()
    a = _acct(conn, "Everyday Checking", source="plaid")
    _tx(conn, a, ago(10), -64.00, payee="Northside Grocer", source="plaid", external_id="tx-old", created_at=f"{ago(10)} 12:00:00")
    _tx(conn, a, ago(10), -64.00, payee="Northside Grocer", source="plaid", external_id="tx-new", created_at=f"{ago(4)} 12:00:00")
    assert len(_flags(_report(client), "duplicate")) == 1


def test_quiet_account_flagged_and_active_one_is_not(client):
    conn = _db()
    stale = _acct(conn, "Travel Card", typ="credit")
    active = _acct(conn, "Everyday Checking")
    for n in range(100, 29, -7):  # weekly, then nothing for 30 days
        _tx(conn, stale, ago(n), -15.00)
    for n in range(100, 1, -7):  # weekly, latest two days ago
        _tx(conn, active, ago(n), -15.00)
    rep = _report(client)
    [q] = _flags(rep, "quiet")
    assert q["account_id"] == stale
    assert q["days_since"] == 30 and q["usual_gap_days"] == 7
    assert "Import a newer file" in q["detail"]
    statuses = {s["id"]: s for s in rep["accounts"]}
    assert statuses[active]["status"] == "ok" and statuses[active]["last_activity"] == ago(2)
    assert rep["summary"]["quiet_accounts"] == 1


def test_needs_reconnect_is_reported_once(client):
    conn = _db()
    conn.execute("INSERT INTO plaid_items (item_id, access_token, institution_name, last_synced_at, last_error) "
                 "VALUES ('item-invented', 'x', 'Example Savings Bank', ?, 'ITEM_LOGIN_REQUIRED the login details changed')",
                 (f"{ago(40)} 08:00:00",))
    a = _acct(conn, "High Yield Savings", typ="savings", source="plaid", plaid_item_id="item-invented")
    for n in range(120, 39, -7):
        _tx(conn, a, ago(n), 5.00, payee="Interest")
    rep = _report(client)
    status = next(s for s in rep["accounts"] if s["id"] == a)
    assert status["status"] == "reconnect"
    assert _flags(rep, "quiet") == []
    assert rep["summary"]["needs_reconnect"] == 1
    assert "item-invented" not in client.get("/api/data-health").get_data(as_text=True)


def test_dismissed_flag_stays_hidden_until_numbers_change(client):
    conn = _db()
    a = _acct(conn, "Everyday Checking")
    _snap(conn, a, ago(30), 1000.00)
    _snap(conn, a, ago(20), 900.00)
    tid = _tx(conn, a, ago(25), -30.00)
    [gap] = _flags(_report(client), "balance_gap")

    r = client.post("/api/data-health/dismiss", json={"id": gap["id"]})
    assert r.status_code == 200
    rep = r.get_json()
    assert _flags(rep, "balance_gap") == [] and rep["dismissed_count"] == 1
    assert next(s for s in rep["accounts"] if s["id"] == a)["status"] == "ok"
    assert _flags(_report(client), "balance_gap") == []
    assert client.post("/api/data-health/dismiss", json={"id": "gap:nope"}).status_code == 404

    # A transaction changes, so the gap is a different size: the flag comes back.
    conn.execute("UPDATE transactions SET amount=-50.00 WHERE id=?", (tid,))
    conn.commit()
    [back] = _flags(_report(client), "balance_gap")
    assert back["difference"] == -50.00

    client.post("/api/data-health/dismiss", json={"id": back["id"]})
    rep = client.post("/api/data-health/restore").get_json()
    assert len(_flags(rep, "balance_gap")) == 1 and rep["dismissed_count"] == 0


def test_investment_and_hidden_accounts_are_skipped(client):
    conn = _db()
    brokerage = _acct(conn, "Brokerage", typ="investment")
    _snap(conn, brokerage, ago(30), 10000.00)
    _snap(conn, brokerage, ago(20), 10850.00)  # the market moved; no transactions explain it, and that's fine
    hidden = _acct(conn, "Old Closed Card", typ="credit", hidden=1)
    _snap(conn, hidden, ago(30), -100.00)
    _snap(conn, hidden, ago(20), -300.00)
    for n in range(100, 29, -7):
        _tx(conn, hidden, ago(n), -12.00)
    rep = _report(client)
    assert rep["flags"] == []
    assert [s["id"] for s in rep["accounts"]] == [brokerage]
    assert rep["summary"]["needs_review"] == 0
