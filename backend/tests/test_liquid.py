"""Liquid net worth: everyday and taxable accounts, minus card balances. Invented balances."""


def _make(client, name, typ, balance, subtype=None):
    body = {"name": name, "type": typ, "balance": balance}
    if subtype:
        body["subtype"] = subtype
    r = client.post("/api/accounts", json=body)
    assert r.status_code == 201
    return r.get_json()["id"]


def test_defaults_exclude_retirement_hsa_and_cds(client):
    _make(client, "Checking", "checking", 2_000)
    _make(client, "Savings", "savings", 10_000)
    _make(client, "Card", "credit", 500)                     # owed
    _make(client, "Brokerage", "investment", 5_000, "brokerage")
    _make(client, "Roth", "investment", 8_000, "roth_ira")
    _make(client, "Work 401k", "investment", 20_000, "401k")
    _make(client, "HSA", "investment", 1_000, "hsa")
    _make(client, "CD", "cd", 3_000)

    nw = client.get("/api/networth").get_json()
    assert nw["net"] == 2_000 + 10_000 - 500 + 5_000 + 8_000 + 20_000 + 1_000 + 3_000
    assert nw["liquid"]["net"] == 2_000 + 10_000 - 500 + 5_000
    assert nw["liquid"]["liabilities"] == 500
    assert nw["liquid"]["excluded"] == 8_000 + 20_000 + 1_000 + 3_000
    assert nw["history"][-1]["liquid"] == nw["liquid"]["net"]
    by_name = {a["name"]: a for a in client.get("/api/accounts").get_json()}
    assert by_name["Roth"]["in_liquid"] is False and by_name["Roth"]["liquid"] is None
    assert by_name["Brokerage"]["in_liquid"] is True


def test_checkbox_overrides_and_resets(client):
    cd = _make(client, "CD", "cd", 3_000)
    chk = _make(client, "Checking", "checking", 1_000)

    r = client.patch(f"/api/accounts/{cd}", json={"liquid": True}).get_json()
    assert r["in_liquid"] is True and r["liquid"] == 1 and r["liquid_default"] is False
    client.patch(f"/api/accounts/{chk}", json={"liquid": False})
    assert client.get("/api/networth").get_json()["liquid"]["net"] == 3_000

    r = client.patch(f"/api/accounts/{cd}", json={"liquid": None}).get_json()   # back to automatic
    assert r["in_liquid"] is False and r["liquid"] is None
    assert client.get("/api/networth").get_json()["liquid"]["net"] == 0


def test_bad_liquid_value_and_missing_account(client):
    a = _make(client, "Checking", "checking", 1)
    assert client.patch(f"/api/accounts/{a}", json={"liquid": "yes"}).status_code == 400
    assert client.patch("/api/accounts/9999", json={"name": "x"}).status_code == 404
