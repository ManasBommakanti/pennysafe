import io
import json

from services import investment_import as inv

POSITIONS_OLD = b"""\xef\xbb\xbfAccount Number,Account Name,Symbol,Description,Quantity,Last Price,Last Price Change,Current Value,Today's Gain/Loss Dollar,Today's Gain/Loss Percent,Total Gain/Loss Dollar,Total Gain/Loss Percent,Percent Of Account,Cost Basis Total,Average Cost Basis,Type
Z12345678,Individual,VTI,VANGUARD TOTAL STK MKT ETF,10,$300.00,+$1.00,"$3,000.00",+$10.00,+0.33%,+$500.00,+20.00%,75.00%,"$2,500.00",$250.00,Cash,
Z12345678,Individual,SPAXX**,HELD IN MONEY MARKET,,,,"$1,000.00",,,,,25.00%,,,Cash,
238000111,ROTH IRA,FZROX,FIDELITY ZERO TOTAL MARKET INDEX FUND,5,$20.00,,$100.00,,,+$10.00,+11.11%,100.00%,$90.00,$18.00,Cash,
87654,ACME CORP 401(K) PLAN,,FID FREEDOM 2060 K6,100,$17.00,,"$1,700.00",,,,,100.00%,,,,

"The data and information in this spreadsheet is provided to you solely for your use."
"Date downloaded Nov-28-2026 9:41 p.m ET"
"""
POSITIONS_NEW = POSITIONS_OLD.replace(b"Account Number,Account Name", b"Account number,Account name").replace(
    b"Current Value", b"Current value").replace(b"Cost Basis Total", b"Cost basis total")

ACTIVITY = b"""

Run Date,Account,Account Number,Action,Symbol,Description,Type,Quantity,Price ($),Commission ($),Fees ($),Accrued Interest ($),Amount ($),Cash Balance ($),Settlement Date
11/17/2026,Individual,Z12345678,YOU BOUGHT VANGUARD TOTAL STK MKT ETF (VTI) (Cash),VTI,VANGUARD TOTAL STK MKT ETF,Cash,1,300,,,,-300.00,,
11/16/2026,Individual,Z12345678,Electronic Funds Transfer Received (Cash),,No Description,Cash,,,,,,500.00,,
11/01/2026,Individual,Z12345678,YOU BOUGHT FIDELITY GOVERNMENT MONEY MARKET (SPAXX) (Cash),SPAXX,FIDELITY GOVERNMENT MONEY MARKET,Cash,5,1,,,,-5.00,,
10/31/2026,Individual,Z12345678,DIVIDEND RECEIVED FIDELITY GOVERNMENT MONEY MARKET (SPAXX) (Cash),SPAXX,FIDELITY GOVERNMENT MONEY MARKET,Cash,,,,,,4.10,,
03/01/2026,ROTH IRA,238000111,CONTRIBUTION PRIOR YEAR (Cash),,No Description,Cash,,,,,,"$1,000.00",,
02/10/2026,ROTH IRA,238000111,CONTRIBUTION CURRENT YEAR (Cash),,No Description,Cash,,,,,,400.00,,

"The data and information in this spreadsheet is provided to you solely for your use."
"""


def test_detect_and_parse_positions_both_header_styles():
    for data in (POSITIONS_OLD, POSITIONS_NEW):
        text = data.decode("utf-8-sig")
        assert inv.detect(text) == "fidelity_positions"
        p = inv.parse_positions(text, "Portfolio_Positions_Nov-28-2026.csv")
        assert p["as_of"] == "2026-11-28"
        by = {a["key"]: a for a in p["accounts"]}
        assert by["Z12345678"]["value"] == 4000.0 and by["Z12345678"]["subtype"] == "brokerage"
        assert by["238000111"]["subtype"] == "roth_ira"
        assert by["87654"]["subtype"] == "401k"
        h401 = by["87654"]["holdings"][0]
        assert h401["key"] == "name:FID FREEDOM 2060 K6" and h401["asset_class"] == "mutual_fund" and h401["cost_basis"] is None
        cash = by["Z12345678"]["holdings"][1]
        assert cash["asset_class"] == "cash" and cash["symbol"] == "SPAXX"


def test_parse_activity_types():
    text = ACTIVITY.decode()
    assert inv.detect(text) == "fidelity_activity"
    p = inv.parse_activity(text)
    types = [(r["date"], r["type"], r["amount"], r["contribution_year"]) for r in p["rows"]]
    assert types == [
        ("2026-11-17", "buy", -300.0, None), ("2026-11-16", "contribution", 500.0, 2026),
        ("2026-11-01", "sweep", -5.0, None), ("2026-10-31", "dividend", 4.10, None),
        ("2026-03-01", "contribution", 1000.0, 2025), ("2026-02-10", "contribution", 400.0, 2026),
    ]
    assert {a["key"] for a in p["accounts"]} == {"Z12345678", "238000111"}


