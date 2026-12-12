"""Plaid syncing: twice a day in the background, or when you click Sync all or one connection's Sync.

Every sync first asks each bank for fresh data (/transactions/refresh or
/investments/refresh; free on the Plaid Trial plan, charged per call on paid
plans), waits until Plaid reports the bank answered, then syncs that
connection. Without the refresh, Plaid only hands over the copy it last fetched,
which can be most of a day old. Progress is kept in _job for the UI.

Schedule: 7:00 and 19:00 in your timezone (the evening one lands after market
close, when investment positions update). Starting the backend after a missed
slot syncs within a minute, so opening the app always catches up.

Settings rows: auto_sync ("0" turns the schedule off), auto_sync_timezone (sent
by the browser), auto_sync_last (JSON result of the last full sync, manual or
automatic).
"""
import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import config
from db import connect
from services import plaid_client
from services.plaid_client import PlaidError

SLOT_HOURS = (7, 19)
CHECK_EVERY = 300   # seconds between schedule checks
REFRESH_WAIT = 300  # seconds to wait for banks to answer a refresh
POLL_EVERY = 10     # seconds between "has the bank answered?" checks
log = logging.getLogger(__name__)
_lock = threading.Lock()
_job = {"running": False, "steps": []}
_sleep = time.sleep
_started = False


class SyncBusy(Exception):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _setting(conn, key, default=None):
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def _set(conn, key, value):
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))
    conn.commit()


