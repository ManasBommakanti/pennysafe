import os
import sqlite3

import pytest

import security


def test_rejects_non_local_host(client):
    assert client.get("/api/health", headers={"Host": "evil.example:5055"}).status_code == 403
    assert client.get("/api/health", headers={"Host": "localhost:5173"}).status_code == 200
    assert client.get("/api/health", headers={"Host": "backend:5055"}).status_code == 403  # allowed only in Docker


def test_writes_need_the_app_header(client):
    body = {"name": "Card", "type": "credit"}
    no_header = client.post("/api/accounts", json=body, environ_overrides={"HTTP_X_REQUESTED_WITH": ""})
    assert no_header.status_code == 403
    assert client.post("/api/accounts", json=body).status_code in (200, 201)


def test_tokens_are_encrypted_at_rest(client, tmp_path):
    db = sqlite3.connect(os.environ["FINANCE_DB"])
    db.execute("INSERT INTO plaid_items (item_id, access_token, institution_name) VALUES ('item-1', 'access-sandbox-fake-123', 'Test Bank')")
    db.commit()
    db.row_factory = sqlite3.Row
    security.encrypt_existing_tokens(db)
    stored = db.execute("SELECT access_token FROM plaid_items").fetchone()[0]
    assert stored.startswith(security.PREFIX) and "fake-123" not in stored
    assert security.decrypt_token(stored) == "access-sandbox-fake-123"
    assert oct((tmp_path / "token.key").stat().st_mode & 0o777) == "0o600"
    (tmp_path / "token.key").unlink()  # a lost key gives a clear error, not garbage
    with pytest.raises(security.TokenKeyError):
        security.decrypt_token(stored)


def test_export_neutralizes_formulas(client):
    acct = client.post("/api/accounts", json={"name": "Card", "type": "credit"}).get_json()["id"]
    client.post("/api/transactions", json={"account_id": acct, "date": "2026-03-01", "amount": -5, "payee": "=HYPERLINK(\"x\")"})
    csv_text = client.get("/api/export.csv").get_data(as_text=True)
    assert "'=HYPERLINK" in csv_text
