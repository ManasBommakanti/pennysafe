import io
import json
from datetime import date, timedelta

from services.importers import parse_file
from services.normalize import clean_payee
from services.rules import apply_rules, rank_rules

CHASE_CARD = b"""Transaction Date,Post Date,Description,Category,Type,Amount,Memo
11/03/2025,11/04/2025,STARBUCKS STORE 12345 SEATTLE WA,Food & Drink,Sale,-5.75,
11/03/2025,11/04/2025,STARBUCKS STORE 12345 SEATTLE WA,Food & Drink,Sale,-5.75,
11/02/2025,11/03/2025,UBER *EATS PENDING,Travel,Sale,-24.10,
11/01/2025,11/01/2025,Payment Thank You-Mobile,,Payment,500.00,
"""
CHASE_BANK = b"""Details,Posting Date,Description,Amount,Type,Balance,Check or Slip #
DEBIT,11/05/2025,"CHASE CREDIT CRD AUTOPAY PPD ID: 1000000001",-500.00,LOAN_PMT,1500.00,,
CREDIT,11/01/2025,"ACME PAYROLL PPD ID: 1",2000.00,ACH_CREDIT,2000.00,,
"""
CAPONE = b"""Transaction Date,Posted Date,Card No.,Description,Category,Debit,Credit
2025-11-03,2025-11-04,3307,COSTCO WHSE #1234,Merchandise,120.50,
2025-11-01,2025-11-01,3307,CAPITAL ONE MOBILE PYMT,Payment/Credit,,300.00
"""
OFX = b"""OFXHEADER:100
<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><BANKACCTFROM><ACCTID>123456789<ACCTTYPE>CHECKING</BANKACCTFROM>
<BANKTRANLIST>
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20251102120000<TRNAMT>-42.10<FITID>A1<NAME>TRADER JOE S #558</STMTTRN>
<STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20251101<TRNAMT>1000.00<FITID>A2<NAME>PAYROLL</STMTTRN>
</BANKTRANLIST><LEDGERBAL><BALAMT>2500.00<DTASOF>20251103</LEDGERBAL></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>
"""


def test_clean_payee():
    assert clean_payee("SQ *BLUE BOTTLE COFFEE 1234 OAKLAND CA") == "Blue Bottle Coffee"
    assert clean_payee("UBER *EATS PENDING") == "Uber Eats"
    assert clean_payee("UBER *TRIP HELP.UBER.COM CA") == "Uber"
    assert clean_payee("Zelle payment to John Smith JPM99b1xyz") == "Zelle to John Smith"
    assert clean_payee("TST* RUBIROSA NEW YORK NY") == clean_payee("TST* RUBIROSA AUSTIN TX") == "Rubirosa"


def test_parse_chase_card():
    p = parse_file("Chase1234_Activity.CSV", CHASE_CARD)
    assert p["format"] == "chase_card"
    assert p["meta"]["mask"] == "1234"
    assert [r["amount"] for r in p["rows"]] == [-5.75, -5.75, -24.10, 500.0]
    assert p["rows"][3]["bank_category"] == "Payment"


def test_parse_chase_bank_balance():
    p = parse_file("x.csv", CHASE_BANK)
    assert p["format"] == "chase_bank"
    assert p["meta"]["ending_balance"] == 1500.0
    assert p["meta"]["ending_balance_date"] == "2025-11-05"


def test_parse_capone_signs():
    p = parse_file("x.csv", CAPONE)
    assert p["format"] == "capone_card"
    assert [r["amount"] for r in p["rows"]] == [-120.5, 300.0]
    assert p["meta"]["mask"] == "3307"


def test_parse_ofx():
    p = parse_file("x.qfx", OFX)
    assert p["format"] == "ofx"
    assert [(r["date"], r["amount"], r["external_id"]) for r in p["rows"]] == [
        ("2025-11-02", -42.10, "A1"), ("2025-11-01", 1000.0, "A2")]
    assert p["meta"]["ending_balance"] == 2500.0
    assert p["meta"]["mask"] == "6789"


def test_generic_needs_mapping_then_parses():
    data = b"When,What,How much\n01/02/2026,LYFT RIDE,18.40\n"
    p = parse_file("card.csv", data)
    assert p["format"] == "generic" and p["rows"] == []
    p = parse_file("card.csv", data, {"date": 0, "description": 1, "amount": 2, "flip": True})
    assert p["rows"][0]["amount"] == -18.40


