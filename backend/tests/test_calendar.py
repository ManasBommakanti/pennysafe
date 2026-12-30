"""Bills and cash flow calendar. Invented accounts, payees and amounts."""
from datetime import date, timedelta

from services.analytics import add_months
from services.calendar import occurrences


def test_monthly_dates_keep_the_day_and_clamp_short_months():
    item = {"last_date": "2026-01-31", "cadence": "monthly"}
    assert occurrences(item, date(2026, 4, 30)) == [date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30)]
    assert occurrences({"last_date": "2026-01-02", "cadence": "biweekly"}, date(2026, 2, 1)) == [
        date(2026, 1, 16), date(2026, 1, 30)]


def _setup(client):
    checking = client.post("/api/accounts", json={"name": "Test Checking", "type": "checking", "balance": 1000.0}).get_json()["id"]
    card = client.post("/api/accounts", json={"name": "Test Card", "type": "credit", "balance": -200.0}).get_json()["id"]
    today = date.today()
    this = today.replace(day=1)
    # Rent on the 3rd and a card subscription on the 9th of each of the last 6 months (only ones on or before today).
    for i in range(6):
        m = add_months(this, -i)
        for acct, day, amt, payee in [(checking, 3, -1500.0, "Example Apartments"), (card, 9, -12.0, "Example Stream")]:
            d = m.replace(day=day)
            if d <= today:
                client.post("/api/transactions", json={"account_id": acct, "date": d.isoformat(), "amount": amt, "payee": payee})
    # A paycheck every 14 days, most recently 3 days ago.
    for i in range(8):
        d = today - timedelta(days=3 + 14 * i)
        client.post("/api/transactions", json={"account_id": checking, "date": d.isoformat(), "amount": 2000.0, "payee": "Example Corp"})
    return checking, card


def test_next_month_shows_expected_bills_and_balance_line(client):
    checking, card = _setup(client)
    today = date.today()
    nxt = add_months(today.replace(day=1), 1)
    cal = client.get(f"/api/calendar?month={nxt:%Y-%m}").get_json()

    rent = [e for e in cal["events"] if e["payee"] == "Example Apartments"]
    assert [(e["day"], e["amount"], e["status"], e["counted"]) for e in rent] == [
        (nxt.replace(day=3).isoformat(), -1500.0, "expected", True)]
    stream = next(e for e in cal["events"] if e["payee"] == "Example Stream")
    assert stream["account_name"] == "Test Card" and stream["counted"] is False  # card bills aren't in the checking line
    assert {a["name"]: a["selected"] for a in cal["accounts"]} == {"Test Checking": True, "Test Card": False}

    # The line starts from today's checking balance and changes only on counted bills and paychecks, so its last day
    # equals the start plus every counted event from today through the end of next month.
    this_month = client.get(f"/api/calendar?month={today:%Y-%m}").get_json()
    to_come = [e for c in (this_month, cal) for e in c["events"] if e["status"] != "paid" and e["counted"]]
    assert cal["start_balance"] == 1000.0
    assert cal["days"][0]["date"] == nxt.isoformat() and len(cal["days"]) == len({d["date"] for d in cal["days"]})
    assert cal["days"][-1]["balance"] == round(1000.0 + sum(e["amount"] for e in to_come), 2)
    assert cal["low"]["balance"] == min(d["balance"] for d in cal["days"])


def test_this_month_shows_paid_items_and_picked_accounts(client):
    checking, card = _setup(client)
    today = date.today()
    cal = client.get(f"/api/calendar?month={today:%Y-%m}&accounts={checking},{card}").get_json()
    paid = {(e["payee"], e["day"]) for e in cal["events"] if e["status"] == "paid"}
    assert ("Example Corp", (today - timedelta(days=3)).isoformat()) in paid or today.day <= 3
    assert cal["start_balance"] == 800.0  # both accounts picked: 1000 checking + (-200) card
    assert all(e["counted"] for e in cal["events"] if e["status"] != "paid")
    assert cal["days"][0]["date"] == today.isoformat()


def test_past_month_has_no_line_and_bad_month_is_rejected(client):
    _setup(client)
    past = add_months(date.today().replace(day=1), -2)
    cal = client.get(f"/api/calendar?month={past:%Y-%m}").get_json()
    assert cal["days"] == [] and cal["low"] is None
    assert all(e["status"] == "paid" for e in cal["events"])
    assert client.get("/api/calendar?month=2026-13").status_code == 400


def test_renamed_payee_continues_the_bill(client):
    """The bank starts writing the landlord's name differently: the new payment pays the bill, it isn't late."""
    checking = client.post("/api/accounts", json={"name": "Test Checking", "type": "checking", "balance": 500.0}).get_json()["id"]
    cats = {c["name"]: c["id"] for c in client.get("/api/categories").get_json() if c["kind"] == "expense"}
    rent_cat, other_cat = list(cats.values())[:2]
    # Dates count back from today, not from the 1st: a bill last paid early last month has stopped being
    # "active" by the end of this month, which made this test fail on the last days of every month.
    today = date.today()
    last_month = today - timedelta(days=20)                          # the newest payment, under the new name

    def pay(d, payee, amt, cat):
        client.post("/api/transactions", json={"account_id": checking, "date": d.isoformat(), "amount": amt, "payee": payee, "category_id": cat})

    for i in range(1, 6):  # five months under the old name before that
        m = last_month - timedelta(days=30 * i)
        pay(m, "Sample Towers Rent", -1200.0, rent_cat)
        pay(m + timedelta(days=3), "Acme Gym", -40.0, rent_cat)        # same category, different amount
        pay(m + timedelta(days=5), "Acme Storage", -1200.0, rent_cat)  # same amount, paid alongside: a separate bill
    pay(last_month, "Sample Towers", -1200.0, rent_cat)              # the new name
    pay(last_month, "Acme Bistro", -1200.0, other_cat)              # same amount, other category

    rec = {r["payee"]: r for r in client.get("/api/recurring").get_json()}
    rent = rec["Sample Towers Rent"]
    assert rent["aliases"] == ["Sample Towers"] and rent["last_date"] == last_month.isoformat() and rent["count"] == 6
    assert rec["Acme Storage"]["aliases"] == [] and rec["Acme Gym"]["aliases"] == []

    cal = client.get(f"/api/calendar?month={last_month:%Y-%m}").get_json()
    paid = [(e["payee"], e["date"], e["status"]) for e in cal["events"] if e["payee"] == "Sample Towers Rent"]
    assert paid == [("Sample Towers Rent", last_month.isoformat(), "paid")]
