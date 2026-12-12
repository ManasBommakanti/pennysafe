import io
import json

import config
from db import connect
from services import plaid_client
from tests.test_core import CHASE_CARD
from tests.test_investments import ACTIVITY, POSITIONS_NEW


def _upload(client, path, name, data, **form):
    form = {k: json.dumps(v) if isinstance(v, dict) else str(v) for k, v in form.items()}
    return client.post(path, data={"file": (io.BytesIO(data), name), **form}, content_type="multipart/form-data")


def _fake_plaid(monkeypatch, responses):
    monkeypatch.setattr(plaid_client, "_post", lambda path, body: responses[path])


def _item(conn, products):
    conn.execute("INSERT INTO plaid_items (item_id, access_token, institution_name, products) VALUES ('item-1', 'x', 'Test Bank', ?)",
                 (products,))
    return dict(conn.execute("SELECT * FROM plaid_items WHERE item_id='item-1'").fetchone())


def test_plaid_links_imported_card_without_duplicating(client, monkeypatch):
    acct_id = _upload(client, "/api/import/commit", "Chase1234_Activity.CSV", CHASE_CARD,
                      new_account={"name": "Travel Card", "type": "credit", "mask": "1234"}).get_json()["account_id"]
    _fake_plaid(monkeypatch, {
        "/accounts/get": {"accounts": [{"account_id": "plaid-card", "type": "credit", "subtype": "credit card",
                                        "mask": "1234", "name": "Card", "balances": {"current": 30.0}}]},
        "/transactions/sync": {"has_more": False, "next_cursor": "c1", "added": [
            # Same purchases the CSV had, a day off and described differently, plus one new one.
            {"transaction_id": "t1", "account_id": "plaid-card", "date": "2025-11-04", "amount": 5.75, "name": "Starbucks"},
            {"transaction_id": "t2", "account_id": "plaid-card", "date": "2025-11-04", "amount": 5.75, "name": "Starbucks"},
            {"transaction_id": "t3", "account_id": "plaid-card", "date": "2025-11-10", "amount": 12.00, "name": "Bookstore"},
        ]},
    })
    conn = connect(config.DB_PATH)
    plaid_client.sync_transactions(conn, _item(conn, "transactions"))

    accounts = conn.execute("SELECT id, source, plaid_account_id FROM accounts").fetchall()
    assert [(a["id"], a["source"], a["plaid_account_id"]) for a in accounts] == [(acct_id, "plaid", "plaid-card")]
    assert conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 5  # 4 from the file + the bookstore


def test_plaid_links_imported_brokerage_without_duplicating_activity(client, monkeypatch):
    _upload(client, "/api/import/commit", "Portfolio_Positions_Nov-28-2026.csv", POSITIONS_NEW,
            account_map={"87654": {"new": {"name": "Work 401(k)", "subtype": "401k"}}})
    ids = {a["key"]: a["matched_account_id"]
           for a in _upload(client, "/api/import/preview", "p.csv", POSITIONS_NEW).get_json()["accounts"]}
    _upload(client, "/api/import/commit", "Accounts_History.csv", ACTIVITY,
            account_map={k: {"account_id": v} for k, v in ids.items()})

    vti = {"security_id": "s-vti", "ticker_symbol": "VTI", "name": "Vanguard Total Stock Market ETF", "type": "etf"}
    _fake_plaid(monkeypatch, {
        "/accounts/get": {"accounts": [{"account_id": "plaid-brk", "type": "investment", "subtype": "brokerage",
                                        "mask": "5678", "name": "Individual", "balances": {"current": 4000.0}}]},
        "/investments/holdings/get": {"securities": [vti], "accounts": [], "holdings": []},
        "/investments/transactions/get": {"securities": [vti], "total_investment_transactions": 2, "investment_transactions": [
            {"investment_transaction_id": "i1", "account_id": "plaid-brk", "security_id": "s-vti", "date": "2026-11-18",
             "type": "buy", "subtype": "buy", "quantity": 1, "price": 300, "amount": 300.0, "name": "BUY VTI"},
            {"investment_transaction_id": "i2", "account_id": "plaid-brk", "security_id": "s-vti", "date": "2026-11-25",
             "type": "buy", "subtype": "buy", "quantity": 2, "price": 301, "amount": 602.0, "name": "BUY VTI"},
        ]},
    })
    conn = connect(config.DB_PATH)
    plaid_client.sync_investments(conn, _item(conn, "investments"))

    brokerage = ids["Z12345678"]
    assert conn.execute("SELECT plaid_account_id FROM accounts WHERE id=?", (brokerage,)).fetchone()[0] == "plaid-brk"
    assert conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 3
    rows = conn.execute("SELECT source FROM investment_transactions WHERE account_id=? AND amount < -299",
                        (brokerage,)).fetchall()
    assert sorted(r["source"] for r in rows) == ["csv", "plaid"]  # the file's VTI buy once, plus the new one


