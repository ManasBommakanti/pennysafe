"""Generate realistic fake bank exports and load them into a separate demo database.

    python scripts/seed_demo.py                 # writes database/demo.db + database/demo_files/*.csv
    FINANCE_DB=../database/demo.db python app.py   # run the API against the demo data

The CSVs use the real Chase / Capital One export formats, so they also work
for trying the import screen by hand. Your real database is never touched.
"""
import argparse
import csv
import json
import os
import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ROOT = Path(__file__).resolve().parents[2]
rng = random.Random(42)
TODAY = date.today()
START = date(TODAY.year - 1, TODAY.month, 1) - timedelta(days=62)


def days():
    d = START
    while d <= TODAY:
        yield d
        d += timedelta(days=1)


def money(lo, hi):
    return round(rng.uniform(lo, hi), 2)


# (description, chase_category, our expected group) — chase categories are sometimes "wrong" on purpose.
DINING = [("TST* JOES PIZZA - BROOKLYN NEW YORK NY", "Food & Drink"), ("CHIPOTLE 1234 NEW YORK NY", "Food & Drink"),
          ("SWEETGREEN NOMAD NEW YORK NY", "Food & Drink"), ("TST* LUCALI BROOKLYN NY", "Food & Drink"),
          ("SHAKE SHACK 1099 NEW YORK NY", "Food & Drink"), ("SQ *XIAN FAMOUS FOODS NEW YORK NY", "Food & Drink"),
          ("TST* RUBIROSA NEW YORK NY", "Food & Drink"), ("CAVA 0233 NEW YORK NY", "Food & Drink")]
COFFEE = [("STARBUCKS STORE 12345 NEW YORK NY", "Food & Drink"), ("SQ *BLUE BOTTLE COFFEE NEW YORK NY", "Food & Drink"),
          ("JOE COFFEE COMPANY NEW YORK NY", "Food & Drink")]
GROCERY = [("TRADER JOE S #558 NEW YORK NY", "Groceries"), ("WHOLEFDS CHE 10236 NEW YORK NY", "Groceries"),
           ("KEY FOOD 1234 BROOKLYN NY", "Groceries")]


def chase_card_rows():
    rows = []
    for d in days():
        wd = d.weekday()
        if rng.random() < 0.55:
            desc, cat = rng.choice(COFFEE)
            rows.append((d, desc, cat, -money(4.5, 8.5)))
        if rng.random() < (0.45 if wd >= 4 else 0.22):
            desc, cat = rng.choice(DINING)
            rows.append((d, desc, cat, -money(14, 68)))
        if wd == 6 or (wd == 2 and rng.random() < 0.5):
            desc, cat = rng.choice(GROCERY)
            rows.append((d, desc, cat, -money(38, 140)))
        if rng.random() < 0.18:
            rows.append((d, "UBER *TRIP HELP.UBER.COM CA", "Travel", -money(11, 34)))
        if rng.random() < 0.10:
            rows.append((d, "UBER *EATS PENDING HELP.UBER.COM CA", "Food & Drink", -money(22, 48)))
        if rng.random() < 0.12:
            rows.append((d, f"AMZN Mktp US*{rng.randint(10**6, 10**7)}", "Shopping", -money(9, 85)))
        if d.day == 7:
            rows.append((d, "NETFLIX.COM NETFLIX.COM CA", "Entertainment", -15.49))
        if d.day == 12:
            rows.append((d, "Spotify USA 877-778-1161 NY", "Entertainment", -11.99))
        if d.day == 20:
            rows.append((d, "OPENAI *CHATGPT SUBSCR OPENAI.COM CA", "Shopping", -20.00))
        if rng.random() < 0.03:
            rows.append((d, "TARGET 00012345 BROOKLYN NY", "Shopping", -money(25, 120)))
        if rng.random() < 0.025:
            rows.append((d, "AMC 34TH ST 14 #2331 NEW YORK NY", "Entertainment", -money(16, 38)))
        if rng.random() < 0.02:
            rows.append((d, "SEPHORA #0473 NEW YORK NY", "Health & Wellness", -money(20, 70)))
        if rng.random() < 0.025:
            rows.append((d, "THE DEAD RABBIT BAR NEW YORK NY", "Food & Drink", -money(28, 90)))
        if rng.random() < 0.015:
            rows.append((d, "CVS/PHARMACY #10423 NEW YORK NY", "Health & Wellness", -money(8, 40)))
    # Trips
    for trip_start in (date(TODAY.year, 3, 14), date(TODAY.year, 7, 2), date(TODAY.year - 1, 12, 20)):
        if START <= trip_start <= TODAY:
            rows.append((trip_start - timedelta(days=30), "DELTA AIR LINES ATLANTA", "Travel", -money(280, 520)))
            rows.append((trip_start, "AIRBNB * HMQ2K3 AIRBNB.COM CA", "Travel", -money(450, 900)))
            for i in range(4):
                desc, cat = rng.choice(DINING)
                rows.append((trip_start + timedelta(days=i), desc.replace("NEW YORK NY", "AUSTIN TX"), cat, -money(25, 90)))
    # An Amazon return
    rows.append((TODAY - timedelta(days=20), "AMZN Mktp US Return", "Shopping", 34.99))
    return rows


