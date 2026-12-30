"""Date conditions in rules. All data is invented."""
import pytest

from services.rules import condition_matches, validate_rule

TXN = {"date": "2026-03-05", "amount": -10.0, "payee": "Cafe Example"}


@pytest.mark.parametrize("op, value, hit", [
    ("eq", "2026-03-05", True), ("eq", "2026-03-04", False),
    ("lt", "2026-03-05", False), ("lt", "2026-03-06", True),
    ("lte", "2026-03-05", True), ("gt", "2026-03-04", True), ("gte", "2026-03-06", False),
    ("between", ["2026-03-01", "2026-03-05"], True),   # both ends count
    ("between", ["2026-03-10", "2026-03-01"], True),   # ends in either order
    ("between", ["2026-03-06", "2026-03-31"], False),
    ("between", ["2026-03-01", ""], False),            # half-filled range never matches
    ("eq", "March 5", False),
])
def test_date_condition(op, value, hit):
    assert condition_matches({"field": "date", "op": op, "value": value}, TXN) is hit


def test_rows_without_a_date_never_match():
    assert not condition_matches({"field": "date", "op": "lte", "value": "2030-01-01"}, {"amount": -1})


@pytest.mark.parametrize("cond", [
    {"field": "date", "op": "contains", "value": "2026"},
    {"field": "date", "op": "eq", "value": "2026-02-30"},
    {"field": "date", "op": "between", "value": ["2026-03-01"]},
    {"field": "date", "op": "between", "value": "2026-03-01"},
    {"field": "date", "op": "gt", "value": ""},
])
def test_bad_date_conditions_are_refused(cond):
    assert validate_rule({"conditions": [cond], "actions": [{"field": "notes", "value": "x"}]})


def test_good_date_condition_passes():
    cond = {"field": "date", "op": "between", "value": ["2026-03-01", "2026-03-10"]}
    assert validate_rule({"conditions": [cond], "actions": [{"field": "notes", "value": "x"}]}) is None


def _cat(client, name):
    return next(c["id"] for c in client.get("/api/categories").get_json() if c["name"] == name)


def test_trip_rule_tags_only_the_trip_dates(client):
    acct = client.post("/api/accounts", json={"name": "Card", "type": "credit"}).get_json()["id"]
    trip = client.post("/api/tags", json={"name": "Lisbon 2026"}).get_json()["id"]

    def txn(day, payee):
        return client.post("/api/transactions", json={"account_id": acct, "date": day, "amount": -20.0, "payee": payee,
                                                      "category_id": _cat(client, "Restaurants")}).get_json()["id"]

    before, during, after = txn("2026-02-28", "Cafe Example"), txn("2026-03-04", "Cafe Example"), txn("2026-03-11", "Cafe Example")
    rule = {"conditions": [{"field": "date", "op": "between", "value": ["2026-03-01", "2026-03-10"]},
                           {"field": "account", "op": "is", "value": acct}],
            "actions": [{"field": "tag", "value": trip}]}

    preview = client.post("/api/rules/preview", json=rule).get_json()
    assert [x["id"] for x in preview["items"]] == [during]

    assert client.post("/api/rules", json=rule).get_json()["changed"] == 1
    tagged = {x["id"] for x in client.get("/api/transactions", query_string={"tag_id": trip}).get_json()["items"]}
    assert tagged == {during}

    late = txn("2026-03-09", "Taxi Example")  # added later, still inside the dates
    tagged = {x["id"] for x in client.get("/api/transactions", query_string={"tag_id": trip}).get_json()["items"]}
    assert tagged == {during, late} and before not in tagged and after not in tagged

    bad = client.post("/api/rules", json={**rule, "conditions": [{"field": "date", "op": "between", "value": ["2026-03-01", "soon"]}]})
    assert bad.status_code == 400