def test_plaid_balance_without_positions_keeps_imported_holdings(client, monkeypatch):
    _upload(client, "/api/import/commit", "Portfolio_Positions_Nov-28-2026.csv", POSITIONS_NEW,
            account_map={"87654": {"new": {"name": "Work 401(k)", "subtype": "401k"}}})
    _fake_plaid(monkeypatch, {
        "/accounts/get": {"accounts": [{"account_id": "plaid-brk", "type": "investment", "subtype": "brokerage",
                                        "mask": "5678", "name": "Individual", "balances": {"current": 4100.0}}]},
        "/investments/holdings/get": {"securities": [], "holdings": [], "accounts": [
            {"account_id": "plaid-brk", "balances": {"current": 4100.0}}]},
        "/investments/transactions/get": {"securities": [], "total_investment_transactions": 0, "investment_transactions": []},
    })
    conn = connect(config.DB_PATH)
    plaid_client.sync_investments(conn, _item(conn, "investments"))

    brokerage = conn.execute("SELECT id FROM accounts WHERE plaid_account_id='plaid-brk'").fetchone()[0]
    assert conn.execute("SELECT COUNT(*) FROM holdings WHERE account_id=?", (brokerage,)).fetchone()[0] == 2
    snaps = conn.execute("SELECT date, balance FROM balance_snapshots WHERE account_id=? ORDER BY date", (brokerage,)).fetchall()
    assert [tuple(s) for s in snaps][0] == ("2026-11-28", 4000.0) and snaps[-1]["balance"] == 4100.0


def test_401k_realized_gain_loss_is_not_a_contribution(client, monkeypatch):
    fund = {"security_id": "s-fund", "ticker_symbol": None, "name": "Target Date 2070 Fund", "type": "mutual fund"}
    _fake_plaid(monkeypatch, {
        "/accounts/get": {"accounts": [{"account_id": "plaid-401k", "type": "investment", "subtype": "401k",
                                        "mask": "4321", "name": "401(k)", "balances": {"current": 1000.0}}]},
        "/investments/holdings/get": {"securities": [], "holdings": [], "accounts": []},
        "/investments/transactions/get": {"securities": [fund], "total_investment_transactions": 2, "investment_transactions": [
            {"investment_transaction_id": "g1", "account_id": "plaid-401k", "security_id": "s-fund", "date": "2026-11-23",
             "type": "cash", "subtype": "deposit", "amount": -12.34, "name": "TARGET DATE 2070 - realizedGainLoss"},
            {"investment_transaction_id": "c1", "account_id": "plaid-401k", "security_id": None, "date": "2026-11-23",
             "type": "cash", "subtype": "contribution", "amount": -200.0, "name": "CONTRIBUTION"},
        ]},
    })
    conn = connect(config.DB_PATH)
    plaid_client.sync_investments(conn, _item(conn, "investments"))
    types = dict(conn.execute("SELECT external_id, type FROM investment_transactions").fetchall())
    assert types == {"g1": "other", "c1": "contribution"}


def test_responses_leave_out_plaid_ids(client, monkeypatch):
    _fake_plaid(monkeypatch, {
        "/accounts/get": {"accounts": [{"account_id": "plaid-card", "type": "credit", "subtype": "credit card",
                                        "mask": "1234", "name": "Card", "balances": {"current": 30.0}}]},
        "/transactions/sync": {"has_more": False, "next_cursor": "c1", "added": [
            {"transaction_id": "t1", "account_id": "plaid-card", "date": "2025-11-04", "amount": 5.75, "name": "Coffee"}]},
    })
    conn = connect(config.DB_PATH)
    plaid_client.sync_transactions(conn, _item(conn, "transactions"))

    accounts = client.get("/api/accounts").get_json()
    txns = client.get("/api/transactions").get_json()["items"]
    items = client.get("/api/plaid/status").get_json()["items"]
    edited = client.patch(f"/api/transactions/{txns[0]['id']}", json={"notes": "x"}).get_json()["transaction"]
    networth = client.get("/api/networth").get_json()["accounts"]
    for row in [*accounts, *txns, *items, edited, *networth]:
        assert not set(row) & {"plaid_item_id", "plaid_account_id", "item_id", "external_id", "import_hash", "access_token"}, row
    assert accounts[0]["source"] == "plaid" and items[0]["id"]  # what the UI does use is still there


