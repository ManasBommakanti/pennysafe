import json
import sqlite3

from flask import g

import config
import migrations
from services.defaults import BUILTIN_RULES, BUILTIN_RULES_VERSION, CATEGORIES

# Stable chart color per expense group (validated categorical palette, fixed order).
GROUP_COLORS = {
    "Housing": "#2a78d6",
    "Food & Dining": "#eb6834",
    "Transportation": "#1baf7a",
    "Shopping": "#eda100",
    "Lifestyle": "#e87ba4",
    "Travel": "#008300",
    "Health": "#6250d6",
    "Bills & Fees": "#e34948",
    "Other": "#898781",
    "Income": "#008300",
    "Transfers": "#898781",
}


# Plaid identifiers and import bookkeeping: needed by the backend, never by the UI.
PRIVATE_FIELDS = ("plaid_item_id", "plaid_account_id", "item_id", "external_id", "import_hash")


def public(row):
    """A database row as a dict, without fields the frontend has no use for."""
    return {k: v for k, v in dict(row).items() if k not in PRIVATE_FIELDS}


def connect(path=None):
    conn = sqlite3.connect(str(path or config.DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA secure_delete = ON")  # deleted rows are zeroed on disk, not left in free pages
    return conn


def get_db():
    if "db" not in g:
        g.db = connect()
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db(conn):
    """A new database gets database/schema.sql, then any migrations; an existing one only the migrations it
    hasn't had. Then the default categories and built-in rules, if they were never seeded."""
    fresh = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='accounts'").fetchone() is None
    if fresh:
        conn.executescript(config.SCHEMA_PATH.read_text())
        conn.commit()
    migrations.run(conn, fresh=fresh)
    if conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0] == 0:
        seed_categories(conn)
    if conn.execute("SELECT value FROM settings WHERE key='builtin_rules_seeded'").fetchone() is None:
        seed_builtin_rules(conn)
    conn.commit()


def seed_categories(conn):
    for _, name, _ in CATEGORIES:
        _seed_category(conn, name)


def _seed_category(conn, name):
    i, (group, _, kind) = next((i, c) for i, c in enumerate(CATEGORIES) if c[1] == name)
    conn.execute(
        "INSERT OR IGNORE INTO categories (name, group_name, kind, color, sort_order) VALUES (?,?,?,?,?)",
        (name, group, kind, GROUP_COLORS.get(group), i),
    )


def seed_builtin_rules(conn):
    _seed_rules(conn, BUILTIN_RULES)
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('builtin_rules_seeded', '1')")
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('builtin_rules_version', ?)", (str(BUILTIN_RULES_VERSION),))


def _seed_rules(conn, rules):
    ids = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM categories")}
    for rule in rules:
        actions = []
        for a in rule["actions"]:
            if a["field"] == "category":
                if a["value"] not in ids:
                    continue
                actions.append({"field": "category", "value": ids[a["value"]]})
            else:
                actions.append(a)
        if actions:
            conn.execute(
                "INSERT INTO rules (stage, conditions, actions, origin) VALUES (?,?,?, 'builtin')",
                (rule["stage"], json.dumps(rule["conditions"]), json.dumps(actions)),
            )


def rows(cursor_rows):
    return [dict(r) for r in cursor_rows]
