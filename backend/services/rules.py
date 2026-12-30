"""Rule engine, modelled on Actual Budget.

A rule has conditions (all must match) and actions (all run). Rules run in
three stages: pre, then default, then post. Inside a stage, built-in rules run
before your own rules, and broad rules run before specific ones, so the most
specific rule's action is the one that sticks.

Condition fields:
  imported_payee  raw bank description (never changes)
  payee           display name at the moment the rule runs
  account         account id
  amount          signed amount (negative = outflow)
  outflow         absolute amount of money leaving (no match on inflows)
  inflow          amount of money arriving (no match on outflows)
  bank_category   category the bank assigned
  notes
  date            YYYY-MM-DD; ops eq/is (on), lt (before), gt (after), lte, gte, between (both ends included)
Operators: is, is_not, contains, not_contains, starts_with, ends_with,
           matches (regex), one_of, eq, gt, gte, lt, lte, between
Actions:   payee, category (id), notes (only fills empty notes),
           tag (id; adds the tag unless you've set the transaction's tags by hand),
           split (list of parts; see validate_split. The last matching split wins, and a split
                  you made or removed by hand is left alone)
"""
import json
from datetime import date

import regex  # like re, but with a match timeout
from functools import lru_cache

STAGES = {"pre": 0, "default": 1, "post": 2}
OP_SCORE = {
    "is": 10, "one_of": 9, "eq": 8, "starts_with": 6, "ends_with": 6, "between": 5,
    "contains": 4, "gt": 3, "gte": 3, "lt": 3, "lte": 3, "matches": 2,
    "is_not": 1, "not_contains": 1,
}
MAX_PATTERN = 2000  # well above the longest built-in rule (~360)
REGEX_TIMEOUT = 0.05  # seconds per match
STRING_FIELDS = {"imported_payee", "payee", "bank_category", "notes"}
NUMBER_FIELDS = {"amount", "outflow", "inflow"}
DATE_FIELDS = {"date"}
DATE_OPS = {"eq", "is", "lt", "gt", "lte", "gte", "between"}


def _iso(v):
    """A YYYY-MM-DD string, or None if v isn't one."""
    try:
        return date.fromisoformat(str(v)).isoformat() if v not in (None, "") else None
    except ValueError:
        return None


@lru_cache(maxsize=2048)
def _regex(pattern):
    if len(pattern) > MAX_PATTERN:
        return None
    try:
        return regex.compile(pattern, regex.IGNORECASE)
    except regex.error:
        return None


def _search(rx, text):
    """Like rx.search, but a pattern that runs away (e.g. (a+)+$) counts as no match instead of hanging the app."""
    try:
        return rx.search(text, timeout=REGEX_TIMEOUT) is not None
    except TimeoutError:
        return False


def specificity(rule):
    score = 0.0
    for c in rule["conditions"]:
        score += OP_SCORE.get(c.get("op"), 0)
        if c.get("op") in ("contains", "starts_with", "ends_with") and isinstance(c.get("value"), str):
            score += min(len(c["value"]), 40) / 100.0
    return score


def rank_rules(rules):
    """Sort rules into execution order."""
    def key(r):
        return (STAGES.get(r["stage"], 1), 0 if r.get("origin") == "builtin" else 1, specificity(r), r.get("id") or 0)
    return sorted((r for r in rules if r.get("enabled", 1)), key=key)


def _field_value(txn, field):
    if field == "account":
        return txn.get("account_id")
    if field == "outflow":
        a = txn.get("amount") or 0
        return -a if a < 0 else None
    if field == "inflow":
        a = txn.get("amount") or 0
        return a if a > 0 else None
    return txn.get(field)


def condition_matches(cond, txn):
    field, op, value = cond.get("field"), cond.get("op"), cond.get("value")
    actual = _field_value(txn, field)

    if field == "account":
        ids = value if isinstance(value, list) else [value]
        ids = {int(v) for v in ids if v not in (None, "")}
        hit = actual in ids
        return (not hit) if op == "is_not" else hit

    if field in DATE_FIELDS:
        actual = _iso(actual)
        if actual is None:
            return False
        if op == "between":
            ends = [_iso(v) for v in value] if isinstance(value, (list, tuple)) and len(value) == 2 else [None]
            if None in ends:
                return False
            lo, hi = sorted(ends)
            return lo <= actual <= hi
        v = _iso(value)
        if v is None:
            return False
        return {
            "eq": actual == v, "is": actual == v,
            "gt": actual > v, "gte": actual >= v, "lt": actual < v, "lte": actual <= v,
        }.get(op, False)

    if field in NUMBER_FIELDS:
        if actual is None:
            return False
        try:
            if op == "between":
                lo, hi = sorted(float(v) for v in value)
                return lo <= actual <= hi
            v = float(value)
        except (TypeError, ValueError):
            return False
        return {
            "eq": abs(actual - v) < 0.005, "is": abs(actual - v) < 0.005,
            "gt": actual > v, "gte": actual >= v, "lt": actual < v, "lte": actual <= v,
        }.get(op, False)

    text = (actual or "").lower()
    if op == "one_of":
        options = value if isinstance(value, list) else [value]
        return text in {str(o).lower() for o in options}
    if op == "matches":
        rx = _regex(value or "")
        return bool(rx and _search(rx, actual or ""))
    v = str(value or "").lower()
    return {
        "is": text == v,
        "is_not": text != v,
        "contains": v in text,
        "not_contains": v not in text,
        "starts_with": text.startswith(v),
        "ends_with": text.endswith(v),
    }.get(op, False)


