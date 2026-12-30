"""Tags on transactions: by hand, in bulk, by rules, and the per-tag report. All data is invented."""
import csv
import io



def _cat(client, name):
    return next(c["id"] for c in client.get("/api/categories").get_json() if c["name"] == name)


def _account(client):
    return client.post("/api/accounts", json={"name": "Checking", "type": "checking"}).get_json()["id"]


def _txn(client, acct, day, amount, payee, category=None, **extra):
    body = {"account_id": acct, "date": day, "amount": amount, "payee": payee, **extra}
    if category:
        body["category_id"] = _cat(client, category)
    r = client.post("/api/transactions", json=body)
    assert r.status_code == 201, r.get_json()
    return r.get_json()["id"]


def _tag(client, name, **extra):
    r = client.post("/api/tags", json={"name": name, **extra})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["id"]


def _tags_of(client, tid, **params):
    items = client.get("/api/transactions", query_string={"limit": 2000, **params}).get_json()["items"]
    row = next(x for x in items if x["id"] == tid)
    return sorted(g["name"] for g in row["tags"])


def _ids(client, **params):
    return {x["id"] for x in client.get("/api/transactions", query_string={"limit": 2000, **params}).get_json()["items"]}


def test_new_database_has_tags(client):
    acct = _account(client)
    tid = _txn(client, acct, "2026-03-01", -10.0, "Corner Market", "Groceries")
    assert client.get("/api/transactions").get_json()["items"][0]["tags_locked"] == 0
    assert _tags_of(client, tid) == []


def test_create_rename_recolor_archive_and_reject_duplicates(client):
    trip = _tag(client, "Lisbon 2026")
    assert client.post("/api/tags", json={"name": "  lisbon   2026 "}).status_code == 400  # same name, any case or spacing
    assert client.post("/api/tags", json={"name": ""}).status_code == 400
    assert client.post("/api/tags", json={"name": "Move", "color": "red"}).status_code == 400

    r = client.patch(f"/api/tags/{trip}", json={"name": "Lisbon trip", "color": "#123abc", "archived": True}).get_json()
    assert (r["name"], r["color"], r["archived"]) == ("Lisbon trip", "#123abc", 1)
    _tag(client, "Move")
    assert client.patch(f"/api/tags/{trip}", json={"name": "move"}).status_code == 400
    assert client.patch("/api/tags/9999", json={"name": "x"}).status_code == 404
    names = [t["name"] for t in client.get("/api/tags").get_json()]
    assert names == ["Move", "Lisbon trip"]  # archived tags sort last


def test_tag_by_hand_filter_and_bulk(client):
    acct = _account(client)
    trip, move = _tag(client, "Lisbon 2026"), _tag(client, "Move")
    a = _txn(client, acct, "2026-03-01", -40.0, "Cafe Example", "Restaurants")
    b = _txn(client, acct, "2026-03-02", -120.0, "Example Hotel", "Hotels & Lodging", tag_ids=[trip])
    c = _txn(client, acct, "2026-03-03", -15.0, "Corner Market", "Groceries")

    assert _tags_of(client, b) == ["Lisbon 2026"]
    r = client.patch(f"/api/transactions/{a}", json={"tag_ids": [trip, move, 12345]}).get_json()  # unknown ids are ignored
    assert sorted(g["name"] for g in r["transaction"]["tags"]) == ["Lisbon 2026", "Move"]
    assert r["transaction"]["tags_locked"] == 1
    assert client.patch(f"/api/transactions/{a}", json={"tag_ids": "Move"}).status_code == 400

    assert _ids(client, tag_id=trip) == {a, b}
    assert _ids(client, tag_id="none") == {c}

    client.post("/api/transactions/bulk", json={"ids": [b, c], "add_tag_ids": [move]})
    assert _ids(client, tag_id=move) == {a, b, c}
    client.post("/api/transactions/bulk", json={"ids": [a, b], "remove_tag_ids": [trip]})
    assert _ids(client, tag_id=trip) == set()
    assert _tags_of(client, c) == ["Move"]


def test_rules_add_tags_and_recompute_them(client):
    acct = _account(client)
    trip = _tag(client, "Lisbon 2026")
    hotel = _txn(client, acct, "2026-03-02", -120.0, "Example Hotel Lisboa", "Hotels & Lodging")
    cafe = _txn(client, acct, "2026-03-02", -8.0, "Cafe Lisboa", "Coffee Shops")
    other = _txn(client, acct, "2026-03-02", -9.0, "Corner Market", "Groceries")

    bad = client.post("/api/rules", json={"conditions": [{"field": "payee", "op": "contains", "value": "lisboa"}],
                                          "actions": [{"field": "tag", "value": 999}]})
    assert bad.status_code == 400
    rule = client.post("/api/rules", json={"conditions": [{"field": "payee", "op": "contains", "value": "lisboa"}],
                                           "actions": [{"field": "tag", "value": trip}]}).get_json()
    assert rule["changed"] == 2
    assert _ids(client, tag_id=trip) == {hotel, cafe}

    # A new transaction that matches is tagged as it comes in.
    taxi = _txn(client, acct, "2026-03-03", -20.0, "Taxi Lisboa")
    assert _tags_of(client, taxi) == ["Lisbon 2026"]

    # Tags you set by hand stay put when the rule goes away; rule-made ones go with it.
    client.patch(f"/api/transactions/{cafe}", json={"tag_ids": [trip]})
    client.delete(f"/api/rules/{rule['id']}")
    assert _ids(client, tag_id=trip) == {cafe}
    assert _tags_of(client, other) == []

    # "auto" hands a transaction's tags back to the rules.
    client.patch(f"/api/transactions/{cafe}", json={"tag_ids": "auto"})
    assert _tags_of(client, cafe) == []


