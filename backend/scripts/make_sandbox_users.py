"""Write Plaid Sandbox custom-user configs with invented data.

    python scripts/make_sandbox_users.py            # writes ../sandbox/*.json

Two users, because the app links banks ("Connect a bank") and investments
("Connect investments") as separate logins:

  plaid-user-banking.json      checking, savings and two credit cards, ~3 months
  plaid-user-investments.json  brokerage, IRA and 401(k) with holdings

Every name, merchant number and amount is made up. Amounts follow Plaid's sign
convention: positive = money leaving the account. `roll_dates_forward` shifts
the dates so the newest one lands on the day you connect. Plaid caps a custom
user at about 250 transactions and 10 accounts; main() checks both.
"""
import argparse
import json
import random
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "sandbox"
START, END = date(2026, 9, 1), date(2026, 11, 30)
rng = random.Random(20260901)


def days():
    d = START
    while d <= END:
        yield d
        d += timedelta(days=1)


def txn(d, amount, description, post_lag=1):
    posted = min(d + timedelta(days=post_lag), END)
    return {"date_transacted": d.isoformat(), "date_posted": posted.isoformat(),
            "amount": round(amount, 2), "description": description, "currency": "USD"}


def checking():
    t = []
    for d in days():
        if d.day in (1, 15):
            t.append(txn(d, -2850.00, "EXAMPLE CORP PAYROLL PPD ID: 9990001111", 0))
        if d.day == 1:
            t.append(txn(d, 2100.00, "SAMPLE PROPERTY MGMT RENT WEB ID: 9990002222", 0))
        if d.day == 5:
            t.append(txn(d, round(rng.uniform(60, 95), 2), "EXAMPLE POWER CO UTIL PAYMENT PPD ID: 9990003333"))
        if d.day == 8:
            t.append(txn(d, 65.00, "SAMPLE FIBER INTERNET WEB ID: 9990004444"))
            t.append(txn(d, 500.00, "ONLINE TRANSFER TO SAVINGS ...4321"))
        if d.day == 12:
            t.append(txn(d, 400.00, "FID BKG SVC LLC MONEYLINE PPD ID: 9990005555"))
        if d.day == 20:
            t.append(txn(d, round(rng.uniform(700, 1100), 2), "SAMPLE BANK CARD AUTOMATIC PAYMENT 1111"))
            t.append(txn(d, round(rng.uniform(250, 450), 2), "TRAVEL CARD MOBILE PMT"))
        if d.day == 2:  # a roommate's share of rent, every month
            t.append(txn(d, -1050.00, "Zelle payment from Alex Sample WFCT0SAMPLE1"))
    t += [
        txn(date(2026, 9, 14), 45.00, "Zelle payment to Jordan Example JPM99SAMPLE2"),
        txn(date(2026, 10, 3), 120.00, "Zelle payment to Jordan Example JPM99SAMPLE3"),
        txn(date(2026, 10, 18), -200.00, "Zelle payment from Taylor Placeholder WFCT0SAMPLE4"),
        txn(date(2026, 11, 22), 60.00, "Zelle payment to Casey Demo JPM99SAMPLE5"),
        txn(date(2026, 9, 9), 18.50, "VENMO PAYMENT 1000000000101 WEB ID: 9990006666"),
        txn(date(2026, 9, 27), 32.00, "VENMO PAYMENT 1000000000102 WEB ID: 9990006666"),
        txn(date(2026, 10, 11), -64.25, "VENMO CASHOUT PPD ID: 9990007777"),
        txn(date(2026, 10, 25), 14.00, "VENMO PURCHASE 1000000000103 WEB ID: 9990006666"),
        txn(date(2026, 11, 13), 27.75, "VENMO PAYMENT 1000000000104 WEB ID: 9990006666"),
        txn(date(2026, 10, 7), 22.00, "APPLE CASH SENT MONEY 1INFINITELOOP CA"),
        txn(date(2026, 11, 3), -40.00, "APPLE CASH BANK XFER WEB ID: 9990008888"),
        txn(date(2026, 11, 17), 80.00, "ATM WITHDRAWAL 000123 MAIN ST"),
    ]
    return {
        "type": "depository", "subtype": "checking", "starting_balance": 3200,
        "meta": {"name": "Everyday Checking", "official_name": "Sample Bank Everyday Checking", "mask": "1234"},
        "transactions": t,
    }


