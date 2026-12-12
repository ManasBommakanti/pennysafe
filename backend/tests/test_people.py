import io
import json

# Invented rows in Chase checking's layout; names and amounts are made up.
PEER_BANK = b"""Details,Posting Date,Description,Amount,Type,Balance,Check or Slip #
CREDIT,03/03/2026,"Zelle payment from Alex Sample WFCT0ABC123",900.00,QUICKPAY_CREDIT,2900.00,,
DEBIT,03/04/2026,"Zelle payment to Jordan Example JPM99xyz",-40.00,QUICKPAY_DEBIT,2860.00,,
CREDIT,03/05/2026,"VENMO            CASHOUT                    PPD ID: 1111111111",55.00,ACH_CREDIT,2915.00,,
DEBIT,03/06/2026,"VENMO            PAYMENT    1000000000001   WEB ID: 2222222222",-12.00,ACH_DEBIT,2903.00,,
DEBIT,03/07/2026,"VENMO            PURCHASE   1000000000002   WEB ID: 2222222222",-8.00,ACH_DEBIT,2895.00,,
CREDIT,03/08/2026,"APPLE CASH       BANK XFER  Alex  Sample WEB ID: 3333333333",30.00,ACH_CREDIT,2925.00,,
DEBIT,03/09/2026,"APPLE CASH SENT MONE 1INFINITELOOP CA        03/09",-15.00,ACH_DEBIT,2910.00,,
DEBIT,03/10/2026,"EXAMPLE PROPERTY MGMT RENT",-2000.00,ACH_DEBIT,910.00,,
"""
MARCH = "start=2026-03-01&end=2026-03-31"


def _import(client, data=PEER_BANK, **form):
    form = form or {"new_account": json.dumps({"name": "Checking", "type": "checking"})}
    r = client.post("/api/import/commit", data={"file": (io.BytesIO(data), "x.csv"), **form}, content_type="multipart/form-data")
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def _by_payee(client):
    out = {}
    for t in client.get(f"/api/transactions?limit=100&{MARCH}").get_json()["items"]:
        out.setdefault(t["payee"], []).append(t)
    return out


def _cat(client, name):
    return next(c["id"] for c in client.get("/api/categories").get_json() if c["name"] == name)


def test_received_money_is_not_spending_or_income(client):
    _import(client)
    t = _by_payee(client)
    assert t["Zelle from Alex Sample"][0]["category_name"] == "Person-to-Person"
    assert t["Zelle to Jordan Example"][0]["category_name"] == "Peer Payments"
    venmo = {x["amount"]: x["category_name"] for x in t["Venmo"]}
    assert venmo == {55.0: "Person-to-Person", -12.0: "Peer Payments"}
    assert t["Venmo Purchase"][0]["category_name"] != "Peer Payments"
    apple = {x["amount"]: x["category_name"] for x in t["Apple Cash"]}
    assert apple == {30.0: "Person-to-Person", -15.0: "Peer Payments"}
    s = client.get(f"/api/summary?{MARCH}").get_json()["totals"]
    assert s["income"] == 0  # nothing received counts until you choose
    assert any("isn't counted yet" in i["text"] for i in client.get(f"/api/summary?{MARCH}").get_json()["insights"])


def test_people_list_and_reimbursement_choice(client):
    acct = _import(client)["account_id"]
    p = client.get(f"/api/people?{MARCH}").get_json()
    assert (p["received_total"], p["unsorted_total"], p["sent_total"]) == (985.0, 985.0, 67.0)
    assert "Venmo Purchase" not in {x["payee"] for x in p["people"]}
    rent = _cat(client, "Rent & Mortgage")
    before = client.get(f"/api/summary?{MARCH}").get_json()["totals"]["spending"]
    r = client.put("/api/people/choice", json={"payee": "Zelle from Alex Sample", "direction": "received", "category_id": rent}).get_json()
    assert r["changed"] == 1
    after = client.get(f"/api/summary?{MARCH}").get_json()["totals"]["spending"]
    assert round(before - after, 2) == 900.0  # the roommate's share lowers rent
    # The choice sticks for future imports, and only for money received.
    nxt = b"""Details,Posting Date,Description,Amount,Type,Balance,Check or Slip #
CREDIT,03/20/2026,"Zelle payment from Alex Sample WFCT0DEF456",900.00,QUICKPAY_CREDIT,1810.00,,
DEBIT,03/21/2026,"Zelle payment to Alex Sample JPM99abc",-20.00,QUICKPAY_DEBIT,1790.00,,
"""
    _import(client, nxt, account_id=str(acct))
    t = _by_payee(client)
    assert [x["category_name"] for x in t["Zelle from Alex Sample"]] == ["Rent & Mortgage", "Rent & Mortgage"]
    assert t["Zelle to Alex Sample"][0]["category_name"] == "Peer Payments"


TAX_BANK = b"""Details,Posting Date,Description,Amount,Type,Balance,Check or Slip #
CREDIT,03/11/2026,"IRS  TREAS 310     TAX REF                  PPD ID: 1234567890",640.00,ACH_CREDIT,1550.00,,
DEBIT,03/12/2026,"IRS  USATAXPYMT                           PPD ID: 1234567891",-210.00,ACH_DEBIT,1340.00,,
"""


def test_tax_refunds_are_money_back_not_negative_taxes(client):
    _import(client, TAX_BANK)
    t = _by_payee(client)
    cats = {x["amount"]: x["category_name"] for rows in t.values() for x in rows}
    assert cats == {640.0: "Refunds & Reimbursements", -210.0: "Taxes"}
    summary = client.get(f"/api/summary?{MARCH}").get_json()
    assert summary["totals"]["spending"] == 210.0 and summary["totals"]["income"] == 640.0
