"""Monthly spending stats, People page payments, and deleting several rules at once. All data is invented."""
from datetime import date, timedelta

from services.analytics import add_months, month_start


def _cat(client, name):
    return next(c["id"] for c in client.get("/api/categories").get_json() if c["name"] == name)


def _txn(client, acct, day, amount, payee, category=None):
    body = {"account_id": acct, "date": day.isoformat(), "amount": amount, "payee": payee}
    if category:
        body["category_id"] = _cat(client, category)
    assert client.post("/api/transactions", json=body).status_code == 201


def _account(client):
    return client.post("/api/accounts", json={"name": "Checking", "type": "checking"}).get_json()["id"]


def test_monthly_spending_by_category_covers_full_months_only(client):
    acct = _account(client)
    this_month = month_start(date.today())
    last, before = add_months(this_month, -1), add_months(this_month, -2)
    _txn(client, acct, last + timedelta(days=2), -1200.0, "Example Property Co", "Rent & Mortgage")
    _txn(client, acct, last + timedelta(days=4), -80.0, "Corner Market", "Groceries")
    _txn(client, acct, last + timedelta(days=5), 20.0, "Corner Market", "Groceries")  # a refund nets out
    _txn(client, acct, before + timedelta(days=3), -60.0, "Corner Market", "Groceries")
    _txn(client, acct, last + timedelta(days=6), 3000.0, "Example Corp Payroll", "Paycheck")  # income: not spending
    _txn(client, acct, this_month, -999.0, "Corner Market", "Groceries")  # this month isn't finished: left out

    body = client.get("/api/spending/monthly?months=3").get_json()
    assert [m["month"] for m in body["months"]] == [
        add_months(this_month, -i).strftime("%Y-%m") for i in (3, 2, 1)]
    rent, groceries = str(_cat(client, "Rent & Mortgage")), str(_cat(client, "Groceries"))
    assert body["months"][2]["by_category"] == {rent: 1200.0, groceries: 60.0}
    assert body["months"][1]["by_category"] == {groceries: 60.0}
    assert body["months"][0]["by_category"] == {}
    assert body["end"] == (this_month - timedelta(days=1)).isoformat()
    for bad in ("1", "37", "abc"):
        assert client.get(f"/api/spending/monthly?months={bad}").status_code == 400


def test_people_lists_each_payment_for_stats(client):
    acct = _account(client)
    day = date.today().replace(day=1)
    _txn(client, acct, day, -40.0, "Zelle to Jordan Example")
    _txn(client, acct, day, 25.0, "Zelle from Jordan Example")
    _txn(client, acct, day, -9.0, "Corner Market")  # not a person-to-person payment
    pays = client.get("/api/people").get_json()["payments"]
    assert sorted(p["amount"] for p in pays) == [-40.0, 25.0]
    assert {"date", "amount", "payee", "category_id"} <= set(pays[0])


def test_bulk_delete_rules(client):
    groceries = _cat(client, "Groceries")
    ids = [client.post("/api/rules?apply=0", json={"conditions": [{"field": "payee", "op": "is", "value": f"Shop {i}"}],
                                                    "actions": [{"field": "category", "value": groceries}]}).get_json()["id"]
           for i in range(3)]
    acct = _account(client)
    _txn(client, acct, date.today(), -5.0, "Shop 0")
    r = client.post("/api/rules/bulk-delete", json={"ids": ids[:2]}).get_json()
    assert r["deleted"] == 2
    left = {x["id"] for x in client.get("/api/rules").get_json()}
    assert ids[2] in left and not set(ids[:2]) & left
    for bad in ({}, {"ids": []}, {"ids": ["1"]}, {"ids": [True]}):
        assert client.post("/api/rules/bulk-delete", json=bad).status_code == 400


def test_income_breakdown_and_monthly_income(client):
    acct = _account(client)
    this_month = month_start(date.today())
    last = add_months(this_month, -1)
    _txn(client, acct, last + timedelta(days=1), 3000.0, "Example Corp Payroll", "Paycheck")
    _txn(client, acct, last + timedelta(days=15), 3000.0, "Example Corp Payroll", "Paycheck")
    _txn(client, acct, last + timedelta(days=20), 12.5, "Sample Savings Bank", "Interest")
    _txn(client, acct, last + timedelta(days=3), -50.0, "Corner Market", "Groceries")  # spending: not income

    body = client.get(f"/api/income?start={last.isoformat()}&end={(this_month - timedelta(days=1)).isoformat()}").get_json()
    assert body["total"] == 6012.5
    assert [(c["name"], c["amount"], c["count"]) for c in body["categories"]] == [("Paycheck", 6000.0, 2), ("Interest", 12.5, 1)]
    assert all(c["prev_amount"] == 0 for c in body["categories"])

    pay = _cat(client, "Paycheck")
    detail = client.get(f"/api/categories/{pay}/detail?start={last.isoformat()}&end={(this_month - timedelta(days=1)).isoformat()}").get_json()
    assert detail["merchants"] == [{"payee": "Example Corp Payroll", "count": 2, "total": 6000.0}]
    assert detail["trend"][-1]["amount"] == 6000.0

    monthly = client.get("/api/income/monthly?months=2").get_json()["months"]
    assert monthly[-1]["by_category"] == {str(pay): 6000.0, str(_cat(client, "Interest")): 12.5}
    assert client.get("/api/income?start=2026-13-01").status_code == 400