def capone_card_rows():
    rows = []
    for d in days():
        if d.day == 3:
            rows.append((d, "VERIZON*RECURRING PAY 800-922-0204 FL", "Phone/Cable", -money(65, 72)))
        if d.day == 15:
            rows.append((d, "EQUINOX #133 NEW YORK NY", "Other Services", -260.00))
        if d.day == 9:
            rows.append((d, "APPLE.COM/BILL 866-712-7753 CA", "Merchandise", -2.99))
        if d.day == 22:
            rows.append((d, "GOOGLE *YouTubePremium g.co/helppay# CA", "Merchandise", -13.99))
        if d.weekday() == 5 and rng.random() < 0.45:
            rows.append((d, "COSTCO WHSE #1234 BROOKLYN NY", "Merchandise", -money(60, 210)))
        if rng.random() < 0.10:
            desc, _ = rng.choice(DINING)
            rows.append((d, desc, "Dining", -money(15, 60)))
        if rng.random() < 0.04:
            rows.append((d, "SHELL OIL 57444530 BROOKLYN NY", "Gas/Automotive", -money(35, 60)))
        if rng.random() < 0.02:
            rows.append((d, "UNIQLO 5TH AVE NEW YORK NY", "Merchandise", -money(30, 120)))
    return rows


def write_chase_card(path, rows, payments):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Transaction Date", "Post Date", "Description", "Category", "Type", "Amount", "Memo"])
        allrows = [(d, desc, cat, "Sale" if amt < 0 else "Return", amt) for d, desc, cat, amt in rows]
        allrows += [(d, "Payment Thank You-Mobile", "", "Payment", amt) for d, amt in payments]
        for d, desc, cat, typ, amt in sorted(allrows, key=lambda r: r[0], reverse=True):
            post = d + timedelta(days=1)
            w.writerow([d.strftime("%m/%d/%Y"), post.strftime("%m/%d/%Y"), desc, cat, typ, f"{amt:.2f}", ""])


def write_capone_card(path, rows, payments):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Transaction Date", "Posted Date", "Card No.", "Description", "Category", "Debit", "Credit"])
        allrows = list(rows) + [(d, "CAPITAL ONE MOBILE PYMT", "Payment/Credit", amt) for d, amt in payments]
        for d, desc, cat, amt in sorted(allrows, key=lambda r: r[0], reverse=True):
            w.writerow([d.isoformat(), (d + timedelta(days=1)).isoformat(), "4321", desc, cat,
                        f"{-amt:.2f}" if amt < 0 else "", f"{amt:.2f}" if amt > 0 else ""])


