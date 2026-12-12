"""Parse bank export files into normalized rows.

Each parsed row is a dict: date (YYYY-MM-DD), amount (signed, negative = outflow),
description, bank_category, external_id (optional), balance (optional).

Supported automatically:
  * Chase credit card CSV  (Transaction Date, Post Date, Description, Category, Type, Amount, Memo)
  * Chase checking CSV     (Details, Posting Date, Description, Amount, Type, Balance, Check or Slip #)
  * Capital One card CSV   (Transaction Date, Posted Date, Card No., Description, Category, Debit, Credit)
  * Capital One 360 CSV    (Account Number, Transaction Description, Transaction Date, Transaction Type, Transaction Amount, Balance)
  * Wells Fargo CSV (no header): date, amount, *, check #, description
  * American Express CSV   (Date, Description, [Card Member, Account #,] Amount, Extended Details, ..., Category)
                           with "Include all additional transaction details"; charges are positive
  * Bank of America card   (Posted Date, Reference Number, Payee, Address, Amount)
  * Bank of America bank   (a summary block, then Date, Description, Amount, Running Bal.)
  * OFX / QFX files from any bank (uses each transaction's FITID to avoid duplicates)
Anything else falls back to a column mapping chosen in the UI.
"""
import csv
import io
import re
from datetime import datetime

DATE_FORMATS = ["%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d", "%Y/%m/%d", "%m-%d-%Y", "%d %b %Y", "%b %d, %Y", "%Y%m%d"]


class ImportErrorMsg(Exception):
    pass


def parse_date(value, fmt=None):
    value = (value or "").strip()
    if not value:
        raise ValueError("empty date")
    candidates = [value]
    if "T" in value or " " in value:
        candidates.append(re.split(r"[T ]", value)[0])
    for v in candidates:
        for f in ([fmt] if fmt else DATE_FORMATS):
            try:
                return datetime.strptime(v, f).date().isoformat()
            except ValueError:
                continue
    raise ValueError(f"unrecognized date {value!r}")


def parse_amount(value):
    if value is None:
        return None
    s = str(value).strip().replace("$", "").replace(",", "")
    if not s:
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    try:
        n = float(s)
    except ValueError:
        return None
    return -n if neg else n


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _norm(h):
    return re.sub(r"\s+", " ", (h or "").strip().lower())


FORMATS = {
    "chase_card": {"label": "Chase credit card (CSV)", "institution": "Chase", "type": "credit",
                   "headers": {"transaction date", "post date", "description", "category", "type", "amount"}},
    "chase_bank": {"label": "Chase checking/savings (CSV)", "institution": "Chase", "type": "checking",
                   "headers": {"details", "posting date", "description", "amount", "type", "balance"}},
    "capone_card": {"label": "Capital One credit card (CSV)", "institution": "Capital One", "type": "credit",
                    "headers": {"transaction date", "posted date", "card no.", "description", "category", "debit", "credit"}},
    "capone_bank": {"label": "Capital One 360 (CSV)", "institution": "Capital One", "type": "checking",
                    "headers": {"transaction description", "transaction date", "transaction type", "transaction amount"}},
    "amex": {"label": "American Express (CSV)", "institution": "American Express", "type": "credit",
             "headers": {"date", "description", "amount", "extended details"}},
    "bofa_card": {"label": "Bank of America credit card (CSV)", "institution": "Bank of America", "type": "credit",
                  "headers": {"posted date", "reference number", "payee", "amount"}},
    "bofa_bank": {"label": "Bank of America checking/savings (CSV)", "institution": "Bank of America", "type": "checking",
                  "headers": {"date", "description", "amount", "running bal."}},
    "wells_fargo": {"label": "Wells Fargo (CSV, no header)", "institution": "Wells Fargo", "type": "credit", "headers": set()},
    "ofx": {"label": "OFX / QFX", "institution": "", "type": "checking", "headers": set()},
    "generic": {"label": "Other CSV (map columns)", "institution": "", "type": "checking", "headers": set()},
}


def _read_csv(text):
    sample = text[:4096]
    try:
        delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        delimiter = ","
    # Only the delimiter is sniffed: Amex wraps references in single quotes, which
    # the sniffer would otherwise take for the quote character.
    return [r for r in csv.reader(io.StringIO(text), delimiter=delimiter) if any(c.strip() for c in r)]


def detect(filename, data: bytes):
    """Return (format_key, text, rows) where rows is the raw CSV grid (or None for OFX)."""
    text = _decode(data)
    head = text.lstrip()[:500].upper()
    if (filename or "").lower().endswith((".ofx", ".qfx")) or "<OFX>" in text.upper() or head.startswith("OFXHEADER"):
        return "ofx", text, None
    grid = _read_csv(text)
    if not grid:
        raise ImportErrorMsg("The file is empty.")
    headers = {_norm(h) for h in grid[0]}
    for key, spec in FORMATS.items():
        if spec["headers"] and spec["headers"] <= headers:
            return key, text, grid
    # Bank of America checking puts a balance summary above the real header row.
    for i, row in enumerate(grid[:12]):
        if FORMATS["bofa_bank"]["headers"] <= {_norm(h) for h in row}:
            return "bofa_bank", text, grid[i:]
    # Wells Fargo: no header, 5 columns, date then amount.
    first = grid[0]
    if len(first) == 5 and first[2].strip() == "*":
        try:
            parse_date(first[0]); float(first[1])
            return "wells_fargo", text, grid
        except ValueError:
            pass
    return "generic", text, grid


