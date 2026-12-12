"""Versioned database migrations, Flyway-style.

Version 1 is database/schema.sql: one file that creates a complete database. Later changes go in
database/migrations/ as V<version>__<description>.sql or .py, starting at V002 (for example
V002__add_budget_notes.sql). Each runs once, in version order, inside a transaction. A .py migration
defines migrate(conn) and must not commit.

SQLite's own `PRAGMA user_version` records the version a database is on, so there is no bookkeeping table.

Before applying anything to a database that already has data, a copy is saved to database/backups/.
"""
import importlib.util
import logging
import os
import re
import sqlite3
from datetime import datetime
from pathlib import Path

import config

BASELINE = 1
NAME = re.compile(r"^V(\d+)__([A-Za-z0-9_]+)\.(sql|py)$")
log = logging.getLogger(__name__)


def migrations_dir():
    return config.ROOT_DIR / "database" / "migrations"


def available(folder=None):
    """[(version, description, path)] sorted by version. Rejects duplicates and bad names."""
    found = {}
    for p in sorted(Path(folder or migrations_dir()).glob("*")):
        if p.name.startswith((".", "_")) or p.suffix not in (".sql", ".py"):
            continue
        m = NAME.match(p.name)
        if not m:
            raise RuntimeError(f"Migration file name not understood: {p.name} (expected V002__description.sql)")
        version = int(m.group(1))
        if version <= BASELINE:
            raise RuntimeError(f"{p.name}: version {BASELINE} is the baseline (schema.sql); start at {BASELINE + 1}")
        if version in found:
            raise RuntimeError(f"Two migrations share version {version}: {found[version][1].name} and {p.name}")
        found[version] = (m.group(2).replace("_", " "), p)
    return [(v, d, p) for v, (d, p) in sorted(found.items())]


def current_version(conn):
    return conn.execute("PRAGMA user_version").fetchone()[0]


def pending(conn, folder=None):
    v = current_version(conn)
    return [m for m in available(folder) if m[0] > v]


def backup(conn, version):
    """Copy the database next to it in backups/, readable by your user only. Returns the path."""
    row = conn.execute("PRAGMA database_list").fetchone()
    db_file = row[2] if row else ""
    if not db_file:  # in-memory database: nothing to back up
        return None
    src = Path(db_file)
    folder = src.parent / "backups"
    folder.mkdir(exist_ok=True)
    os.chmod(folder, 0o700)
    dest = folder / f"{src.stem}-v{version}-{datetime.now():%Y%m%d-%H%M%S}.db"
    out = sqlite3.connect(str(dest))
    try:
        conn.backup(out)
    finally:
        out.close()
    os.chmod(dest, 0o600)
    return dest


def _run_one(conn, version, path):
    if conn.in_transaction:
        conn.commit()
    if path.suffix == ".sql":
        # executescript() commits anything open first, then runs the file as-is, so wrap it ourselves.
        # user_version lives in the database header and rolls back with the transaction.
        try:
            conn.executescript(f"BEGIN;\n{path.read_text()}\n;PRAGMA user_version = {int(version)};\nCOMMIT;")
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        return
    spec = importlib.util.spec_from_file_location(f"migration_v{version}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        conn.execute("BEGIN")
        module.migrate(conn)
        conn.execute(f"PRAGMA user_version = {int(version)}")
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def run(conn, folder=None, fresh=False):
    """Bring the database up to the newest migration. Returns the versions applied.

    fresh=True means the schema was created just now, so there is nothing worth backing up.
    """
    if current_version(conn) == 0:
        conn.execute(f"PRAGMA user_version = {BASELINE}")
        conn.commit()
    todo = pending(conn, folder)
    newest = max([m[0] for m in available(folder)], default=BASELINE)
    if current_version(conn) > newest:
        log.warning("Database is at version %s but this code only knows up to %s; was it opened by a newer version?",
                    current_version(conn), newest)
    if not todo:
        return []
    if not fresh:
        saved = backup(conn, current_version(conn))
        if saved:
            log.info("Backed up the database to %s before migrating", saved)
    applied = []
    for version, description, path in todo:
        log.info("Applying migration %s: %s", version, description)
        try:
            _run_one(conn, version, path)
        except Exception as e:
            raise RuntimeError(f"Migration {path.name} failed and was rolled back: {e}") from e
        applied.append(version)
    return applied