def monthly_payments(rows, day=25):
    """Pay each month's statement in full on `day` of the following month."""
    by_month = {}
    for d, *_rest, amt in rows:
        if amt < 0:
            by_month[(d.year, d.month)] = by_month.get((d.year, d.month), 0) + -amt
    pays = []
    for (y, m), total in sorted(by_month.items()):
        pd = date(y + (m == 12), m % 12 + 1, day)
        if pd <= TODAY:
            pays.append((pd, round(total, 2)))
    return pays


def checking_rows(chase_pay, capone_pay):
    rows = []
    payday = date(START.year, START.month, 5)
    while payday <= TODAY:
        if payday >= START:
            rows.append((payday, "ACME CORP PAYROLL PPD ID: 9111111101", "ACH_CREDIT", 2850.00 + (300 if payday.month == 12 and payday.day < 20 else 0)))
        payday += timedelta(days=14)
    for d in days():
        if d.day == 1:
            rows.append((d, "ORIG CO NAME:OAKWOOD PROPERTY MGMT ORIG ID:1234567 DESC DATE: CO ENTRY DESCR:RENT SEC:WEB",
                         "ACH_DEBIT", -2150.00))
            rows.append((d, "ORIG CO NAME:GS BANK USA ORIG ID:9000000001 DESC DATE: CO ENTRY DESCR:TRANSFER SEC:PPD",
                         "ACH_DEBIT", -500.00))
        if d.day == 18:
            rows.append((d, "CON ED OF NY INTELL CK 1234567 WEB ID: 9000000002", "ACH_DEBIT", -money(70, 145)))
        if d.day == 11:
            rows.append((d, "COMCAST XFINITY 1234 WEB ID: 0000123456", "ACH_DEBIT", -70.00))
        if d.day == 15:
            rows.append((d, "FID BKG SVC LLC MONEYLINE PPD ID: 9000000003", "ACH_DEBIT", -500.00))
        if rng.random() < 0.05:
            rows.append((d, f"VENMO PAYMENT {rng.randint(10**9, 10**10)} WEB ID: 9000000004", "ACH_DEBIT", -money(15, 60)))
        if rng.random() < 0.015:
            rows.append((d, "ATM WITHDRAWAL 001234 05/12 BROADWAY NEW YORK NY", "ATM", -rng.choice([40, 60, 100])))
        if rng.random() < 0.02:
            rows.append((d, "Zelle payment from ALEX CHEN WFCT0ABCD1234", "QUICKPAY_CREDIT", money(20, 80)))
    rows += [(d, "CHASE CREDIT CRD AUTOPAY PPD ID: 1000000001", "LOAN_PMT", -amt) for d, amt in chase_pay]
    rows += [(d, "CAPITAL ONE MOBILE PMT WEB ID: 1000000002", "ACH_DEBIT", -amt) for d, amt in capone_pay]
    return rows


def write_chase_checking(path, rows, start_balance=6200.0):
    rows = sorted(rows, key=lambda r: r[0])
    bal = start_balance
    out = []
    for d, desc, typ, amt in rows:
        bal = round(bal + amt, 2)
        out.append((d, desc, typ, amt, bal))
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Details", "Posting Date", "Description", "Amount", "Type", "Balance", "Check or Slip #"])
        for d, desc, typ, amt, b in reversed(out):
            w.writerow(["DEBIT" if amt < 0 else "CREDIT", d.strftime("%m/%d/%Y"), desc, f"{amt:.2f}", typ, f"{b:.2f}", ""])


