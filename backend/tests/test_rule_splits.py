"""Rules that split a transaction across categories. All data is invented."""
import pytest

from services.rules import compute_split, validate_split


def test_percent_parts_round_to_cents_and_the_rest_absorbs_the_difference():
    parts = [{"category": 1, "percent": 33.33}, {"category": 2, "percent": 33.33}, {"category": 3}]
    assert compute_split(-100.01, parts) == [(-33.33, 1, ""), (-33.33, 2, ""), (-33.35, 3, "")]


def test_fixed_amount_and_rest_keep_the_sign():
    parts = [{"category": 1, "amount": 1200, "notes": "my half"}, {"category": None}]
    assert compute_split(2400.0, parts) == [(1200.0, 1, "my half"), (1200.0, None, "")]
    assert compute_split(-1000.0, parts) is None       # fixed part leaves nothing for the rest: no split
    assert compute_split(0, parts) is None


@pytest.mark.parametrize("parts, msg", [
    ([{"category": 1}], "2 to 20"),
    ([{"category": 1}, {"category": 2}], "exactly one"),
    ([{"category": 1, "percent": 50}, {"category": 2, "percent": 50}], "exactly one"),
    ([{"category": 1, "percent": 60}, {"category": 2, "percent": 40}, {"category": 3}], "less than 100"),
    ([{"category": 1, "percent": 10, "amount": 5}, {"category": 2}], "not both"),
    ([{"category": 1, "percent": "lots"}, {"category": 2}], "between 0 and 100"),
    ([{"category": 1, "amount": -5}, {"category": 2}], "more than 0"),
    ([{"category": "Groceries", "percent": 10}, {"category": 2}], "needs a category"),
    ("70/30", "2 to 20"),
])
def test_bad_splits_are_refused(parts, msg):
    assert msg in validate_split(parts)


def _cat(client, name):
    return next(c["id"] for c in client.get("/api/categories").get_json() if c["name"] == name)


def _txn(client, acct, day, amount, payee, **extra):
    r = client.post("/api/transactions", json={"account_id": acct, "date": day, "amount": amount, "payee": payee, **extra})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["id"]


def _row(client, tid):
    items = client.get("/api/transactions", query_string={"limit": 2000}).get_json()["items"]
    return next(x for x in items if x["id"] == tid)


def _parts(client, tid):
    return [(s["amount"], s["category_name"]) for s in _row(client, tid).get("splits", [])]


def _spending(client):
    s = client.get("/api/summary", query_string={"start": "2026-03-01", "end": "2026-03-31"}).get_json()
    return {c["name"]: c["amount"] for c in s["categories"]}


def _costco_rule(client, groceries_pct=70):
    return {"conditions": [{"field": "payee", "op": "contains", "value": "warehouse club"}],
            "actions": [{"field": "split", "value": [
                {"category": _cat(client, "Groceries"), "percent": groceries_pct},
                {"category": _cat(client, "Home & Furniture")}]}]}


@pytest.fixture()
def acct(client):
    return client.post("/api/accounts", json={"name": "Card", "type": "credit"}).get_json()["id"]


def test_rule_splits_existing_and_new_transactions(client, acct):
    first = _txn(client, acct, "2026-03-02", -200.0, "Example Warehouse Club")
    r = client.post("/api/rules", json=_costco_rule(client)).get_json()
    assert r["changed"] == 1
    assert _parts(client, first) == [(-140.0, "Groceries"), (-60.0, "Home & Furniture")]
    assert _spending(client) == {"Groceries": 140.0, "Home & Furniture": 60.0}

    second = _txn(client, acct, "2026-03-09", -50.0, "Example Warehouse Club", category_id=_cat(client, "Groceries"))
    assert _parts(client, second) == [(-35.0, "Groceries"), (-15.0, "Home & Furniture")]

    # Change the rule: the splits follow. Delete it: its splits go away.
    client.put(f"/api/rules/{r['id']}", json=_costco_rule(client, 50))
    assert _parts(client, first) == [(-100.0, "Groceries"), (-100.0, "Home & Furniture")]
    client.delete(f"/api/rules/{r['id']}")
    assert _row(client, first)["is_split_parent"] == 0
    assert _row(client, second)["is_split_parent"] == 0