def _row_dicts(grid):
    headers = [_norm(h) for h in grid[0]]
    for row in grid[1:]:
        yield {h: (row[i].strip() if i < len(row) else "") for i, h in enumerate(headers)}


def parse_chase_card(grid):
    out = []
    for r in _row_dicts(grid):
        amt = parse_amount(r.get("amount"))
        if amt is None:
            continue
        cat = r.get("category") or ""
        typ = r.get("type") or ""
        out.append({
            "date": parse_date(r["transaction date"]),
            "amount": amt,
            "description": r.get("description", ""),
            "bank_category": "|".join(x for x in (cat, typ if typ.lower() == "payment" else "") if x) or None,
            "memo": r.get("memo") or "",
        })
    return out


def parse_chase_bank(grid):
    out = []
    for r in _row_dicts(grid):
        amt = parse_amount(r.get("amount"))
        if amt is None:
            continue
        out.append({
            "date": parse_date(r["posting date"]),
            "amount": amt,
            "description": r.get("description", ""),
            "bank_category": r.get("type") or None,
            "balance": parse_amount(r.get("balance")),
        })
    return out


def parse_capone_card(grid):
    out = []
    for r in _row_dicts(grid):
        debit = parse_amount(r.get("debit")) or 0.0
        credit = parse_amount(r.get("credit")) or 0.0
        if not debit and not credit:
            continue
        out.append({
            "date": parse_date(r["transaction date"]),
            "amount": round(credit - debit, 2),
            "description": r.get("description", ""),
            "bank_category": r.get("category") or None,
            "mask": (r.get("card no.") or "").strip()[-4:] or None,
        })
    return out


def parse_capone_bank(grid):
    out = []
    for r in _row_dicts(grid):
        amt = parse_amount(r.get("transaction amount"))
        if amt is None:
            continue
        typ = (r.get("transaction type") or "").lower()
        amt = -abs(amt) if typ == "debit" else abs(amt) if typ == "credit" else amt
        out.append({
            "date": parse_date(r["transaction date"]),
            "amount": amt,
            "description": r.get("transaction description", ""),
            "bank_category": None,
            "balance": parse_amount(r.get("balance")),
            "mask": (r.get("account number") or "")[-4:] or None,
        })
    return out


def parse_amex(grid):
    out = []
    for r in _row_dicts(grid):
        amt = parse_amount(r.get("amount"))
        if amt is None:
            continue
        acct = re.sub(r"\D", "", r.get("account #") or "")
        out.append({
            "date": parse_date(r["date"]),
            "amount": -amt,  # Amex lists charges as positive
            "description": r.get("description", ""),
            # "Travel-Airline" -> "Airline|Travel": try the detail before the broad group
            "bank_category": "|".join(reversed((r.get("category") or "").split("-", 1))) or None,
            "external_id": (r.get("reference") or "").strip("' ") or None,
            "mask": acct or None,
        })
    return out


def parse_bofa_card(grid):
    out = []
    for r in _row_dicts(grid):
        amt = parse_amount(r.get("amount"))
        if amt is None:
            continue
        out.append({
            "date": parse_date(r["posted date"]),
            "amount": amt,
            "description": r.get("payee", ""),
            "bank_category": None,
            "external_id": r.get("reference number") or None,
        })
    return out


def parse_bofa_bank(grid):
    out = []
    for r in _row_dicts(grid):
        amt = parse_amount(r.get("amount"))
        if amt is None:  # the "Beginning balance" line has no amount
            continue
        out.append({
            "date": parse_date(r["date"]),
            "amount": amt,
            "description": r.get("description", ""),
            "bank_category": None,
            "running": parse_amount(r.get("running bal.")),
        })
    # Rows run oldest first, so only the last running balance is today's.
    for r in out:
        running = r.pop("running")
    if out and running is not None:
        out[-1]["balance"] = running
    return out


def parse_wells_fargo(grid):
    out = []
    for row in grid:
        if len(row) < 5:
            continue
        amt = parse_amount(row[1])
        if amt is None:
            continue
        out.append({"date": parse_date(row[0]), "amount": amt, "description": row[4], "bank_category": None})
    return out


def _ofx_tag(block, tag):
    m = re.search(rf"<{tag}>([^<\r\n]*)", block, re.IGNORECASE)
    return m.group(1).strip() if m else None


