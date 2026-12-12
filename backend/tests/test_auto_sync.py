import json
import time
from datetime import datetime, timezone

import pytest

import config
from db import connect
from services import auto_sync, plaid_client


@pytest.fixture()
def conn(client, monkeypatch):
    monkeypatch.setattr(plaid_client, "configured", lambda: True)
    monkeypatch.setattr(auto_sync, "_sleep", lambda s: None)
    c = connect(config.DB_PATH)
    c.execute("INSERT INTO plaid_items (item_id, access_token, institution_name) VALUES ('item-1', 'x', 'Test Bank')")
    c.execute("INSERT INTO settings (key, value) VALUES ('auto_sync_timezone', 'America/Los_Angeles')")
    c.commit()
    yield c
    c.close()


def _fake_bank(monkeypatch, updates):
    """/item/get returns each timestamp in `updates` in turn (the last one repeats); records refresh calls."""
    calls, seen = [], iter(updates)
    last = [None]

    def post(path, body):
        calls.append(path)
        if path == "/item/get":
            last[0] = next(seen, last[0])
            return {"status": {"transactions": {"last_successful_update": last[0]}}}
        return {}
    monkeypatch.setattr(plaid_client, "_post", post)
    monkeypatch.setattr(plaid_client, "sync_item", lambda c, item: {"added": 3, "modified": 0, "removed": 0})
    return calls


def _last(conn, at):
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('auto_sync_last', ?)", (json.dumps({"at": at}),))


def _utc(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


def test_due_after_each_local_slot(conn):
    assert auto_sync.is_due(conn)  # never synced: sync on startup
    _last(conn, "2026-12-02T03:30:00+00:00")  # 7:30 PM Pacific on Dec 1
    assert not auto_sync.is_due(conn, _utc("2026-12-02T14:59:00"))  # 6:59 AM Pacific
    assert auto_sync.is_due(conn, _utc("2026-12-02T15:01:00"))  # 7:01 AM Pacific
    assert auto_sync.is_due(conn, _utc("2026-12-05T18:00:00"))  # opening the app days later catches up


def test_off_switch_and_no_connections(client, conn):
    r = client.put("/api/plaid/auto-sync", json={"enabled": False}).get_json()
    assert r["enabled"] is False and not auto_sync.is_due(conn)
    client.put("/api/plaid/auto-sync", json={"enabled": True})
    conn.execute("DELETE FROM plaid_items")
    assert not auto_sync.is_due(conn)
    assert client.put("/api/plaid/auto-sync", json={"timezone": "Not/AZone"}).status_code == 400


def test_refreshes_then_syncs_once_the_bank_answers(conn, monkeypatch):
    calls = _fake_bank(monkeypatch, ["2026-12-02T03:00:00Z", "2026-12-02T03:00:00Z", "2026-12-02T23:10:00Z"])
    auto_sync.full_sync(conn)
    assert "/transactions/refresh" in calls
    job = auto_sync.job_status()
    assert job["running"] is False and job["added"] == 3
    assert job["steps"] == [{"item": "Test Bank", "state": "done", "detail": "3 new"}]


def test_syncs_plaids_copy_if_the_bank_never_answers(conn, monkeypatch):
    monkeypatch.setattr(auto_sync, "REFRESH_WAIT", 0)
    _fake_bank(monkeypatch, ["2026-12-02T03:00:00Z"])
    auto_sync.full_sync(conn)
    step = auto_sync.job_status()["steps"][0]
    assert step["state"] == "done" and "hasn't answered" in step["detail"]


def test_one_connections_sync_also_asks_the_bank_first(client, conn, monkeypatch):
    conn.execute("INSERT INTO plaid_items (item_id, access_token, institution_name) VALUES ('item-2', 'y', 'Other Bank')")
    conn.commit()
    other = conn.execute("SELECT id FROM plaid_items WHERE item_id='item-2'").fetchone()["id"]
    calls = _fake_bank(monkeypatch, ["2026-12-02T03:00:00Z", "2026-12-02T23:10:00Z"])
    r = client.post("/api/plaid/sync", json={"item_id": other})
    assert r.status_code == 202  # runs in the background like Sync all
    for _ in range(100):
        if not client.get("/api/plaid/sync-status").get_json()["running"]:
            break
        time.sleep(0.02)
    job = client.get("/api/plaid/sync-status").get_json()
    assert "/transactions/refresh" in calls
    assert job["steps"] == [{"item": "Other Bank", "state": "done", "detail": "3 new"}]  # only that connection
    assert client.get("/api/plaid/status").get_json()["auto_sync"]["last"] is None  # "Last sync" is for syncing everything
    assert "refresh" not in client.get("/api/plaid/status").get_json()["auto_sync"]  # no setting to turn it off


def test_sync_errors_are_recorded(client, conn, monkeypatch):
    _fake_bank(monkeypatch, ["2026-12-02T03:00:00Z", "2026-12-02T23:10:00Z"])

    def fail(c, item):
        raise plaid_client.PlaidError("the login details have changed", "ITEM_LOGIN_REQUIRED")
    monkeypatch.setattr(plaid_client, "sync_item", fail)
    auto_sync.tick()
    last = client.get("/api/plaid/status").get_json()["auto_sync"]["last"]
    assert last["automatic"] is True and last["errors"] == ["Test Bank: the login details have changed"]
    assert auto_sync.job_status()["steps"][0]["state"] == "error"
    assert not auto_sync.is_due(conn)


def test_sync_all_runs_in_the_background(client, conn, monkeypatch):
    _fake_bank(monkeypatch, ["2026-12-02T03:00:00Z", "2026-12-02T23:10:00Z"])
    r = client.post("/api/plaid/sync")
    assert r.status_code == 202
    for _ in range(100):
        if not client.get("/api/plaid/sync-status").get_json()["running"]:
            break
        time.sleep(0.02)
    assert client.get("/api/plaid/sync-status").get_json()["added"] == 3


def test_manual_sync_refused_while_one_runs(client, conn):
    auto_sync._lock.acquire()
    try:
        assert client.post("/api/plaid/sync").status_code == 409
    finally:
        auto_sync._lock.release()