def _upload(client, url, name, data, **form):
    form = {k: json.dumps(v) for k, v in form.items()}
    return client.post(url, data={"file": (io.BytesIO(data), name), **form}, content_type="multipart/form-data")


def test_import_positions_then_activity(client):
    prev = _upload(client, "/api/import/preview", "Portfolio_Positions_Nov-28-2026.csv", POSITIONS_NEW).get_json()
    assert prev["kind"] == "investment" and len(prev["accounts"]) == 3
    assert all(a["matched_account_id"] is None for a in prev["accounts"])
    r = _upload(client, "/api/import/commit", "Portfolio_Positions_Nov-28-2026.csv", POSITIONS_NEW, account_map={
        "87654": {"new": {"name": "Work 401(k)", "subtype": "401k"}}}).get_json()
    assert r["added"] == 4

    # Second positions file matches the same accounts instead of creating new ones.
    prev2 = _upload(client, "/api/import/preview", "p.csv", POSITIONS_NEW).get_json()
    assert all(a["matched_account_id"] for a in prev2["accounts"])
    ids = {a["key"]: a["matched_account_id"] for a in prev2["accounts"]}

    act = _upload(client, "/api/import/commit", "Accounts_History.csv", ACTIVITY, account_map={
        k: {"account_id": v} for k, v in ids.items()}).get_json()
    assert act["added"] == 6
    again = _upload(client, "/api/import/commit", "Accounts_History.csv", ACTIVITY, account_map={
        k: {"account_id": v} for k, v in ids.items()}).get_json()
    assert again["added"] == 0 and again["skipped"] == 6

    s = client.get("/api/investments").get_json()
    assert s["total_value"] == 5800.0
    by = {a["name"]: a for a in s["accounts"]}
    assert by["Work 401(k)"]["gain"] is None  # no cost basis in the file
    assert by["ROTH IRA"]["contributions_ytd"] == 400.0  # prior-year contribution excluded
    assert by["ROTH IRA"]["limit"] == 7500
    assert s["income_12m"] == 4.10
    assert s["unrealized_gain"] == 510.0
    assert not any(a["type"] == "sweep" for a in s["activity"])

    client.put("/api/investments/contributions", json={"account_id": by["Work 401(k)"]["id"], "amount": 12000})
    s = client.get("/api/investments").get_json()
    assert {a["name"]: a for a in s["accounts"]}["Work 401(k)"]["contributions_ytd"] == 12000

    nw = client.get("/api/networth").get_json()
    assert nw["investments"] == 5800.0


# Mirrors the column layout of Fidelity's 2026 all-accounts history download (BOM + blank
# lines, unit-less headers, exchange columns, 401(k) rows, multi-line footer).
# Every name, account number, date and amount below is made up; no real data.
ACTIVITY_2026 = (
    "\ufeff\r\n\r\n"
    "Run Date,Account,Account Number,Action,Symbol,Description,Type,Exchange Quantity,Exchange Currency,Currency,Price,Quantity,Exchange Rate,Commission,Fees,Accrued Interest,Amount,Settlement Date\r\n"
    '10/20/2026,EXAMPLE CO 401K PLAN,11111,Change in Market Value,,TARGET DATE 2060 INDEX,,,,,,0,,,,,"-0.11",\r\n'
    '10/20/2026,EXAMPLE CO 401K PLAN,11111,ADMINISTRATIVE FEES,,TARGET DATE 2060 INDEX,,,,,,"-0.05",,,,,"-1.50",\r\n'
    "10/10/2026,EXAMPLE CO 401K PLAN,11111,Contributions,,TARGET DATE 2060 INDEX,,,,,,30.000,,,,,900.00,\r\n"
    "05/15/2026,EXAMPLE CO 401K PLAN,11111,REVENUE CREDIT,,TARGET DATE 2060 INDEX,,,,,,0.100,,,,,3.10,\r\n"
    '10/05/2026,Individual,Z99999999,YOU BOUGHT ISHARES CORE S&P 500 ETF (IVV) (Cash),IVV,ISHARES CORE S&P 500 ETF,Cash,0,"",USD,512.34,0.5,0,"","","","-256.17",10/06/2026\r\n'
    '10/04/2026,Individual,Z99999999,Electronic Funds Transfer Received (Cash),,No Description,Cash,0,"",USD,,0,0,"","","","750",10/04/2026\r\n'
    '08/03/2026,ROTH IRA,222222222,DIVIDEND RECEIVED as of 2026-08-02 EXAMPLE BOND INDEX ETF (XBND) (Cash),XBND,EXAMPLE BOND INDEX ETF,Cash,0,"",USD,,0,0,"","","","1.23",\r\n'
    "\r\n"
    '"The data and information in this spreadsheet is provided to you solely for your use and is not for distribution. The spreadsheet is provided for"\r\n'
    "informational purposes only, and is not intended to provide advice.\r\n"
    "\r\n"
    "Date downloaded 10/31/2026 9:00 am\r\n"
).encode()