def test_specific_rule_wins_over_broad():
    rules = rank_rules([
        {"id": 2, "stage": "default", "origin": "user", "conditions": [{"field": "payee", "op": "is", "value": "Catan"}],
         "actions": [{"field": "category", "value": 2}]},
        {"id": 1, "stage": "default", "origin": "user", "conditions": [{"field": "payee", "op": "contains", "value": "cat"}],
         "actions": [{"field": "category", "value": 1}]},
    ])
    txn = {"payee": "Catan", "amount": -10}
    apply_rules(txn, rules)
    assert txn["category_id"] == 2
    locked = {"payee": "Catan", "amount": -10, "category_id": 9, "category_locked": 1}
    apply_rules(locked, rules)
    assert locked["category_id"] == 9


def test_outflow_condition():
    rule = {"id": 1, "stage": "default", "conditions": [{"field": "outflow", "op": "between", "value": [5, 10]}],
            "actions": [{"field": "category", "value": 3}]}
    t1, t2 = {"amount": -7}, {"amount": 7}
    apply_rules(t1, [rule]); apply_rules(t2, [rule])
    assert t1.get("category_id") == 3 and "category_id" not in t2


def _upload(client, name, data, **form):
    form = {k: (json.dumps(v) if isinstance(v, dict) else str(v)) for k, v in form.items()}
    return client.post("/api/import/commit", data={"file": (io.BytesIO(data), name), **form},
                       content_type="multipart/form-data")


def _cat_id(client, name):
    return next(c["id"] for c in client.get("/api/categories").get_json() if c["name"] == name)


def test_import_dedupes_and_categorizes(client):
    r = _upload(client, "Chase1234_Activity.CSV", CHASE_CARD, new_account={"name": "Travel Card", "type": "credit"})
    body = r.get_json()
    assert r.status_code == 200, body
    assert body["added"] == 4  # two identical coffees on the same day are both kept
    again = _upload(client, "Chase1234_Activity.CSV", CHASE_CARD, account_id=body["account_id"]).get_json()
    assert again["added"] == 0 and again["skipped"] == 4

    items = client.get("/api/transactions?limit=50").get_json()["items"]
    by_payee = {t["payee"]: t for t in items}
    assert by_payee["Uber Eats"]["category_name"] == "Food Delivery"  # rule beats Chase's "Travel"
    assert by_payee["Card Payment Received"]["category_kind"] == "transfer"


def test_recategorize_learns_rule(client):
    acct = _upload(client, "Chase1234_Activity.CSV", CHASE_CARD, new_account={"name": "Travel Card", "type": "credit"}).get_json()
    items = client.get("/api/transactions?payee=Starbucks").get_json()["items"]
    assert len(items) == 2
    dining = _cat_id(client, "Restaurants")
    res = client.patch(f"/api/transactions/{items[0]['id']}", json={"category_id": dining}).get_json()
    assert res["suggestion"]["other_count"] == 1
    learned = client.post("/api/rules/learn", json={"type": "category", "payee": "Starbucks", "category_id": dining}).get_json()
    assert learned["changed"] == 1
    # Future imports follow the learned rule too.
    more = CHASE_CARD.replace(b"11/03/2025,11/04/2025,STARBUCKS", b"11/09/2025,11/10/2025,STARBUCKS")
    _upload(client, "Chase1234_Activity.CSV", more, account_id=acct["account_id"])
    cats = {t["category_name"] for t in client.get("/api/transactions?payee=Starbucks").get_json()["items"]}
    assert cats == {"Restaurants"}


def test_rename_rule(client):
    _upload(client, "Chase1234_Activity.CSV", CHASE_CARD, new_account={"name": "Travel Card", "type": "credit"})
    t = client.get("/api/transactions?payee=Starbucks").get_json()["items"][0]
    res = client.patch(f"/api/transactions/{t['id']}", json={"payee": "Starbucks Coffee"}).get_json()
    assert res["suggestion"]["type"] == "rename"
    client.post("/api/rules/learn", json={"type": "rename", "from_payee": "Starbucks", "to_payee": "Starbucks Coffee"})
    assert len(client.get("/api/transactions?payee=Starbucks%20Coffee").get_json()["items"]) == 2