def savings():
    t = []
    for d in days():
        if d.day == 8:
            t.append(txn(d, -500.00, "ONLINE TRANSFER FROM CHECKING ...1234"))
        if d.day == 28:
            t.append(txn(d, -round(rng.uniform(38, 46), 2), "INTEREST PAYMENT", 0))
    return {
        "type": "depository", "subtype": "savings", "starting_balance": 12000,
        "meta": {"name": "High-Yield Savings", "official_name": "Sample Bank High-Yield Savings", "mask": "4321"},
        "transactions": t,
    }


GROCERIES = ["TRADER JOE S #552", "WHOLEFDS MKT 10234", "SAMPLE FRESH MARKET 0042"]
DINING = ["CHIPOTLE 2291", "TST* EXAMPLE NOODLE BAR", "SQ *DEMO TACOS", "SWEETGREEN SAMPLE ST", "UBER *EATS PENDING"]
COFFEE = ["STARBUCKS STORE 04411", "SAMPLE ROASTERS CAFE"]


def rewards_card():
    t = []
    for d in days():
        if d.weekday() == 6:
            t.append(txn(d, rng.uniform(45, 110), rng.choice(GROCERIES)))
        if d.weekday() in (2, 4) or (d.weekday() == 5 and rng.random() < 0.5):
            t.append(txn(d, rng.uniform(12, 48), rng.choice(DINING)))
        if d.weekday() in (0, 3) and rng.random() < 0.7:
            t.append(txn(d, rng.uniform(4.5, 7.5), rng.choice(COFFEE)))
        if d.day == 3:
            t.append(txn(d, 15.49, "NETFLIX.COM"))
        if d.day == 11:
            t.append(txn(d, 11.99, "SPOTIFY USA"))
        if d.day == 19:
            t.append(txn(d, 20.00, "OPENAI *CHATGPT SUBSCR"))
        if d.day == 21:
            t.append(txn(d, -round(rng.uniform(700, 1100), 2), "PAYMENT THANK YOU-MOBILE"))
        if d.day in (6, 23):
            t.append(txn(d, rng.uniform(32, 48), "SHELL OIL 57444"))
    # Train tickets: one refunded in full, one swapped for a cheaper fare.
    t += [
        txn(date(2026, 9, 4), 33.15, "AMTRAK MOBILE"),
        txn(date(2026, 9, 10), 18.70, "AMTRAK MOBILE"),
        txn(date(2026, 9, 16), -18.70, "AMTRAK MOBILE"),
        txn(date(2026, 10, 2), 33.15, "AMTRAK MOBILE"),
        txn(date(2026, 10, 9), -14.45, "AMTRAK MOBILE"),
        txn(date(2026, 11, 6), 89.25, "AMTRAK MOBILE"),
    ]
    return {
        "type": "credit", "subtype": "credit card", "starting_balance": 640,
        "meta": {"name": "Rewards Card", "official_name": "Sample Rewards Visa", "limit": 12000, "mask": "1111"},
        "transactions": t,
    }