def parse_ofx(text):
    out = []
    for block in re.findall(r"<STMTTRN>(.*?)(?:</STMTTRN>|(?=<STMTTRN>)|(?=</BANKTRANLIST>))", text, re.S | re.I):
        posted = _ofx_tag(block, "DTPOSTED")
        amt = parse_amount(_ofx_tag(block, "TRNAMT"))
        if not posted or amt is None:
            continue
        name = _ofx_tag(block, "NAME") or ""
        memo = _ofx_tag(block, "MEMO") or ""
        out.append({
            "date": parse_date(posted[:8], "%Y%m%d"),
            "amount": amt,
            "description": name if len(name) >= len(memo) or not memo else f"{name} {memo}".strip(),
            "bank_category": None,
            "external_id": _ofx_tag(block, "FITID"),
        })
    meta = {}
    # Look only within a short window after each <LEDGERBAL>, so a huge file can't make this search slow.
    for m in re.finditer(r"<LEDGERBAL>", text, re.I):
        window = text[m.end():m.end() + 400]
        amt = re.search(r"<BALAMT>([^<\r\n]+)", window, re.I)
        when = re.search(r"<DTASOF>(\d{8})", window, re.I)
        if amt and when:
            meta["ending_balance"] = parse_amount(amt.group(1))
            meta["ending_balance_date"] = parse_date(when.group(1), "%Y%m%d")
            break
    acct = _ofx_tag(text, "ACCTID")
    if acct:
        meta["mask"] = acct[-4:]
    org = _ofx_tag(text, "ORG")
    if org:
        meta["institution"] = org
    if re.search(r"<CCSTMTRS>|<CCACCTFROM>", text, re.I):
        meta["type"] = "credit"
    else:
        t = (_ofx_tag(text, "ACCTTYPE") or "").lower()
        if t in ("checking", "savings"):
            meta["type"] = t
    return out, meta


def parse_generic(grid, mapping):
    """mapping: {date, description, amount | (debit, credit), flip, date_format, has_header, category}"""
    if not mapping or mapping.get("date") in (None, "") or mapping.get("description") in (None, ""):
        raise ImportErrorMsg("Choose which columns hold the date, description and amount.")
    start = 1 if mapping.get("has_header", True) else 0
    idx = lambda k: int(mapping[k]) if mapping.get(k) not in (None, "") else None
    di, desc_i, ai, dbi, cri, ci = idx("date"), idx("description"), idx("amount"), idx("debit"), idx("credit"), idx("category")
    if ai is None and dbi is None and cri is None:
        raise ImportErrorMsg("Choose an amount column, or debit and credit columns.")
    out = []
    for row in grid[start:]:
        cell = lambda i: row[i].strip() if i is not None and i < len(row) else ""
        try:
            date = parse_date(cell(di), mapping.get("date_format") or None)
        except ValueError:
            continue
        if ai is not None:
            amt = parse_amount(cell(ai))
            if amt is None:
                continue
        else:
            amt = (parse_amount(cell(cri)) or 0.0) - abs(parse_amount(cell(dbi)) or 0.0)
        if mapping.get("flip"):
            amt = -amt
        out.append({"date": date, "amount": round(amt, 2), "description": cell(desc_i),
                    "bank_category": cell(ci) or None})
    return out


def guess_from_filename(filename):
    name = filename or ""
    m = re.match(r"(?i)chase(\d{4})_", name)
    if m:
        return {"institution": "Chase", "mask": m.group(1)}
    return {}


def parse_file(filename, data: bytes, mapping=None):
    """Return dict(format, label, rows, meta, headers, preview_grid)."""
    fmt, text, grid = detect(filename, data)
    meta = {"institution": FORMATS[fmt]["institution"], "type": FORMATS[fmt]["type"]}
    meta.update({k: v for k, v in guess_from_filename(filename).items() if v})
    headers, preview = None, None
    if fmt == "ofx":
        rows, extra = parse_ofx(text)
        meta.update(extra)
    else:
        headers = grid[0]
        preview = grid[:8]
        if fmt == "generic":
            rows = parse_generic(grid, mapping) if mapping else []
        else:
            rows = {
                "chase_card": parse_chase_card, "chase_bank": parse_chase_bank,
                "capone_card": parse_capone_card, "capone_bank": parse_capone_bank,
                "wells_fargo": parse_wells_fargo, "amex": parse_amex,
                "bofa_card": parse_bofa_card, "bofa_bank": parse_bofa_bank,
            }[fmt](grid)
    masks = {r.get("mask") for r in rows if r.get("mask")}
    if len(masks) == 1 and not meta.get("mask"):
        meta["mask"] = masks.pop()
    balances = [r for r in rows if r.get("balance") is not None]
    if balances and "ending_balance" not in meta:
        latest = max(balances, key=lambda r: r["date"])
        # Chase lists newest first; among rows on the latest date the first listed is the newest.
        same_day = [r for r in balances if r["date"] == latest["date"]]
        meta["ending_balance"] = same_day[0]["balance"]
        meta["ending_balance_date"] = latest["date"]
    return {"format": fmt, "label": FORMATS[fmt]["label"], "rows": rows, "meta": meta,
            "headers": headers, "preview_grid": preview}