# ---------------- Fidelity (positions + activity, in Fidelity's own CSV layouts) ----------------
FID_ACCOUNTS = {
    "Z23456781": ("Individual", [
        ("VTI", "VANGUARD INDEX FDS VANGUARD TOTAL STK MKT ETF", 38.512, 312.40, 9850.00),
        ("VXUS", "VANGUARD STAR FDS VG TL INTL STK F ETF", 55.204, 68.15, 3420.00),
        ("FXAIX", "FIDELITY 500 INDEX FUND", 22.104, 231.80, 4310.00),
        ("AAPL", "APPLE INC", 8, 271.30, 1650.00),
        ("SPAXX**", "HELD IN MONEY MARKET", None, None, None, 1240.55),
    ]),
    "238123456": ("TRADITIONAL IRA", [
        ("FZROX", "FIDELITY ZERO TOTAL MARKET INDEX FUND", 17.3, 22.85, 360.00),
        ("SPAXX**", "HELD IN MONEY MARKET", None, None, None, 14.20),
    ]),
    "87654": ("ACME CORP 401(K) PLAN", [
        ("", "FID FREEDOM 2060 K6", 1450.221, 17.62, 21900.00),
        ("FXAIX", "FID 500 INDEX", 21.88, 231.80, 4100.00),
    ]),
}


def _fid_money(v, sign=False):
    if v is None:
        return "--"
    s = f"${abs(v):,.2f}"
    return ("-" if v < 0 else "+" if sign else "") + s


def write_fidelity_positions(path):
    lines = ["Account number,Account name,Symbol,Description,Quantity,Last price,Last price change,Current value,"
             "Today's gain/loss dollar,Today's gain/loss percent,Total gain/loss dollar,Total gain/loss percent,"
             "Percent of account,Cost basis total,Average cost basis,Type"]
    totals = {}
    for number, (name, rows) in FID_ACCOUNTS.items():
        acct_total = sum((r[5] if len(r) > 5 else r[2] * r[3]) for r in rows)
        totals[number] = round(acct_total, 2)
        for r in rows:
            if len(r) > 5:  # cash
                sym, desc, _, _, _, value = r
                lines.append(f'{number},"{name}",{sym},{desc},,,,"{_fid_money(value)}",,,,,{value / acct_total:.2%},,,Cash,')
                continue
            sym, desc, qty, price, cost = r
            value = round(qty * price, 2)
            gain = value - cost
            lines.append(f'{number},"{name}",{sym},"{desc}",{qty},{_fid_money(price)},{_fid_money(price * 0.004, True)},'
                         f'"{_fid_money(value)}",{_fid_money(value * 0.004, True)},+0.40%,"{_fid_money(gain, True)}",'
                         f'{gain / cost:+.2%},{value / acct_total:.2%},"{_fid_money(cost)}",{_fid_money(cost / qty)},Cash,')
    lines += ["", '"The data and information in this spreadsheet is provided to you solely for your use and is not for distribution."',
              "", f'"Date downloaded {TODAY.strftime("%b-%d-%Y")} 9:41 p.m ET"']
    path.write_text("\n".join(lines) + "\n")
    return totals


