"""Parse Fidelity investment exports.

* Positions: Fidelity.com → Positions → Download (Portfolio_Positions_<date>.csv).
  One file covers every account on the login, including linked NetBenefits
  401(k)s. Fidelity changed header capitalization in 2026, so headers are
  matched case-insensitively.
* Activity: Fidelity.com → Activity & Orders → History → Download
  (History_for_Account_*.csv / Accounts_History.csv). Blank lines come before
  the header, a legal footer follows the data, and column order differs
  between single-account and all-accounts downloads, so columns are found by name.
"""
import csv
import io
import re
from datetime import date, datetime

from services.importers import parse_amount, parse_date

LIMITS = {  # IRS annual limits (under 50): IRA, 401(k) employee deferrals, 401(k) total incl. employer
    2025: {"ira": 7000, "401k": 23500, "401k_total": 70000},
    2026: {"ira": 7500, "401k": 24500, "401k_total": 72000},
    2027: {"ira": 7500, "401k": 25500, "401k_total": 75000},  # IR-2026-136 / Notice 2026-66
}


def limits_for(year):
    return LIMITS.get(year) or LIMITS[max(LIMITS)]


def _norm(h):
    return re.sub(r"\s+", " ", (h or "").replace("﻿", "").strip().lower())


def _grid(text):
    return list(csv.reader(io.StringIO(text)))


def _find_header(grid, required):
    for i, row in enumerate(grid[:40]):
        names = {_norm(c) for c in row}
        if required <= names:
            return i, [_norm(c) for c in row]
    return None, None


POSITIONS_REQUIRED = {"account number", "symbol", "description", "quantity", "current value"}
ACTIVITY_REQUIRED = {"run date", "action"}


def detect(text):
    grid = _grid(text)
    if _find_header(grid, POSITIONS_REQUIRED)[0] is not None:
        return "fidelity_positions"
    i, headers = _find_header(grid, ACTIVITY_REQUIRED)
    if i is not None and any(h.startswith("amount") for h in headers):
        return "fidelity_activity"
    return None


def guess_subtype(name):
    n = (name or "").upper()
    if "ROTH" in n and ("401" in n or "403" in n):
        return "roth_401k"
    if "ROTH" in n:
        return "roth_ira"
    if re.search(r"401\s*\(?K|403\s*\(?B|457|NETBENEFITS|\bPLAN\b|SAVINGS PLAN|RETIREMENT PLAN", n):
        return "401k"
    if "HSA" in n or "HEALTH SAVINGS" in n:
        return "hsa"
    if re.search(r"\bIRA\b|ROLLOVER|TRADITIONAL", n):
        return "traditional_ira"
    return "brokerage"


def classify_security(symbol, description):
    s = (symbol or "").upper().strip("*")
    d = (description or "").upper()
    if (symbol or "").endswith("**") or "MONEY MARKET" in d or re.fullmatch(r"[A-Z]{3}XX", s) or s in ("CORE", "CASH") \
            or "PENDING ACTIVITY" in d or s == "PENDING ACTIVITY":
        return "cash"
    if re.search(r"\b(CD|BOND|TREAS|T-BILL|NOTE|MUNI)\b", d) or re.fullmatch(r"[0-9A-Z]{9}", s) and any(ch.isdigit() for ch in s):
        return "bond"
    if " ETF" in d or d.endswith("ETF") or "ISHARES" in d or "SPDR" in d or s in ETF_SYMBOLS:
        return "etf"
    if re.fullmatch(r"[A-Z]{4}X", s) or not s or re.search(r"\bFUND\b|INDEX|FREEDOM|TARGET|\bK6\b|INSTL|INST\b|TRUST", d):
        return "mutual_fund"
    return "stock"


ETF_SYMBOLS = {"VTI", "VOO", "VXUS", "SPY", "QQQ", "IVV", "SCHD", "BND", "VEA", "VWO", "VT", "ITOT", "IXUS", "AGG",
               "VUG", "VTV", "VGT", "SCHB", "SCHX", "SPLG", "FTEC", "IWM", "DIA", "VNQ", "BNDX", "VIG",
               "VYM", "QQQM", "SCHG", "FBND"}


def security_key(symbol, description):
    s = (symbol or "").strip().rstrip("*").upper()
    if s and s not in ("PENDING ACTIVITY",):
        return s
    return "name:" + re.sub(r"\s+", " ", (description or "Unknown").strip().upper())


def _as_of(text, filename):
    m = re.search(r"Date downloaded\s+([A-Za-z]{3})-(\d{1,2})-(\d{4})", text)
    if m:
        return datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%b %d %Y").date().isoformat()
    m = re.search(r"([A-Za-z]{3})-(\d{1,2})-(\d{4})", filename or "")
    if m:
        try:
            return datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%b %d %Y").date().isoformat()
        except ValueError:
            pass
    return date.today().isoformat()