def _tz(conn):
    try:
        return ZoneInfo(_setting(conn, "auto_sync_timezone") or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return timezone.utc


def _acquire():
    if not _lock.acquire(blocking=False):
        raise SyncBusy("A sync is already running. Try again in a moment.")


# ---------------------------------------------------------------- syncing

def _record_error(conn, item, e):
    conn.execute("UPDATE plaid_items SET last_error=? WHERE id=?", (f"{e.code or ''} {e}".strip(), item["id"]))
    conn.commit()


def refusal(conn, item_id):
    """Why one connection can't sync now (as sync results), or None if it can."""
    item = conn.execute("SELECT * FROM plaid_items WHERE id=?", (item_id,)).fetchone()
    if not item:
        return []
    if plaid_client.needs_reconnect(item):
        return [{"item": item["institution_name"], "error": NEEDS_RECONNECT, "code": "NEEDS_RECONNECT"}]
    return None


def run_sync(conn, item_id, reconnected=False):
    """Sync one connection right away, without a refresh: used just after Reconnect, when Plaid has
    fetched fresh data anyway. reconnected=True clears the old login error first."""
    _acquire()
    try:
        item = conn.execute("SELECT * FROM plaid_items WHERE id=?", (item_id,)).fetchone()
        if not item:
            return []
        if reconnected:
            conn.execute("UPDATE plaid_items SET last_error=NULL WHERE id=?", (item_id,))
            conn.commit()
            item = conn.execute("SELECT * FROM plaid_items WHERE id=?", (item_id,)).fetchone()
        elif plaid_client.needs_reconnect(item):
            return [{"item": item["institution_name"], "error": NEEDS_RECONNECT, "code": "NEEDS_RECONNECT"}]
        try:
            return [{"item": item["institution_name"], **plaid_client.sync_item(conn, item)}]
        except PlaidError as e:
            _record_error(conn, item, e)
            return [{"item": item["institution_name"], "error": str(e), "code": e.code}]
    finally:
        _lock.release()


NEEDS_RECONNECT = "Needs Reconnect before it can sync"


def _product(item):
    return "investments" if item["products"] == "investments" else "transactions"


def _bank_updated_at(item):
    status = plaid_client._post("/item/get", {"access_token": plaid_client.token_of(item)})["status"]
    return (status.get(_product(item)) or {}).get("last_successful_update")


def _full_sync(conn, automatic, item_ids=None):
    """Refresh and sync every connection (or only item_ids), updating _job as it goes. Caller holds _lock."""
    items = {it["id"]: it for it in conn.execute("SELECT * FROM plaid_items ORDER BY id").fetchall()
             if item_ids is None or it["id"] in item_ids}
    steps = {iid: {"item": it["institution_name"], "state": "queued", "detail": ""} for iid, it in items.items()}
    _job.clear()
    _job.update(running=True, automatic=automatic, started_at=_now(), finished_at=None, steps=list(steps.values()))
    results = []

    def sync(iid, note=""):
        item = conn.execute("SELECT * FROM plaid_items WHERE id=?", (iid,)).fetchone()
        steps[iid].update(state="syncing", detail="Saving new data")
        try:
            r = {"item": item["institution_name"], **plaid_client.sync_item(conn, item)}
            steps[iid].update(state="done", detail=note or f"{r.get('added', 0)} new")
        except PlaidError as e:
            _record_error(conn, item, e)
            r = {"item": item["institution_name"], "error": str(e), "code": e.code}
            steps[iid].update(state="error", detail=str(e))
        results.append(r)

    for iid, item in items.items():
        if plaid_client.needs_reconnect(item):  # skip it: refreshing or syncing would only fail again
            steps[iid].update(state="skipped", detail=NEEDS_RECONNECT)
            results.append({"item": item["institution_name"], "error": NEEDS_RECONNECT, "code": "NEEDS_RECONNECT"})

    try:
        waiting = {}
        for iid, item in items.items():
            if steps[iid]["state"] == "skipped":
                continue
            try:
                before = _bank_updated_at(item)
                plaid_client._post(f"/{_product(item)}/refresh", {"access_token": plaid_client.token_of(item)})
                waiting[iid] = before
                steps[iid].update(state="refreshing", detail="Asking the bank for new data")
            except PlaidError as e:
                sync(iid, f"Couldn't ask the bank for new data ({e}); saved Plaid's latest copy")
        deadline = time.monotonic() + REFRESH_WAIT
        while waiting and time.monotonic() < deadline:
            _sleep(POLL_EVERY)
            for iid, before in list(waiting.items()):
                try:
                    after = _bank_updated_at(items[iid])
                except PlaidError:
                    continue
                if after and after != before:
                    del waiting[iid]
                    sync(iid)
        for iid in waiting:
            sync(iid, "The bank hasn't answered yet; saved Plaid's latest copy")
        for iid in items:
            if steps[iid]["state"] == "queued":
                sync(iid)
    finally:
        added = sum(r.get("added", 0) for r in results)
        # Logins waiting on Reconnect show that on their own row, so they aren't sync errors.
        errors = [f"{r['item']}: {r['error']}" for r in results if "error" in r and r.get("code") != "NEEDS_RECONNECT"]
        _job.update(running=False, finished_at=_now(), added=added, errors=errors)
        if item_ids is None:  # "Last sync" describes syncing everything, not one connection
            _set(conn, "auto_sync_last", json.dumps({
                "at": _now(), "automatic": automatic, "added": added, "errors": errors}))
    return results


def full_sync(conn, automatic=False):
    """Run a full sync in this thread. Raises SyncBusy if one is already running."""
    _acquire()
    try:
        return _full_sync(conn, automatic)
    finally:
        _lock.release()


def start_full_sync(item_ids=None):
    """Start a refresh-then-sync in the background: every connection (Sync all) or only item_ids
    (one connection's Sync). Raises SyncBusy."""
    _acquire()
    _job.update(running=True, steps=[], started_at=_now(), finished_at=None, automatic=False)

    def work():
        conn = connect(config.DB_PATH)
        try:
            _full_sync(conn, automatic=False, item_ids=item_ids)
        except Exception:
            log.exception("Sync failed")
            _job.update(running=False, finished_at=_now())
        finally:
            conn.close()
            _lock.release()

    threading.Thread(target=work, name="plaid-sync", daemon=True).start()


def job_status():
    return {**_job, "steps": [dict(s) for s in _job.get("steps", [])]}


# ---------------------------------------------------------------- schedule

def _last_slot(now):
    """The most recent scheduled time at or before now (now is timezone-aware)."""
    slots = [now.replace(hour=h, minute=0, second=0, microsecond=0) - timedelta(days=d)
             for d in (0, 1) for h in SLOT_HOURS]
    return max(s for s in slots if s <= now)


def _next_slot(now):
    slots = [now.replace(hour=h, minute=0, second=0, microsecond=0) + timedelta(days=d)
             for d in (0, 1) for h in SLOT_HOURS]
    return min(s for s in slots if s > now)


def status(conn):
    last = json.loads(_setting(conn, "auto_sync_last") or "null")
    return {
        "enabled": _setting(conn, "auto_sync", "1") == "1",
        "timezone": _setting(conn, "auto_sync_timezone"),
        "last": last,
        "next_at": _next_slot(datetime.now(_tz(conn))).astimezone(timezone.utc).isoformat(timespec="seconds"),
    }


def is_due(conn, now_utc=None):
    if _setting(conn, "auto_sync", "1") != "1" or not plaid_client.configured():
        return False
    if not conn.execute("SELECT 1 FROM plaid_items LIMIT 1").fetchone():
        return False
    now = (now_utc or datetime.now(timezone.utc)).astimezone(_tz(conn))
    last = json.loads(_setting(conn, "auto_sync_last") or "null")
    return last is None or datetime.fromisoformat(last["at"]) < _last_slot(now)


def tick():
    conn = connect(config.DB_PATH)
    try:
        if is_due(conn):
            log.info("Automatic sync: %s", full_sync(conn, automatic=True))
    except SyncBusy:
        pass  # a manual sync is running; it counts as this slot's sync
    except Exception:
        log.exception("Automatic sync failed")
    finally:
        conn.close()


def _loop():
    threading.Event().wait(20)  # let the server finish starting
    while True:
        tick()
        threading.Event().wait(CHECK_EVERY)


def start():
    """Start the scheduler thread once per process. FINANCE_AUTO_SYNC=0 disables it (tests do)."""
    global _started
    if _started or os.environ.get("FINANCE_AUTO_SYNC", "1") == "0":
        return
    # Flask's debug reloader runs the app twice; only the child serves requests.
    if os.environ.get("FLASK_DEBUG") == "1" and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        return
    _started = True
    threading.Thread(target=_loop, name="plaid-auto-sync", daemon=True).start()