def rule_matches(rule, txn):
    conds = rule["conditions"]
    return bool(conds) and all(condition_matches(c, txn) for c in conds)


def apply_rules(txn, ranked_rules):
    """Mutate txn (a dict) in place by running every matching rule.

    Respects txn['category_locked'], txn['payee_locked'] and txn['tags_locked'].
    Tags from matching rules are collected in txn['tag_ids'] (a set).
    Returns the list of rule ids that matched.
    """
    matched = []
    for rule in ranked_rules:
        if not rule_matches(rule, txn):
            continue
        matched.append(rule.get("id"))
        for action in rule["actions"]:
            f, v = action.get("field"), action.get("value")
            if f == "category" and not txn.get("category_locked"):
                txn["category_id"] = int(v) if v not in (None, "") else None
            elif f == "payee" and not txn.get("payee_locked") and v:
                txn["payee"] = v
            elif f == "notes" and not txn.get("notes") and v:
                txn["notes"] = v
            elif f == "tag" and not txn.get("tags_locked") and v not in (None, ""):
                txn.setdefault("tag_ids", set()).add(int(v))
            elif f == "split" and not txn.get("split_locked"):
                txn["split"] = v
    return matched


def load_rules(conn):
    rows = conn.execute("SELECT * FROM rules").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["conditions"] = json.loads(d["conditions"])
        d["actions"] = json.loads(d["actions"])
        out.append(d)
    return out


MAX_SPLIT_PARTS = 20


def _number(v):
    if isinstance(v, bool):
        return None
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return n if n == n and abs(n) != float("inf") else None


def validate_split(parts):
    """A split is 2-20 parts: {category: id or null, notes?: text, and percent or amount or neither}.
    Exactly one part has neither: it gets the rest, so the parts always add up to the transaction.
    Returns an error string or None."""
    if not isinstance(parts, list) or not 2 <= len(parts) <= MAX_SPLIT_PARTS:
        return f"a split needs 2 to {MAX_SPLIT_PARTS} parts"
    rest, percent = 0, 0.0
    for part in parts:
        if not isinstance(part, dict):
            return "each split part needs a category"
        cat = part.get("category")
        if cat is not None and (isinstance(cat, bool) or not str(cat).isdigit()):
            return "each split part needs a category"
        if not isinstance(part.get("notes", ""), str) or len(part.get("notes", "")) > 200:
            return "a split part's note must be text under 200 characters"
        has_p, has_a = part.get("percent") not in (None, ""), part.get("amount") not in (None, "")
        if has_p and has_a:
            return "a split part takes a percent or an amount, not both"
        if has_p:
            n = _number(part["percent"])
            if n is None or not 0 < n < 100:
                return "a split percent must be between 0 and 100"
            percent += n
        elif has_a:
            n = _number(part["amount"])
            if n is None or n <= 0:
                return "a split amount must be more than 0"
        else:
            rest += 1
    if rest != 1:
        return "exactly one split part gets the rest"
    if percent >= 100:
        return "split percents must add up to less than 100, leaving something for the rest"
    return None


def compute_split(amount, parts):
    """[(signed amount, category id or None, notes)] for a transaction of this amount, in the parts' order.
    None when the split doesn't fit (fixed amounts leave nothing for the rest), so the rule skips it."""
    total = round(abs(amount or 0) * 100)
    if not total or validate_split(parts):
        return None
    sign = -1 if amount < 0 else 1
    cents = []
    for part in parts:
        if part.get("percent") not in (None, ""):
            cents.append(round(total * float(part["percent"]) / 100))
        elif part.get("amount") not in (None, ""):
            cents.append(round(float(part["amount"]) * 100))
        else:
            cents.append(None)
    rest = total - sum(c for c in cents if c is not None)
    cents = [rest if c is None else c for c in cents]
    if any(c <= 0 for c in cents):
        return None
    return [(sign * c / 100, int(p["category"]) if p.get("category") is not None else None, p.get("notes") or "")
            for c, p in zip(cents, parts)]


def validate_rule(data):
    """Return an error string or None."""
    if data.get("stage", "default") not in STAGES:
        return "stage must be pre, default or post"
    conds, acts = data.get("conditions"), data.get("actions")
    if not isinstance(conds, list) or not conds:
        return "a rule needs at least one condition"
    if not isinstance(acts, list) or not acts:
        return "a rule needs at least one action"
    for c in conds:
        if c.get("op") not in OP_SCORE:
            return f"unknown operator {c.get('op')!r}"
        if c.get("field") not in STRING_FIELDS | NUMBER_FIELDS | DATE_FIELDS | {"account"}:
            return f"unknown field {c.get('field')!r}"
        if c.get("field") in DATE_FIELDS:
            if c.get("op") not in DATE_OPS:
                return f"a date can't use {c.get('op')!r}"
            v = c.get("value")
            ends = v if c.get("op") == "between" else [v]
            if not isinstance(ends, (list, tuple)) or len(ends) != (2 if c.get("op") == "between" else 1) \
                    or any(_iso(e) is None for e in ends):
                return "a date condition needs dates like 2026-03-01"
        if c.get("op") == "matches" and _regex(c.get("value") or "") is None:
            return f"invalid regular expression {c.get('value')!r} (at most {MAX_PATTERN} characters)"
    for a in acts:
        if a.get("field") not in ("payee", "category", "notes", "tag", "split"):
            return f"unknown action field {a.get('field')!r}"
        if a.get("field") == "split":
            err = validate_split(a.get("value"))
            if err:
                return err
        if a.get("field") == "tag":
            v = a.get("value")
            if isinstance(v, bool) or not str(v).isdigit():
                return "a tag action needs a tag"
    return None
