-- SQLite schema for the personal finance dashboard: schema version 1.
-- This one file creates a complete database. Later changes go in database/migrations/ as V002__description.sql
-- and up (see backend/migrations.py).

-- Amount convention everywhere: signed from the account's point of view.
--   negative = money leaving (purchase, bill, transfer out)
--   positive = money arriving (paycheck, refund, card payment received)
-- Credit card balances are stored as negative numbers (money owed).

PRAGMA foreign_keys = ON;

CREATE TABLE accounts (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    name               TEXT NOT NULL,
    institution        TEXT NOT NULL DEFAULT '',
    type               TEXT NOT NULL DEFAULT 'checking',   -- checking | savings | credit | cd | investment | other
    subtype            TEXT,                               -- investments: brokerage | roth_ira | traditional_ira | 401k | roth_401k | hsa | other
    mask               TEXT,                               -- last 4 digits
    source             TEXT NOT NULL DEFAULT 'manual',     -- manual | csv | plaid
    plaid_item_id      TEXT,
    plaid_account_id   TEXT UNIQUE,
    current_balance    REAL,
    credit_limit       REAL,
    balance_updated_at TEXT,
    hidden             INTEGER NOT NULL DEFAULT 0,
    -- Whether the account counts toward liquid net worth. NULL = automatic: everyday and taxable accounts count;
    -- retirement accounts, HSAs and CDs don't. 1 / 0 = you checked or unchecked it on the Accounts page.
    liquid             INTEGER,
    created_at         TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE balance_snapshots (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    date       TEXT NOT NULL,
    balance    REAL NOT NULL,
    UNIQUE (account_id, date)
);

CREATE TABLE categories (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE,
    group_name TEXT NOT NULL DEFAULT 'Other',
    kind       TEXT NOT NULL DEFAULT 'expense',  -- expense | income | transfer
    color      TEXT,
    budget     REAL,                              -- monthly budget (expense categories)
    hidden     INTEGER NOT NULL DEFAULT 0,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE transactions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id      INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    date            TEXT NOT NULL,                -- YYYY-MM-DD
    amount          REAL NOT NULL,
    imported_payee  TEXT NOT NULL DEFAULT '',     -- raw bank description, never edited
    payee           TEXT NOT NULL DEFAULT '',     -- cleaned display name
    merchant_hint   TEXT,                         -- Plaid's merchant name, used instead of our cleaner
    bank_category   TEXT,                         -- category the bank/Plaid assigned
    category_id     INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    category_locked INTEGER NOT NULL DEFAULT 0,   -- 1 = user picked it; rules leave it alone
    payee_locked    INTEGER NOT NULL DEFAULT 0,
    tags_locked     INTEGER NOT NULL DEFAULT 0,   -- 1 = you set this row's tags by hand; rules leave them alone
    split_locked    INTEGER NOT NULL DEFAULT 0,   -- 1 = you split it (or removed a split) by hand; rules leave it alone
    notes           TEXT NOT NULL DEFAULT '',
    excluded        INTEGER NOT NULL DEFAULT 0,   -- hide from reports
    pending         INTEGER NOT NULL DEFAULT 0,
    parent_id       INTEGER REFERENCES transactions(id) ON DELETE CASCADE,
    is_split_parent INTEGER NOT NULL DEFAULT 0,
    source          TEXT NOT NULL DEFAULT 'manual',  -- manual | csv | ofx | plaid
    external_id     TEXT,                         -- Plaid transaction_id / OFX FITID
    import_hash     TEXT,                         -- dedupe key for CSV rows
    import_id       INTEGER REFERENCES imports(id) ON DELETE SET NULL,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (account_id, external_id),
    UNIQUE (account_id, import_hash)
);
CREATE INDEX idx_tx_date ON transactions(date);
CREATE INDEX idx_tx_category ON transactions(category_id);
CREATE INDEX idx_tx_payee ON transactions(payee);

-- Tags: labels that cut across categories, such as a trip, a move or a project.
-- A transaction can have any number of tags. Tagging a split purchase tags all its parts in reports.
CREATE TABLE tags (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE COLLATE NOCASE,
    color      TEXT,
    archived   INTEGER NOT NULL DEFAULT 0,   -- 1 = done (a past trip): kept, but left out of pickers
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE transaction_tags (
    transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    tag_id         INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (transaction_id, tag_id)
);
CREATE INDEX idx_txtags_tag ON transaction_tags(tag_id);

-- Rules follow Actual Budget's model: all conditions must match, then every action runs.
-- Rules run in stage order (pre, default, post); inside a stage, broad rules run first
-- so more specific rules win.
CREATE TABLE rules (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    stage      TEXT NOT NULL DEFAULT 'default',   -- pre | default | post
    conditions TEXT NOT NULL,                      -- JSON [{field, op, value}]
    actions    TEXT NOT NULL,                      -- JSON [{field, value}]
    origin     TEXT NOT NULL DEFAULT 'user',       -- builtin | user | learned
    enabled    INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE imports (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id    INTEGER REFERENCES accounts(id) ON DELETE CASCADE,
    filename      TEXT,
    format        TEXT,
    rows_total    INTEGER NOT NULL DEFAULT 0,
    rows_added    INTEGER NOT NULL DEFAULT 0,
    rows_skipped  INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE plaid_items (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id          TEXT NOT NULL UNIQUE,
    access_token     TEXT NOT NULL,
    institution_name TEXT,
    institution_id   TEXT,
    products         TEXT NOT NULL DEFAULT 'transactions',   -- transactions | investments
    cursor           TEXT,
    inv_synced_through TEXT,
    last_synced_at   TEXT,
    last_error       TEXT,
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ---------- Investments ----------
-- Holdings are the latest snapshot per account (replaced on each positions import / sync).
-- Account value history lives in balance_snapshots, one row per import/sync date.
CREATE TABLE securities (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    key               TEXT NOT NULL UNIQUE,      -- symbol, or 'name:<description>' when there is no symbol
    symbol            TEXT,
    name              TEXT NOT NULL DEFAULT '',
    asset_class       TEXT NOT NULL DEFAULT 'other', -- stock | etf | mutual_fund | cash | bond | other
    plaid_security_id TEXT UNIQUE,
    price             REAL,
    price_as_of       TEXT
);

CREATE TABLE holdings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id  INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    security_id INTEGER NOT NULL REFERENCES securities(id) ON DELETE CASCADE,
    quantity    REAL,
    price       REAL,
    value       REAL NOT NULL DEFAULT 0,
    cost_basis  REAL,                            -- total cost; NULL when unknown
    as_of       TEXT NOT NULL,
    UNIQUE (account_id, security_id)
);

CREATE TABLE investment_transactions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id   INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    date         TEXT NOT NULL,
    type         TEXT NOT NULL,                  -- buy | sell | dividend | interest | contribution | withdrawal | fee | reinvest | sweep | valuation | other
    contribution_year INTEGER,                   -- tax year for contributions ("PRIOR YEAR" deposits count for last year)
    security_id  INTEGER REFERENCES securities(id) ON DELETE SET NULL,
    quantity     REAL,
    price        REAL,
    amount       REAL NOT NULL DEFAULT 0,        -- cash effect on the account (negative = cash out, e.g. a buy)
    fees         REAL,
    description  TEXT NOT NULL DEFAULT '',
    source       TEXT NOT NULL DEFAULT 'csv',
    external_id  TEXT,
    import_hash  TEXT,
    import_id    INTEGER REFERENCES imports(id) ON DELETE SET NULL,
    UNIQUE (account_id, external_id),
    UNIQUE (account_id, import_hash)
);
CREATE INDEX idx_invtx_date ON investment_transactions(date);

CREATE TABLE settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);