def write_fidelity_activity(path):
    rows = []
    d = date(START.year, START.month, 16)
    while d <= TODAY:
        rows.append((d, "Individual", "Z23456781", "Electronic Funds Transfer Received (Cash)", "", "No Description", "", "", 500.00))
        p = round(rng.uniform(280, 315), 2)
        rows.append((d + timedelta(days=1), "Individual", "Z23456781", "YOU BOUGHT VANGUARD INDEX FDS VANGUARD TOTAL STK MKT ETF (VTI) (Cash)",
                     "VTI", "VANGUARD INDEX FDS VANGUARD TOTAL STK MKT ETF", round(350 / p, 3), p, -350.00))
        p2 = round(rng.uniform(60, 69), 2)
        rows.append((d + timedelta(days=1), "Individual", "Z23456781", "YOU BOUGHT VANGUARD STAR FDS VG TL INTL STK F ETF (VXUS) (Cash)",
                     "VXUS", "VANGUARD STAR FDS VG TL INTL STK F ETF", round(150 / p2, 3), p2, -150.00))
        last = date(d.year + (d.month == 12), d.month % 12 + 1, 1) - timedelta(days=1)
        if last <= TODAY:
            div = round(rng.uniform(3.2, 4.8), 2)
            rows.append((last, "Individual", "Z23456781", "DIVIDEND RECEIVED FIDELITY GOVERNMENT MONEY MARKET (SPAXX) (Cash)", "SPAXX",
                         "FIDELITY GOVERNMENT MONEY MARKET", "", "", div))
            rows.append((last, "Individual", "Z23456781", "REINVESTMENT FIDELITY GOVERNMENT MONEY MARKET (SPAXX) (Cash)", "SPAXX",
                         "FIDELITY GOVERNMENT MONEY MARKET", div, 1.0, -div))
        if d.month in (3, 6, 9, 12):
            q = date(d.year, d.month, 26)
            if q <= TODAY:
                rows.append((q, "Individual", "Z23456781", "DIVIDEND RECEIVED VANGUARD INDEX FDS VANGUARD TOTAL STK MKT ETF (VTI) (Cash)",
                             "VTI", "VANGUARD INDEX FDS VANGUARD TOTAL STK MKT ETF", "", "", round(rng.uniform(38, 52), 2)))
            if d.month == 12:
                rows.append((date(d.year, 12, 22), "Individual", "Z23456781", "DIVIDEND RECEIVED VANGUARD STAR FDS VG TL INTL STK F ETF (VXUS) (Cash)",
                             "VXUS", "VANGUARD STAR FDS VG TL INTL STK F ETF", "", "", 61.20))
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 16)
    feb = date(TODAY.year, 2, 10)
    rows.append((feb, "TRADITIONAL IRA", "238123456", "CONTRIBUTION CURRENT YEAR (Cash)", "", "No Description", "", "", 400.00))
    rows.append((feb + timedelta(days=1), "TRADITIONAL IRA", "238123456", "YOU BOUGHT FIDELITY ZERO TOTAL MARKET INDEX FUND (FZROX) (Cash)",
                 "FZROX", "FIDELITY ZERO TOTAL MARKET INDEX FUND", 17.3, 20.80, -360.00))
    with open(path, "w", newline="") as f:
        f.write("\n\n")
        w = csv.writer(f)
        w.writerow(["Run Date", "Account", "Account Number", "Action", "Symbol", "Description", "Type", "Quantity",
                    "Price ($)", "Commission ($)", "Fees ($)", "Accrued Interest ($)", "Amount ($)", "Cash Balance ($)", "Settlement Date"])
        for (dd, acct, num, action, sym, desc, qty, price, amt) in sorted(rows, key=lambda r: r[0], reverse=True):
            w.writerow([dd.strftime("%m/%d/%Y"), acct, num, action, sym, desc, "Cash", qty, price, "", "", "", f"{amt:.2f}", "", ""])
        f.write('\n"The data and information in this spreadsheet is provided to you solely for your use."\n')


def value_history(final, monthly_contrib, months, drift=0.007, vol=0.035):
    """Month-end values ending exactly at `final`, worked backwards through contributions and returns."""
    vals = [final]
    for _ in range(months):
        r = rng.gauss(drift, vol)
        vals.append(max((vals[-1] - monthly_contrib) / (1 + r), 0))
    return list(reversed(vals))