def test_rules_leave_splits_you_made_or_removed_alone(client, acct):
    mine = _txn(client, acct, "2026-03-02", -200.0, "Example Warehouse Club")
    undone = _txn(client, acct, "2026-03-03", -100.0, "Example Warehouse Club")
    client.post(f"/api/transactions/{mine}/split", json={"splits": [
        {"amount": -190.0, "category_id": _cat(client, "Groceries")},
        {"amount": -10.0, "category_id": _cat(client, "Gifts & Donations")}]})
    client.post("/api/rules", json=_costco_rule(client))
    assert _parts(client, mine) == [(-190.0, "Groceries"), (-10.0, "Gifts & Donations")]
    assert _parts(client, undone) == [(-70.0, "Groceries"), (-30.0, "Home & Furniture")]

    client.delete(f"/api/transactions/{undone}/split")       # you took the rule's split off
    client.post("/api/rules/run")
    assert _row(client, undone)["is_split_parent"] == 0
    assert _row(client, undone)["split_locked"] == 1

    client.delete(f"/api/transactions/{undone}/split?auto=1")  # hand it back to the rules
    assert _parts(client, undone) == [(-70.0, "Groceries"), (-30.0, "Home & Furniture")]


def test_split_that_does_not_fit_is_skipped(client, acct):
    rent = {"conditions": [{"field": "payee", "op": "is", "value": "Example Property Co"}],
            "actions": [{"field": "split", "value": [
                {"category": _cat(client, "Rent & Mortgage"), "amount": 1200, "notes": "my share"},
                {"category": _cat(client, "Refunds & Reimbursements"), "notes": "roommate"}]}]}
    assert client.post("/api/rules", json=rent).status_code == 201
    big = _txn(client, acct, "2026-03-01", -2400.0, "Example Property Co")
    small = _txn(client, acct, "2026-03-02", -900.0, "Example Property Co")
    assert [(s["amount"], s["notes"]) for s in _row(client, big)["splits"]] == [(-1200.0, "my share"), (-1200.0, "roommate")]
    assert _row(client, small)["is_split_parent"] == 0


def test_saving_a_split_rule_checks_its_categories(client):
    rule = _costco_rule(client)
    rule["actions"][0]["value"][0]["category"] = 99999
    assert "no longer exists" in client.post("/api/rules", json=rule).get_json()["error"]
    bad = _costco_rule(client)
    bad["actions"][0]["value"].append({"category": None})
    assert "exactly one" in client.post("/api/rules", json=bad).get_json()["error"]


def test_deleting_a_category_keeps_the_split(client):
    rid = client.post("/api/rules", json=_costco_rule(client)).get_json()["id"]
    home, groceries = _cat(client, "Home & Furniture"), _cat(client, "Groceries")
    client.delete(f"/api/categories/{home}?merge_into={groceries}")
    rule = next(r for r in client.get("/api/rules").get_json() if r["id"] == rid)
    assert [p["category"] for p in rule["actions"][0]["value"]] == [groceries, groceries]
    client.delete(f"/api/categories/{groceries}")
    rule = next(r for r in client.get("/api/rules").get_json() if r["id"] == rid)
    assert [p["category"] for p in rule["actions"][0]["value"]] == [None, None]


def test_balance_history_counts_split_purchases(client, acct):
    """A split purchase used to drop out of past balances (neither the purchase nor its parts were counted)."""
    import db
    from services.analytics import balance_on
    tid = _txn(client, acct, "2026-03-05", -200.0, "Example Warehouse Club")
    client.post(f"/api/transactions/{tid}/split", json={"splits": [
        {"amount": -150.0, "category_id": _cat(client, "Groceries")},
        {"amount": -50.0, "category_id": _cat(client, "Home & Furniture")}]})
    conn = db.connect()
    conn.execute("INSERT INTO balance_snapshots (account_id, date, balance) VALUES (?, '2026-03-10', -500)", (acct,))
    conn.commit()
    assert balance_on(conn, {"id": acct, "type": "credit"}, "2026-03-01") == -300.0