PLACEHOLDER_ROW = b"00000000-0000-0000-0000-000000000000,Example Empty Account,**,,--,--,--,$0.00,--,,--,--,--,--,--,,\r\n"


def test_real_2026_activity_layout():
    p = inv.parse_activity(ACTIVITY_2026.decode("utf-8-sig"))
    got = [(r["account_key"], r["type"], r["amount"]) for r in p["rows"]]
    assert got == [
        ("11111", "valuation", -0.11), ("11111", "fee", -1.50), ("11111", "contribution", 900.0),
        ("11111", "fee", 3.10), ("Z99999999", "buy", -256.17), ("Z99999999", "contribution", 750.0),
        ("222222222", "dividend", 1.23),
    ]
    assert p["rows"][4]["price"] == 512.34 and p["rows"][4]["quantity"] == 0.5
    assert {a["key"]: a["subtype"] for a in p["accounts"]} == {"11111": "401k", "Z99999999": "brokerage", "222222222": "roth_ira"}


def test_positions_skip_empty_placeholder_account():
    data = POSITIONS_NEW.replace(b"\n", b"\r\n").replace(b"\r\n\r\n", b"\r\n" + PLACEHOLDER_ROW + b"\r\n", 1)
    p = inv.parse_positions(data.decode("utf-8-sig"), "Portfolio_Positions_Nov-28-2026.csv")
    assert len(p["accounts"]) == 3


def test_401k_limit_uses_total_until_you_enter_yours(client):
    _upload(client, "/api/import/commit", "Portfolio_Positions_Nov-28-2026.csv", POSITIONS_NEW)
    accts = client.get("/api/accounts").get_json()
    k401 = next(a for a in accts if a["subtype"] == "401k")
    s = client.get("/api/investments").get_json()
    a = next(x for x in s["accounts"] if x["id"] == k401["id"])
    assert a["limit_kind"] == "401k_total" and a["limit"] == s["limits"]["401k_total"]
    client.put("/api/investments/contributions", json={"account_id": k401["id"], "amount": 9000})
    a = next(x for x in client.get("/api/investments").get_json()["accounts"] if x["id"] == k401["id"])
    assert a["limit_kind"] == "401k" and a["contributions_ytd"] == 9000
    # Net worth history starts when tracking starts instead of drawing $0 months.
    hist = client.get("/api/networth").get_json()["history"]
    assert hist[0]["month"] == "2026-11" and all(h["net"] > 0 for h in hist)


def test_summary_filters_to_one_account(client):
    import config
    from db import connect
    from services.investments import replace_holdings
    conn = connect(config.DB_PATH)
    roth = conn.execute("INSERT INTO accounts (name, type, subtype) VALUES ('Test Roth', 'investment', 'roth_ira')").lastrowid
    brk = conn.execute("INSERT INTO accounts (name, type, subtype) VALUES ('Test Brokerage', 'investment', 'brokerage')").lastrowid
    fund = {"key": "FAKEX", "symbol": "FAKEX", "name": "Fake Index Fund", "asset_class": "mutual_fund", "price": 10.0}
    replace_holdings(conn, roth, [{**fund, "quantity": 10, "value": 100.0, "cost_basis": 80.0}], "2026-12-01")
    replace_holdings(conn, brk, [{**fund, "quantity": 30, "value": 300.0, "cost_basis": 250.0},
                                 {"key": "TEST", "symbol": "TEST", "name": "Test Corp", "asset_class": "stock",
                                  "price": 50.0, "quantity": 2, "value": 100.0, "cost_basis": 90.0}], "2026-12-01")
    for acct, amt in [(roth, 1.0), (brk, 2.0)]:
        conn.execute("INSERT INTO investment_transactions (account_id, date, type, amount, source) VALUES (?, date('now'), 'dividend', ?, 'csv')",
                     (acct, amt))
    conn.commit()

    every = client.get("/api/investments").get_json()
    assert every["total_value"] == 500.0
    assert {p["symbol"]: p["value"] for p in every["positions"]} == {"FAKEX": 400.0, "TEST": 100.0}

    one = client.get(f"/api/investments?account_id={brk}").get_json()
    assert [a["id"] for a in one["accounts"]] == [brk]
    assert [a["name"] for a in one["all_accounts"]] == ["Test Brokerage", "Test Roth"]
    assert one["total_value"] == 400.0
    assert {p["symbol"]: (p["value"], p["share"]) for p in one["positions"]} == {"FAKEX": (300.0, 0.75), "TEST": (100.0, 0.25)}
    assert one["income_12m"] == 2.0 and all(x["account_name"] == "Test Brokerage" for x in one["activity"])
    # A fund's color slot comes from all accounts, so the filter doesn't change it.
    assert one["fund_slots"] == every["fund_slots"]
    slot = {p["symbol"]: every["fund_slots"][str(p["security_id"])] for p in every["positions"]}
    assert slot == {"FAKEX": 0, "TEST": 1}