def test_split_and_summary(client):
    _upload(client, "x.csv", CAPONE, new_account={"name": "Cash Back Card", "type": "credit"})
    costco = client.get("/api/transactions?payee=Costco").get_json()["items"][0]
    groceries, home = _cat_id(client, "Groceries"), _cat_id(client, "Home & Furniture")
    bad = client.post(f"/api/transactions/{costco['id']}/split", json={"splits": [
        {"amount": -100, "category_id": groceries}, {"amount": -10, "category_id": home}]})
    assert bad.status_code == 400
    ok = client.post(f"/api/transactions/{costco['id']}/split", json={"splits": [
        {"amount": -100.5, "category_id": groceries}, {"amount": -20, "category_id": home}]})
    assert ok.status_code == 200
    s = client.get("/api/summary?start=2025-11-01&end=2025-11-30").get_json()
    cats = {c["name"]: c["amount"] for c in s["categories"]}
    assert cats == {"Groceries": 100.5, "Home & Furniture": 20.0}
    assert s["totals"]["spending"] == 120.5  # card payment is a transfer, not income


def test_rule_preview_and_create(client):
    _upload(client, "x.csv", CAPONE, new_account={"name": "Cash Back Card", "type": "credit"})
    conds = [{"field": "imported_payee", "op": "contains", "value": "costco"}]
    prev = client.post("/api/rules/preview", json={"conditions": conds}).get_json()
    assert prev["count"] == 1
    home = _cat_id(client, "Home & Furniture")
    r = client.post("/api/rules", json={"conditions": conds, "actions": [{"field": "category", "value": home}]})
    assert r.get_json()["changed"] == 1
    bad = client.post("/api/rules", json={"conditions": [{"field": "payee", "op": "matches", "value": "("}],
                                          "actions": [{"field": "category", "value": home}]})
    assert bad.status_code == 400


def test_recurring_detection(client):
    acct = client.post("/api/accounts", json={"name": "Card", "type": "credit"}).get_json()["id"]
    start = date.today().replace(day=1)
    for i in range(6):
        m = start.month - i
        y = start.year + (m - 1) // 12
        d = date(y, (m - 1) % 12 + 1, 7)
        client.post("/api/transactions", json={"account_id": acct, "date": d.isoformat(), "amount": -15.49, "payee": "Netflix"})
    rec = client.get("/api/recurring").get_json()
    netflix = next(r for r in rec if r["payee"] == "Netflix")
    assert netflix["cadence"] == "monthly" and netflix["amount"] == 15.49 and netflix["active"]


def test_merchant_totals_net_refunds(client):
    acct = client.post("/api/accounts", json={"name": "Card", "type": "credit"}).get_json()["id"]
    travel = next(c["id"] for c in client.get("/api/categories").get_json() if c["name"] == "Travel Other")
    for d, amt in [("2026-03-02", -40.0), ("2026-03-05", -20.0), ("2026-03-09", 40.0)]:
        client.post("/api/transactions", json={"account_id": acct, "date": d, "amount": amt,
                                               "payee": "Example Rail", "category_id": travel})
    m = client.get("/api/merchants?start=2026-03-01&end=2026-03-31").get_json()[0]
    assert (m["count"], m["total"], m["charged"], m["refunded"], m["refund_count"], m["avg"]) == (2, 20.0, 60.0, 40.0, 1, 30.0)
    top = client.get("/api/summary?start=2026-03-01&end=2026-03-31").get_json()["top_merchants"][0]
    assert (top["count"], top["total"]) == (2, 20.0)


# Invented rows in each bank's export layout.
AMEX = b"""Date,Description,Card Member,Account #,Amount,Extended Details,Appears On Your Statement As,Address,City/State,Zip Code,Country,Reference,Category
03/04/2026,EXAMPLE BISTRO,ALEX SAMPLE,-12345,42.50,RESTAURANT,EXAMPLE BISTRO,1 MAIN ST,"SPRINGFIELD
IL",62701,UNITED STATES,'320260000000000001',Travel-Airline
03/02/2026,AUTOPAY PAYMENT - THANK YOU,ALEX SAMPLE,-12345,-300.00,,AUTOPAY PAYMENT - THANK YOU,,,,,'320260000000000002',
"""
BOFA_CARD = b"""Posted Date,Reference Number,Payee,Address,Amount
03/05/2026,24000000000000000000001,"EXAMPLE MARKET 0042","SPRINGFIELD IL ",-18.25
03/03/2026,24000000000000000000002,"BA ELECTRONIC PAYMENT","",150.00
"""
BOFA_BANK = b"""Description,,Summary Amt.
Beginning balance as of 03/01/2026,,"1,000.00"
Total credits,,"2,000.00"
Total debits,,"-120.00"
Ending balance as of 03/06/2026,,"2,880.00"

Date,Description,Amount,Running Bal.
03/01/2026,Beginning balance as of 03/01/2026,,"1,000.00"
03/02/2026,"EXAMPLE EMPLOYER DES:PAYROLL","2,000.00","3,000.00"
03/06/2026,"AMERICAN EXPRESS DES:ACH PMT","-120.00","2,880.00"
"""