def _inv_calls(monkeypatch, txn_response):
    """Fake Plaid for an investments sync; returns the bodies sent to /investments/transactions/get."""
    calls = []

    def post(path, body):
        if path == "/investments/transactions/get":
            calls.append(body)
            if isinstance(txn_response, Exception):
                raise txn_response
            return txn_response
        return {"/accounts/get": {"accounts": []}, "/investments/holdings/get": {"securities": [], "accounts": [], "holdings": []}}[path]
    monkeypatch.setattr(plaid_client, "_post", post)
    return calls


def test_investments_keep_asking_for_full_history_after_link(client, monkeypatch):
    empty = {"securities": [], "total_investment_transactions": 0, "investment_transactions": []}
    calls = _inv_calls(monkeypatch, empty)
    conn = connect(config.DB_PATH)
    item = _item(conn, "investments")
    conn.execute("UPDATE plaid_items SET created_at='2026-12-02 10:00:00', inv_synced_through='2026-12-04' WHERE id=?", (item["id"],))
    plaid_client.sync_investments(conn, dict(conn.execute("SELECT * FROM plaid_items WHERE id=?", (item["id"],)).fetchone()))
    assert calls[-1]["start_date"] == "2024-12-02"  # still within a week of linking: full window

    conn.execute("UPDATE plaid_items SET inv_synced_through='2026-12-09' WHERE id=?", (item["id"],))
    plaid_client.sync_investments(conn, dict(conn.execute("SELECT * FROM plaid_items WHERE id=?", (item["id"],)).fetchone()))
    assert calls[-1]["start_date"] == "2026-11-29"  # history has settled: incremental


def test_investments_product_not_ready_is_not_an_error(client, monkeypatch):
    _inv_calls(monkeypatch, plaid_client.PlaidError("not ready", "PRODUCT_NOT_READY"))
    conn = connect(config.DB_PATH)
    item = _item(conn, "investments")
    result = plaid_client.sync_investments(conn, item)
    assert result["history_pending"] is True
    row = conn.execute("SELECT inv_synced_through, last_error, last_synced_at FROM plaid_items WHERE id=?", (item["id"],)).fetchone()
    assert row["inv_synced_through"] is None and row["last_error"] is None and row["last_synced_at"]


def test_connection_needing_reconnect_is_left_alone_until_reconnected(client, monkeypatch):
    from services import auto_sync
    calls = []

    def post(path, body):
        calls.append(path)
        return {"/accounts/get": {"accounts": []}, "/transactions/sync": {"added": [], "modified": [], "removed": [],
                                                                         "next_cursor": "c1", "has_more": False}}[path]
    monkeypatch.setattr(plaid_client, "_post", post)
    conn = connect(config.DB_PATH)
    item = _item(conn, "transactions")
    conn.execute("UPDATE plaid_items SET last_error='ITEM_LOGIN_REQUIRED the login details have changed' WHERE id=?", (item["id"],))
    conn.commit()
    assert client.get("/api/plaid/status").get_json()["items"][0]["needs_reconnect"] is True

    # Sync all: no refresh and no sync for it, just a note.
    results = auto_sync.full_sync(conn)
    assert calls == [] and results[0]["code"] == "NEEDS_RECONNECT"
    assert auto_sync.job_status()["steps"][0]["state"] == "skipped"

    # The per-connection button: same.
    r = client.post("/api/plaid/sync", json={"item_id": item["id"]}).get_json()["results"][0]
    assert calls == [] and r["code"] == "NEEDS_RECONNECT"

    # After Reconnect: the error is cleared and it syncs.
    r = client.post("/api/plaid/sync", json={"item_id": item["id"], "reconnected": True}).get_json()["results"][0]
    assert "error" not in r and "/transactions/sync" in calls
    assert client.get("/api/plaid/status").get_json()["items"][0]["needs_reconnect"] is False


def test_other_errors_still_sync():
    assert not plaid_client.needs_reconnect({"last_error": "INSTITUTION_DOWN the bank is down"})
    assert not plaid_client.needs_reconnect({"last_error": None})