def parse_positions(text, filename=""):
    grid = _grid(text)
    i, headers = _find_header(grid, POSITIONS_REQUIRED)
    col = {h: n for n, h in enumerate(headers)}
    accounts = {}
    for row in grid[i + 1:]:
        if len(row) < len(headers) - 3:
            continue  # footer / disclaimer lines
        get = lambda name: row[col[name]].strip() if name in col and col[name] < len(row) else ""
        number = get("account number")
        if not number or number.lower().startswith(("the data", "date downloaded", "brokerage services")):
            continue
        symbol, desc = get("symbol"), get("description")
        value = parse_amount(get("current value"))
        if value is None:
            continue
        # Placeholder rows for empty/unfunded accounts: "**" or blank symbol, no description, $0.00.
        if not desc and symbol.strip("* ") == "" and not value:
            continue
        acct = accounts.setdefault(number, {"key": number, "number": number, "name": get("account name") or number,
                                            "holdings": [], "value": 0.0})
        cost = parse_amount(get("cost basis total"))
        qty = parse_amount(get("quantity"))
        price = parse_amount(get("last price"))
        acls = classify_security(symbol, desc)
        acct["holdings"].append({
            "key": security_key(symbol, desc), "symbol": symbol.rstrip("*") or None, "name": desc or symbol,
            "quantity": qty, "price": price, "value": value, "cost_basis": cost if acls != "cash" else value,
            "asset_class": acls,
        })
        acct["value"] = round(acct["value"] + value, 2)
    for a in accounts.values():
        a["subtype"] = guess_subtype(a["name"])
    return {"as_of": _as_of(text, filename), "accounts": list(accounts.values())}


ACTION_TYPES = [
    (r"CHANGE IN MARKET VALUE", "valuation"),  # 401(k) price moves, not a transaction
    (r"REVENUE CREDIT", "fee"),                # plan fee rebate (positive amount)
    (r"YOU BOUGHT|BOUGHT", "buy"),
    (r"YOU SOLD|SOLD", "sell"),
    (r"REINVESTMENT", "reinvest"),
    (r"DIVIDEND|CAP(ITAL)? GAIN|DISTRIBUTION", "dividend"),
    (r"INTEREST", "interest"),
    (r"CONTRIBUTION|CONTR\b|PARTIC|EMPLOYER|MATCH|ELECTRONIC FUNDS TRANSFER RECEIVED|TRANSFERRED FROM|DIRECT DEPOSIT|"
     r"DEPOSIT|ROLLOVER", "contribution"),
    (r"ELECTRONIC FUNDS TRANSFER PAID|TRANSFERRED TO|DISBURSEMENT|WITHDRAWAL|DISTR\b", "withdrawal"),
    (r"FEE|COMMISSION|ADVISORY", "fee"),
]


def classify_action(action, symbol, description):
    a = (action or "").upper()
    kind = next((t for rx, t in ACTION_TYPES if re.search(rx, a)), "other")
    is_cash_fund = classify_security(symbol, description) == "cash" or re.search(r"\([A-Z]{3}XX\)", a)
    if kind in ("buy", "sell") and is_cash_fund:
        return "sweep"  # moving money into/out of the core money market, not a real trade
    if kind == "reinvest" and is_cash_fund:
        return "sweep"
    return kind


def _account_key_from_filename(filename):
    m = re.search(r"History_for_Account_([A-Z0-9-]+)", filename or "", re.I)
    return m.group(1) if m else None


def parse_activity(text, filename=""):
    grid = _grid(text)
    i, headers = _find_header(grid, ACTIVITY_REQUIRED)
    col = {}
    for n, h in enumerate(headers):
        base = re.sub(r"\s*\(.*\)$", "", h)  # "price ($)" -> "price"
        col.setdefault(base, n)
    default_key = _account_key_from_filename(filename)
    rows, accounts = [], {}
    for row in grid[i + 1:]:
        get = lambda name: row[col[name]].strip() if name in col and col[name] < len(row) else ""
        try:
            d = parse_date(get("run date"))
        except ValueError:
            continue  # blank lines, legal footer
        action = get("action")
        symbol = get("symbol")
        desc = get("description") or get("security description")
        if desc.lower() == "no description":
            desc = ""
        number = get("account number") or default_key or get("account") or "Account"
        name = get("account") or number
        amount = parse_amount(get("amount")) or 0.0
        kind = classify_action(action, symbol, desc)
        year = None
        if kind == "contribution":
            year = int(d[:4]) - 1 if re.search(r"PRIOR YEAR", action, re.I) else int(d[:4])
        rows.append({
            "account_key": number, "date": d, "type": kind, "contribution_year": year,
            "symbol": symbol.rstrip("*") or None, "security_name": desc,
            "quantity": parse_amount(get("quantity")), "price": parse_amount(get("price")),
            "amount": amount, "fees": (parse_amount(get("fees")) or 0) + (parse_amount(get("commission")) or 0) or None,
            "description": action,
        })
        acct = accounts.setdefault(number, {"key": number, "number": number, "name": name, "txn_count": 0})
        acct["txn_count"] += 1
    for a in accounts.values():
        a["subtype"] = guess_subtype(a["name"])
    return {"rows": rows, "accounts": list(accounts.values())}


def mask_of(number):
    digits = re.sub(r"[^0-9A-Za-z]", "", number or "")
    return digits[-4:] if digits else None
