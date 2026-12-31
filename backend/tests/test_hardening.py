"""Regression tests for the security review findings."""
import time

from services.importers import parse_file
from services.normalize import _orig_co_name, _peer_payment, clean_payee
from services.rules import rule_matches, validate_rule


def _account(client):
    return client.post("/api/accounts", json={"name": "Checking", "type": "checking"}).get_json()["id"]


def test_dates_are_validated_and_exported_safely(client):
    aid = _account(client)
    bad = client.post("/api/transactions", json={"account_id": aid, "amount": -5, "date": '=HYPERLINK("http://x")', "payee": "x"})
    assert bad.status_code == 400
    ok = client.post("/api/transactions", json={"account_id": aid, "amount": -5, "date": "2026-11-30", "payee": "Coffee"}).get_json()
    assert client.patch(f"/api/transactions/{ok['id']}", json={"date": "=1+1"}).status_code == 400
    assert client.patch(f"/api/transactions/{ok['id']}", json={"date": "2026-11-29"}).status_code == 200
    assert "=1+1" not in client.get("/api/export.csv").get_data(as_text=True)


def test_cors_only_allows_the_frontend(client):
    r = client.get("/api/health", headers={"Origin": "http://localhost:3000"})
    assert "Access-Control-Allow-Origin" not in r.headers
    r = client.get("/api/health", headers={"Origin": "http://127.0.0.1:5173"})
    assert r.headers.get("Access-Control-Allow-Origin") == "http://127.0.0.1:5173"


def test_backend_host_refused_outside_docker(client):
    assert client.get("/api/health", headers={"Host": "backend:5055"}).status_code == 403
    assert client.get("/api/health", headers={"Host": "localhost:5055"}).status_code == 200


def test_other_computers_are_refused_even_with_a_faked_host(client):
    """Someone on your network can send "Host: localhost", so the connection's own address is checked too."""
    lan = {"REMOTE_ADDR": "192.168.1.50"}
    assert client.get("/api/transactions", headers={"Host": "localhost:5055"}, environ_base=lan).status_code == 403
    assert client.get("/api/health", environ_base={"REMOTE_ADDR": "::1"}).status_code == 200
    assert client.get("/api/health").status_code == 200  # the test client connects from 127.0.0.1


def test_runaway_rule_pattern_does_not_hang():
    rule = {"conditions": [{"field": "imported_payee", "op": "matches", "value": "(a+)+$"}],
            "actions": [{"field": "payee", "value": "x"}]}
    start = time.monotonic()
    assert rule_matches(rule, {"imported_payee": "a" * 40 + "!", "amount": -1}) is False
    assert time.monotonic() - start < 1
    assert "at most" in validate_rule({**rule, "conditions": [{**rule["conditions"][0], "value": "a" * 2001}]})


def test_ofx_balance_search_stays_fast_on_huge_files():
    blocks = "<LEDGERBAL><BALAMT>1.00\n" * 200_000  # no <DTASOF> anywhere
    data = f"OFXHEADER:100\n<OFX><BANKTRANLIST></BANKTRANLIST>{blocks}</OFX>".encode()
    start = time.monotonic()
    parse_file("big.ofx", data)
    assert time.monotonic() - start < 3


def test_payee_cleanup_stays_fast_on_crafted_descriptions():
    crafted = ["ORIG CO NAME:A" * 20_000, "ZELLE TO A 9" + "0" * 200_000 + "!", "ZELLE TO " + "A " * 100_000 + "!", "A-" * 100_000]
    start = time.monotonic()
    for text in crafted:
        clean_payee(text)
        # The two helpers must be fast by themselves, not only because clean_payee caps the length.
        _orig_co_name(text)
        _peer_payment(text)
    assert time.monotonic() - start < 2


def test_payee_cleanup_reads_transfers_and_people():
    assert clean_payee("ORIG CO NAME:EXAMPLE PAYROLL ORIG ID:123 DESC DATE:0101") == "Example Payroll"
    assert clean_payee("ORIG CO NAME:EXAMPLE PAYROLL   CO ENTRY DESCR:PAY") == "Example Payroll"
    assert clean_payee("Zelle payment to Jane Doe JPM99abc123") == "Zelle to Jane Doe"
    assert clean_payee("ZELLE FROM MARY-ANN O'NEIL") == clean_payee("ZELLE PAYMENT FROM MARY-ANN O'NEIL 12345678")
    assert clean_payee("VENMO TO J. DOE") == "Venmo to J. Doe"


def test_bad_numbers_are_a_400(client):
    for q in ("limit=abc", "offset=x", "account_id=one", "min=lots", "start=13/45/2026"):
        path = "/api/summary?" + q if q.startswith("start") else "/api/transactions?" + q
        assert client.get(path).status_code == 400, q


def test_plaid_outages_are_plain_errors(monkeypatch):
    import pytest
    import requests

    import config
    from services import plaid_client
    monkeypatch.setattr(config, "PLAID_CLIENT_ID", "id")
    monkeypatch.setattr(config, "PLAID_SECRET", "secret")

    def offline(*a, **k):
        raise requests.ConnectionError("no route")
    monkeypatch.setattr(plaid_client.requests, "post", offline)
    with pytest.raises(plaid_client.PlaidError) as e:
        plaid_client._post("/item/get", {})
    assert e.value.code == "NETWORK_ERROR" and "secret" not in str(e.value)

    class Html:
        status_code = 502
        def json(self):
            raise ValueError("not json")
    monkeypatch.setattr(plaid_client.requests, "post", lambda *a, **k: Html())
    with pytest.raises(plaid_client.PlaidError) as e:
        plaid_client._post("/item/get", {})
    assert e.value.code == "BAD_RESPONSE" and "502" in str(e.value)


def test_ignoring_a_recurring_bill_needs_a_payee(client):
    assert client.post("/api/recurring/ignore", json={}).status_code == 400
    assert client.post("/api/recurring/ignore", json={"payee": "Example Gym"}).get_json() == {"ignored": ["Example Gym"]}