def test_deleting_a_tag_cleans_up_rules(client):
    acct = _account(client)
    trip, move = _tag(client, "Lisbon 2026"), _tag(client, "Move")
    only_tag = client.post("/api/rules", json={"conditions": [{"field": "payee", "op": "contains", "value": "lisboa"}],
                                               "actions": [{"field": "tag", "value": trip}]}).get_json()["id"]
    mixed = client.post("/api/rules", json={"conditions": [{"field": "payee", "op": "contains", "value": "movers"}],
                                            "actions": [{"field": "tag", "value": trip}, {"field": "tag", "value": move}]}).get_json()["id"]
    t = _txn(client, acct, "2026-03-02", -120.0, "Example Hotel Lisboa", "Hotels & Lodging")

    r = client.delete(f"/api/tags/{trip}").get_json()
    assert (r["untagged"], r["rules_changed"], r["rules_deleted"]) == (1, 1, 1)
    rules = {x["id"]: x for x in client.get("/api/rules").get_json()}
    assert only_tag not in rules
    assert rules[mixed]["actions"] == [{"field": "tag", "value": move}]
    assert _tags_of(client, t) == []
    assert client.get(f"/api/tags/{trip}/summary").status_code == 404


def test_summary_counts_what_the_tag_cost(client):
    acct = _account(client)
    trip = _tag(client, "Lisbon 2026")
    tagged = dict(tag_ids=[trip])
    _txn(client, acct, "2026-03-02", -300.0, "Example Hotel", "Hotels & Lodging", **tagged)
    _txn(client, acct, "2026-03-03", -50.0, "Cafe Example", "Restaurants", **tagged)
    _txn(client, acct, "2026-03-04", 20.0, "Cafe Example", "Restaurants", **tagged)       # a refund nets out
    _txn(client, acct, "2026-04-01", 100.0, "Friend Example", "Refunds & Reimbursements", **tagged)  # paid back
    _txn(client, acct, "2026-03-05", -500.0, "Card Payment", "Credit Card Payment", **tagged)  # transfers don't count
    excluded = _txn(client, acct, "2026-03-05", -999.0, "Mistake", "Restaurants", **tagged)
    client.patch(f"/api/transactions/{excluded}", json={"excluded": True})
    _txn(client, acct, "2026-03-05", -77.0, "Corner Market", "Groceries")                # not tagged

    # A tagged split purchase counts each part once, even if a part also carries the tag.
    shop = _txn(client, acct, "2026-04-02", -90.0, "Example Market", "Groceries", **tagged)
    client.post(f"/api/transactions/{shop}/split", json={"splits": [
        {"amount": -60.0, "category_id": _cat(client, "Groceries")},
        {"amount": -30.0, "category_id": _cat(client, "Gifts & Donations")}]})
    part = next(s for s in client.get("/api/transactions", query_string={"tag_id": trip}).get_json()["items"]
                if s["amount"] == -30.0)
    client.patch(f"/api/transactions/{part['id']}", json={"tag_ids": [trip]})

    s = client.get(f"/api/tags/{trip}/summary").get_json()
    assert s["spending"] == 300 + 50 - 20 + 90
    assert s["income"] == 100
    assert s["net"] == 100 - 420
    assert (s["first_date"], s["last_date"]) == ("2026-03-02", "2026-04-02")
    cats = {c["name"]: c["amount"] for c in s["by_category"]}
    assert cats == {"Hotels & Lodging": 300, "Restaurants": 30, "Groceries": 60, "Gifts & Donations": 30}
    assert s["by_group"][0] == {"group_name": "Travel", "amount": 300}
    assert s["by_month"] == [{"month": "2026-03", "spending": 330}, {"month": "2026-04", "spending": 90}]
    assert s["top_payees"][0] == {"payee": "Example Hotel", "amount": 300, "count": 1}

    march = client.get(f"/api/tags/{trip}/summary", query_string={"start": "2026-03-01", "end": "2026-03-31"}).get_json()
    assert march["spending"] == 330

    listed = next(t for t in client.get("/api/tags").get_json() if t["id"] == trip)
    assert (listed["spending"], listed["income"]) == (420, 100)


def test_csv_export_lists_tags(client):
    acct = _account(client)
    trip, move = _tag(client, "Lisbon 2026"), _tag(client, "=Move")  # a name that looks like a formula
    _txn(client, acct, "2026-03-02", -120.0, "Example Hotel", "Hotels & Lodging", tag_ids=[trip, move])
    rows = list(csv.DictReader(io.StringIO(client.get("/api/export.csv").get_data(as_text=True))))
    assert rows[0]["tags"] == "'=Move; Lisbon 2026"