def write_mapped_card(path):
    """A card from a bank with no built-in format, imported by mapping its columns."""
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Date", "Merchant", "Amount"])
        w.writerow([(TODAY - timedelta(days=40)).strftime("%m/%d/%Y"), "SQ *BLUE BOTTLE COFFEE", "-6.25"])
        w.writerow([(TODAY - timedelta(days=95)).strftime("%m/%d/%Y"), "LYFT *RIDE SUN 8PM", "-18.40"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "database" / "demo.db"))
    ap.add_argument("--files", default=str(ROOT / "database" / "demo_files"))
    args = ap.parse_args()
    if Path(args.db).resolve() == (ROOT / "database" / "finance.db").resolve():
        sys.exit("Refusing to write demo data into your real database.")
    os.environ["FINANCE_DB"] = args.db
    Path(args.db).unlink(missing_ok=True)
    for ext in ("-wal", "-shm"):
        Path(args.db + ext).unlink(missing_ok=True)
    files = Path(args.files)
    files.mkdir(parents=True, exist_ok=True)

    chase = chase_card_rows()
    capone = capone_card_rows()
    chase_pay, capone_pay = monthly_payments(chase), monthly_payments(capone, day=20)
    write_chase_card(files / "Chase1234_Activity_demo.CSV", chase, chase_pay)
    write_capone_card(files / "capital_one_card_demo.csv", capone, capone_pay)
    write_chase_checking(files / "Chase5678_Activity_demo.CSV", checking_rows(chase_pay, capone_pay))
    write_mapped_card(files / "store_card_demo.csv")
    fid_totals = write_fidelity_positions(files / f"Portfolio_Positions_{TODAY.strftime('%b-%d-%Y')}.csv")
    write_fidelity_activity(files / "Accounts_History_demo.csv")

    import db as dbmod
    from services.importers import parse_file
    from services.ingest import insert_rows, record_balance

    conn = dbmod.connect(args.db)
    dbmod.init_db(conn)

    def load(fname, name, typ, inst, mapping=None):
        parsed = parse_file(fname, (files / fname).read_bytes(), mapping)
        cur = conn.execute("INSERT INTO accounts (name, institution, type, mask, source) VALUES (?,?,?,?, 'csv')",
                           (name, inst, typ, parsed["meta"].get("mask")))
        aid = cur.lastrowid
        imp = conn.execute("INSERT INTO imports (account_id, filename, format, rows_total) VALUES (?,?,?,?)",
                           (aid, fname, parsed["format"], len(parsed["rows"]))).lastrowid
        added, skipped = insert_rows(conn, aid, parsed["rows"], "csv", imp)
        conn.execute("UPDATE imports SET rows_added=?, rows_skipped=? WHERE id=?", (added, skipped, imp))
        if parsed["meta"].get("ending_balance") is not None:
            record_balance(conn, aid, parsed["meta"]["ending_balance"], parsed["meta"]["ending_balance_date"])
        print(f"  {name}: {added} transactions ({parsed['label']})")
        return aid

    print("Importing demo files:")
    load("Chase5678_Activity_demo.CSV", "Chase Checking", "checking", "Chase")
    card = load("Chase1234_Activity_demo.CSV", "Chase Credit Card", "credit", "Chase")
    cap = load("capital_one_card_demo.csv", "Capital One Credit Card", "credit", "Capital One")
    store = load("store_card_demo.csv", "Store Card", "credit", "Example Bank",
                {"date": 0, "description": 1, "amount": 2, "has_header": True})
    # Card balances: the current (unpaid) month.
    for aid in (card, cap, store):
        owed = conn.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE account_id=? AND amount < 0 AND date >= ?",
                            (aid, TODAY.replace(day=1).isoformat())).fetchone()[0]
        record_balance(conn, aid, round(owed, 2), TODAY.isoformat())

    # A savings account with no export, tracked manually (or via Plaid).
    savings = conn.execute("INSERT INTO accounts (name, institution, type, source) VALUES "
                          "('High-Yield Savings', 'Online Bank', 'savings', 'manual')").lastrowid
    bal, rows, m = 12000.0, [], date(START.year, START.month, 1)
    while m <= TODAY:
        rows.append({"date": m.isoformat(), "amount": 500.0, "description": "Transfer from checking"})
        interest = round(bal * 0.039 / 12, 2)
        last = (date(m.year + (m.month == 12), m.month % 12 + 1, 1) - timedelta(days=1))
        if last <= TODAY:
            rows.append({"date": last.isoformat(), "amount": interest, "description": "Interest Paid"})
        bal += 500 + interest
        m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    insert_rows(conn, savings, rows, "manual")
    record_balance(conn, savings, round(bal, 2), TODAY.isoformat())
    print(f"  High-Yield Savings: {len(rows)} manual entries")

    # Fidelity: month-end value history first, then the real positions + activity files on top.
    from services import investment_import as inv
    from services.investments import insert_investment_rows, replace_holdings, set_contribution_override
    pos = inv.parse_positions((files / f"Portfolio_Positions_{TODAY.strftime('%b-%d-%Y')}.csv").read_text(),
                              f"Portfolio_Positions_{TODAY.strftime('%b-%d-%Y')}.csv")
    contrib = {"Z23456781": 500, "238123456": 0, "87654": 950}
    fid_ids = {}
    for a in pos["accounts"]:
        aid = conn.execute("INSERT INTO accounts (name, institution, type, subtype, mask, source) VALUES (?,?,?,?,?, 'csv')",
                           ({"brokerage": "Fidelity Brokerage", "traditional_ira": "Fidelity IRA", "401k": "ACME 401(k)"}[a["subtype"]],
                            "Fidelity", "investment", a["subtype"], inv.mask_of(a["number"]))).lastrowid
        fid_ids[a["key"]] = aid
        months = 14
        hist = value_history(a["value"], contrib[a["key"]], months)
        m = date(TODAY.year, TODAY.month, 1)
        for i, v in enumerate(reversed(hist[:-1])):
            m = date(m.year - (m.month == 1), (m.month - 2) % 12 + 1, 1)  # previous month
            month_end = date(m.year + (m.month == 12), m.month % 12 + 1, 1) - timedelta(days=1)
            if a["subtype"] == "traditional_ira" and month_end < date(TODAY.year, 2, 10):
                continue  # IRA opened this year
            record_balance(conn, aid, round(v, 2), month_end.isoformat())
        replace_holdings(conn, aid, a["holdings"], pos["as_of"], a["value"])
    act = inv.parse_activity((files / "Accounts_History_demo.csv").read_text(), "Accounts_History_demo.csv")
    for key in fid_ids:
        insert_investment_rows(conn, fid_ids[key], [r for r in act["rows"] if r["account_key"] == key], "csv")
    # 401(k) payroll contributions aren't in the Fidelity.com history; entered from a pay stub instead.
    set_contribution_override(conn, fid_ids["87654"], TODAY.year, 20900)
    print(f"  Fidelity: {len(pos['accounts'])} investment accounts, {len(act['rows'])} activity rows")

    # Budgets so the budget page has something to show.
    for name, amount in {"Groceries": 450, "Restaurants": 400, "Coffee Shops": 90, "Food Delivery": 120,
                         "Rideshare": 120, "Online Shopping": 150, "Subscriptions": 80, "Gym & Fitness": 260,
                         "Rent & Mortgage": 2150, "Utilities": 130, "Internet & Phone": 140,
                         "Entertainment": 60, "Alcohol & Bars": 80}.items():
        conn.execute("UPDATE categories SET budget=? WHERE name=?", (amount, name))

    # A tag so the Tags page has something to show: every travel purchase, tagged by hand.
    from services.tags import set_tags
    trips = conn.execute("INSERT INTO tags (name, color) VALUES ('Trips', '#2a78d6')").lastrowid
    travel = [r[0] for r in conn.execute(
        "SELECT t.id FROM transactions t JOIN categories c ON c.id = t.category_id WHERE c.group_name = 'Travel'")]
    set_tags(conn, travel, [trips], mode="add")
    print(f"  Tags: 'Trips' on {len(travel)} travel transactions")
    conn.commit()
    unc = conn.execute("SELECT COUNT(*) FROM transactions WHERE category_id IS NULL").fetchone()[0]
    total = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    print(f"Done: {total} transactions, {unc} uncategorized. DB: {args.db}")
    print(json.dumps({"files": str(files)}))


if __name__ == "__main__":
    main()