def test_parse_amex_flips_signs():
    p = parse_file("activity.csv", AMEX)
    assert p["format"] == "amex"
    assert [r["amount"] for r in p["rows"]] == [-42.50, 300.0]
    assert p["rows"][0]["bank_category"] == "Airline|Travel"
    assert p["rows"][0]["external_id"] == "320260000000000001"
    assert p["meta"]["mask"] == "12345"


def test_parse_bofa_card_and_bank():
    card = parse_file("x.csv", BOFA_CARD)
    assert card["format"] == "bofa_card"
    assert [r["amount"] for r in card["rows"]] == [-18.25, 150.0]
    bank = parse_file("stmt.csv", BOFA_BANK)
    assert bank["format"] == "bofa_bank"
    assert [r["amount"] for r in bank["rows"]] == [2000.0, -120.0]
    assert (bank["meta"]["ending_balance"], bank["meta"]["ending_balance_date"]) == (2880.0, "2026-03-06")


def test_new_card_payments_are_transfers(client):
    acct = client.post("/api/accounts", json={"name": "Checking", "type": "checking"}).get_json()["id"]
    r = client.post("/api/transactions", json={"account_id": acct, "date": "2026-03-06", "amount": -120.0,
                                               "payee": "AMERICAN EXPRESS DES:ACH PMT"}).get_json()
    assert r["category_name"] == "Credit Card Payment"


def test_credit_card_overpayment_balance(client):
    acct = client.post("/api/accounts", json={"name": "Card", "type": "credit"}).get_json()
    aid = acct.get("id") or acct.get("account_id")
    client.post(f"/api/accounts/{aid}/balance", json={"balance": 120.50, "date": "2026-11-30"})
    client.post(f"/api/accounts/{aid}/balance", json={"balance": -41.30, "date": "2026-12-01"})  # overpaid
    card = next(a for a in client.get("/api/accounts").get_json() if a["id"] == aid)
    assert card["current_balance"] == 41.30  # money in your favor


def test_half_typed_or_backwards_date_ranges_are_rejected_cleanly(client):
    # A date box mid-edit sends years like 0002; the comparison period before it used to fall below year 1 and crash.
    for qs, msg in [("start=0002-01-01&end=2026-12-31", "between 1900 and 2100"),
                    ("start=2026-12-01&end=2026-11-01", "on or before"),
                    ("start=2026-13-01&end=2026-12-31", "look like")]:
        for url in ("/api/summary", "/api/merchants"):
            r = client.get(f"{url}?{qs}")
            assert r.status_code == 400 and msg in r.get_json()["error"], (url, qs, r.get_json())


def test_daily_lines_include_previous_period_income(client):
    acct = client.post("/api/accounts", json={"name": "Test Checking", "type": "checking", "balance": 0}).get_json()["id"]
    pay = next(c["id"] for c in client.get("/api/categories").get_json() if c["kind"] == "income")
    for d, amt in [("2026-02-05", 1000.0), ("2026-02-19", 1000.0), ("2026-03-06", 1200.0)]:
        client.post("/api/transactions", json={"account_id": acct, "date": d, "amount": amt, "payee": "Example Corp", "category_id": pay})
    daily = client.get("/api/summary?start=2026-03-01&end=2026-03-31").get_json()["daily"]
    by_day = {d["day"]: d for d in daily}
    # March is compared with February, day by day; February's 28 days then hold at their total.
    assert by_day[4]["previous_income"] == 0 and by_day[5]["previous_income"] == 1000.0
    assert by_day[19]["previous_income"] == 2000.0 and by_day[28]["previous_income"] == 2000.0
    assert by_day[31]["previous_income"] is None and by_day[6]["income"] == 1200.0