def travel_card():
    t = [
        txn(date(2026, 9, 2), 250.00, "ANNUAL MEMBERSHIP FEE"),
        txn(date(2026, 9, 18), 312.40, "SAMPLE AIRLINES 0062345678901"),
        txn(date(2026, 9, 20), 189.00, "EXAMPLE HOTEL DOWNTOWN"),
        txn(date(2026, 9, 21), 23.60, "UBER *TRIP HELP.UBER.COM"),
        txn(date(2026, 9, 29), -120.00, "CREDIT-TRAVEL REWARD"),
        txn(date(2026, 10, 14), 64.99, "AMAZON MKTPL*SAMPLE01"),
        txn(date(2026, 10, 14), -64.99, "AMAZON MKTPL*SAMPLE01"),
        txn(date(2026, 10, 22), 129.00, "BEST BUY 00001234"),
        txn(date(2026, 11, 9), 42.18, "TARGET 00012345"),
        txn(date(2026, 11, 24), 74.50, "EXAMPLE STEAKHOUSE"),
    ]
    for d in days():
        if d.day == 20:
            t.append(txn(d, -round(rng.uniform(250, 450), 2), "SAMPLE TRAVEL CARD MOBILE PYMT"))
        if d.weekday() == 5 and rng.random() < 0.4:
            t.append(txn(d, rng.uniform(15, 60), rng.choice(["AMAZON.COM*SAMPLE02", "SAMPLE HOME GOODS", "UBER *TRIP"])))
    return {
        "type": "credit", "subtype": "credit card", "starting_balance": 180,
        "meta": {"name": "Travel Card", "official_name": "Sample Travel Mastercard", "limit": 15000, "mask": "2222"},
        "transactions": t,
    }


def security(ticker, name):
    return {"ticker_symbol": ticker, "name": name, "currency": "USD"}


def holding(sec, qty, price, cost):
    return {"security": sec, "quantity": qty, "institution_price": price,
            "institution_price_as_of": END.isoformat(), "cost_basis": cost, "currency": "USD"}


def buy(d, sec, qty, price, name):
    return {"date": d.isoformat(), "name": name, "quantity": qty, "price": price, "fees": 0,
            "type": "buy", "currency": "USD", "security": sec}


def investments():
    total = security("VTI", "Vanguard Total Stock Market ETF")
    intl = security("VXUS", "Vanguard Total International Stock ETF")
    bonds = security("BND", "Vanguard Total Bond Market ETF")
    brokerage_buys = [buy(date(2026, m, 13), total, 1.2, p, "YOU BOUGHT VTI") for m, p in ((9, 301.10), (10, 296.40), (11, 308.75))]
    return [
        {
            "type": "investment", "subtype": "brokerage", "starting_balance": 18000,
            "meta": {"name": "Individual Brokerage", "mask": "7001"},
            "holdings": [holding(total, 42.0, 310.20, 11650.00), holding(intl, 55.0, 68.40, 3410.00),
                         holding(bonds, 20.0, 73.10, 1480.00)],
            "investment_transactions": brokerage_buys,
        },
        {
            "type": "investment", "subtype": "ira", "starting_balance": 300,
            "meta": {"name": "Traditional IRA", "mask": "7002"},
            "holdings": [holding(total, 1.0, 310.20, 290.00)],
            "investment_transactions": [buy(date(2026, 10, 1), total, 1.0, 296.00, "YOU BOUGHT VTI")],
        },
        {
            "type": "investment", "subtype": "401k", "starting_balance": 26000,
            "meta": {"name": "Example Corp 401(k)", "mask": "7003"},
            "holdings": [holding(total, 60.0, 310.20, 15800.00), holding(intl, 90.0, 68.40, 5600.00)],
            "investment_transactions": [buy(date(2026, m, d), total, 1.6, p, "CONTRIBUTION")
                                        for m, d, p in ((9, 15, 300.80), (10, 15, 297.10), (11, 15, 309.40))],
        },
    ]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    users = {
        "plaid-user-banking.json": [checking(), savings(), rewards_card(), travel_card()],
        "plaid-user-investments.json": investments(),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    for name, accounts in users.items():
        for a in accounts:
            for t in a.get("transactions", []):
                t["amount"] = round(t["amount"], 2)
        n = sum(len(a.get("transactions", [])) + len(a.get("investment_transactions", [])) for a in accounts)
        config = {"seed": "personal-finance-sandbox", "roll_dates_forward": True, "override_accounts": accounts}
        text = json.dumps(config, indent=2)
        assert len(accounts) <= 10 and n <= 250 and len(text.encode()) < 55_000, (name, len(accounts), n, len(text))
        (args.out / name).write_text(text + "\n")
        print(f"{name}: {len(accounts)} accounts, {n} transactions, {len(text.encode()) // 1024} KB")


if __name__ == "__main__":
    main()
