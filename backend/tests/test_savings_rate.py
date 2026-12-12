"""Monthly savings rate: income - spending plus 401(k) payroll contributions. Invented data only."""
import config
from db import connect
from services.analytics import savings_rate


def _setup(client):
    client.get("/api/accounts")  # first request creates and seeds the database
    conn = connect(config.DB_PATH)
    cats = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM categories")}
    return conn, cats


def _account(conn, name, typ="checking", subtype=None, hidden=0):
    cur = conn.execute("INSERT INTO accounts (name, type, subtype, hidden) VALUES (?, ?, ?, ?)", (name, typ, subtype, hidden))
    return cur.lastrowid


def _txn(conn, acct, day, amount, cat_id, payee="Test payee", excluded=0):
    conn.execute("INSERT INTO transactions (account_id, date, amount, imported_payee, payee, category_id, excluded) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?)", (acct, day, amount, payee, payee, cat_id, excluded))


def _contrib(conn, acct, day, amount, description="CONTRIBUTION"):
    conn.execute("INSERT INTO investment_transactions (account_id, date, type, amount, description) VALUES (?, ?, 'contribution', ?, ?)",
                 (acct, day, amount, description))


def _by_month(conn, end="2026-06-30"):
    conn.commit()
    return {m["month"]: m for m in savings_rate(conn, end)}


def test_normal_month(client):
    conn, c = _setup(client)
    chk = _account(conn, "Everyday Checking")
    _txn(conn, chk, "2026-06-01", 4000, c["Paycheck"], "Northwind Payroll")
    _txn(conn, chk, "2026-06-05", -1500, c["Rent & Mortgage"], "Maple Court Apartments")
    _txn(conn, chk, "2026-06-09", -500, c["Groceries"], "Corner Market")
    _txn(conn, chk, "2026-06-10", 100, c["Groceries"], "Corner Market")  # refund nets out
    _txn(conn, chk, "2026-06-12", -999, c["Groceries"], "Ignored Co", excluded=1)
    m = _by_month(conn)["2026-06"]
    assert m["income"] == 4000 and m["spending"] == 1900
    assert m["saved"] == 2100 and m["rate"] == round(2100 / 4000, 4)
    assert m["payroll_retirement"] == 0 and m["kept"] == 2100


def test_401k_payroll_contribution_raises_rate(client):
    conn, c = _setup(client)
    chk = _account(conn, "Everyday Checking")
    k401 = _account(conn, "Work 401k", "investment", "401k")
    _txn(conn, chk, "2026-06-01", 4000, c["Paycheck"])
    _txn(conn, chk, "2026-06-05", -3000, c["Rent & Mortgage"])
    _contrib(conn, k401, "2026-06-01", 1000)                       # payroll deferral + match
    _contrib(conn, k401, "2026-06-02", 50000, "ROLLOVER CASH")    # old savings moving in: not new saving
    m = _by_month(conn)["2026-06"]
    assert m["payroll_retirement"] == 1000
    assert m["saved"] == 2000
    assert m["rate"] == round(2000 / 5000, 4)   # 40%, up from 25% without the 401(k)
    assert m["to_investments"] == 0


def test_transfer_to_brokerage_is_not_spending(client):
    conn, c = _setup(client)
    chk = _account(conn, "Everyday Checking")
    brk = _account(conn, "Taxable Brokerage", "investment", "brokerage")
    _txn(conn, chk, "2026-06-01", 5000, c["Paycheck"])
    _txn(conn, chk, "2026-06-03", -2000, c["Rent & Mortgage"])
    _txn(conn, chk, "2026-06-04", -1500, c["Investments"], "Transfer to brokerage")
    _contrib(conn, brk, "2026-06-05", 1500, "Electronic Funds Transfer Received")
    m = _by_month(conn)["2026-06"]
    assert m["spending"] == 2000
    assert m["rate"] == round(3000 / 5000, 4)
    assert m["to_investments"] == 1500 and m["kept"] == 1500 and m["payroll_retirement"] == 0


def test_month_without_income_is_none(client):
    conn, c = _setup(client)
    chk = _account(conn, "Everyday Checking")
    _txn(conn, chk, "2026-05-01", 4000, c["Paycheck"])
    _txn(conn, chk, "2026-05-10", -1000, c["Groceries"])
    _txn(conn, chk, "2026-06-10", -800, c["Groceries"])  # spending, but no paycheck yet
    ms = _by_month(conn)
    assert ms["2026-06"]["rate"] is None
    assert ms["2026-01"]["rate"] is None and ms["2026-01"]["rate_3mo"] is None  # no data at all, never 0%
    assert ms["2026-05"]["rate"] == 0.75
    assert ms["2026-06"]["rate_3mo"] == 0.75  # the rolling rate skips months without a rate
    assert len(ms) == 12 and min(ms) == "2025-07"


def test_rolling_rate_sums_dollars(client):
    conn, c = _setup(client)
    chk = _account(conn, "Everyday Checking")
    _txn(conn, chk, "2026-05-01", 1000, c["Paycheck"])
    _txn(conn, chk, "2026-05-02", -1000, c["Groceries"])   # 0%
    _txn(conn, chk, "2026-06-01", 3000, c["Paycheck"])
    _txn(conn, chk, "2026-06-02", -1500, c["Groceries"])   # 50%
    m = _by_month(conn)["2026-06"]
    assert m["rate_3mo"] == round(1500 / 4000, 4)


def test_hidden_accounts_left_out(client):
    conn, c = _setup(client)
    chk = _account(conn, "Everyday Checking")
    old = _account(conn, "Closed Checking", hidden=1)
    old401 = _account(conn, "Old Job 401k", "investment", "401k", hidden=1)
    _txn(conn, chk, "2026-06-01", 4000, c["Paycheck"])
    _txn(conn, chk, "2026-06-05", -1000, c["Rent & Mortgage"])
    _txn(conn, old, "2026-06-06", 9000, c["Paycheck"])
    _txn(conn, old, "2026-06-07", -2000, c["Groceries"])
    _contrib(conn, old401, "2026-06-01", 700)
    m = _by_month(conn)["2026-06"]
    assert m["income"] == 4000 and m["spending"] == 1000 and m["payroll_retirement"] == 0
    assert m["rate"] == 0.75


def test_summary_includes_savings_rate(client):
    r = client.get("/api/summary?start=2026-06-01&end=2026-06-30").get_json()
    assert len(r["savings_rate"]) == 12 and r["savings_rate"][-1]["month"] == "2026-06"
    assert all(m["rate"] is None for m in r["savings_rate"])
