"""Retirement page data. Invented accounts and amounts."""


def _accounts(client):
    def add(name, typ, balance, subtype=None):
        body = {"name": name, "type": typ, "balance": balance, **({"subtype": subtype} if subtype else {})}
        return client.post("/api/accounts", json=body).get_json()["id"]
    return {
        "roth": add("Test Roth IRA", "investment", 20000.0, "roth_ira"),
        "k401": add("Test 401(k)", "investment", 50000.0, "401k"),
        "hsa": add("Test HSA", "investment", 5000.0, "hsa"),
        "brokerage": add("Test Brokerage", "investment", 15000.0, "brokerage"),
        "savings": add("Test Savings", "savings", 8000.0),
        "card": add("Test Card", "credit", -300.0),
    }


def test_investments_are_counted_by_default_and_cash_can_be_added(client):
    ids = _accounts(client)
    r = client.get("/api/retirement").get_json()
    by = {a["id"]: a for a in r["accounts"]}
    assert ids["card"] not in by  # debts aren't savings
    assert {k for k, i in ids.items() if i in by and by[i]["included"]} == {"roth", "k401", "hsa", "brokerage"}
    assert r["total"] == 90000.0 and r["by_tax"] == {"roth": 20000.0, "pretax": 50000.0, "hsa": 5000.0, "taxable": 15000.0}
    assert by[ids["savings"]]["tax"] == "taxable"
    assert {k: by[ids[k]]["access"] for k in ("roth", "k401", "hsa", "brokerage", "savings")} == \
        {"roth": "ira", "k401": "401k", "hsa": "hsa", "brokerage": "any", "savings": "any"}
    assert r["history"] and r["history"][-1]["total"] == 90000.0
    # Saving is assumed to split like the balances until you say otherwise: 75k of 90k is in retirement accounts.
    assert r["defaults"]["locked_share"] == 0.83 and r["defaults"]["rule_of_55"] is False

    # Add the savings, drop the HSA; then reset the HSA back to its default.
    assert client.put("/api/retirement/plan", json={"include": {str(ids["savings"]): True, str(ids["hsa"]): False}}).status_code == 200
    r = client.get("/api/retirement").get_json()
    assert r["total"] == 93000.0 and r["by_tax"]["taxable"] == 23000.0 and r["by_tax"]["hsa"] == 0.0
    client.put("/api/retirement/plan", json={"include": {str(ids["hsa"]): None}})
    assert client.get("/api/retirement").get_json()["total"] == 98000.0


def test_plan_inputs_are_saved_validated_and_reset(client):
    _accounts(client)
    d = client.get("/api/retirement").get_json()["defaults"]
    assert d["retire_age"] == 65 and d["birth_year"] is None and d["withdrawal_rate"] == 0.04
    assert d["return_rate"] == 0.07 and d["ss_age"] == 67 and d["pension"] == 0

    assert client.put("/api/retirement/plan", json={"birth_year": 1995, "retire_age": 60, "return_rate": 0.06, "fees": 0.002,
                                                    "rule_of_55": True, "locked_share": 0.5}).status_code == 200
    plan = client.get("/api/retirement").get_json()["plan"]
    assert plan["birth_year"] == 1995 and plan["retire_age"] == 60 and plan["return_rate"] == 0.06 and plan["fees"] == 0.002
    assert plan["rule_of_55"] is True and plan["locked_share"] == 0.5

    for bad in ({"retire_age": 200}, {"mystery": 1}, {"birth_year": "1990"}, {"ss_age": 61}, {"ss_age": 71},
                {"include": {"abc": True}}, {"tax_rate": True}, {"plan_to_age": 95}, {"return_post": 0.05}, {"fees": 0.05},
                {"rule_of_55": 1}, {"locked_share": 1.5}):
        resp = client.put("/api/retirement/plan", json=bad)
        assert resp.status_code == 400, bad
    client.put("/api/retirement/plan", json={"return_rate": None})  # back to the default
    assert "return_rate" not in client.get("/api/retirement").get_json()["plan"]

    client.delete("/api/retirement/plan")
    assert client.get("/api/retirement").get_json()["plan"] == {"include": {}}


def test_a_plan_saved_by_the_old_calculator_still_loads(client):
    import json

    from db import get_db
    old = {"include": {"7": True}, "birth_year": 1990, "return_pre": 0.065, "plan_to_age": 95, "return_post": 0.05,
           "contribution_growth": 0.02, "ss_age": 75, "spending": 40000}
    with client.application.app_context():
        conn = get_db()
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('retirement_plan', ?)", (json.dumps(old),))
        conn.commit()
    plan = client.get("/api/retirement").get_json()["plan"]
    # The old return carries over; inputs the calculator no longer uses, or that are now out of range, are dropped.
    assert plan == {"include": {"7": True}, "birth_year": 1990, "return_rate": 0.065, "spending": 40000}
    assert client.put("/api/retirement/plan", json={"retire_age": 60}).status_code == 200


def test_contributions_feed_the_default(client):
    ids = _accounts(client)
    client.put("/api/investments/contributions", json={"account_id": ids["k401"], "amount": 12000})
    r = client.get("/api/retirement").get_json()
    k = next(a for a in r["accounts"] if a["id"] == ids["k401"])
    assert k["contributions_ytd"] == 12000 and k["limit_kind"] == "401k"
    assert r["contributions_ytd"] == 12000 and r["defaults"]["contribution"] >= 12000
