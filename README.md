# Pennysafe

Pennysafe is a private budgeting and investing dashboard that runs entirely on your own computer. It uses React for the frontend, Flask (Python) for the backend, and SQLite for storage.

Your data stays on your machine. The only outside service it talks to is Plaid, and only if you choose to connect your banks through it. Without Plaid, everything works from files you download from your banks.

New here? Follow [First-time setup](#first-time-setup). To see everything the app can do, go to [What it does](#what-it-does).

## First-time setup

Pennysafe runs from its source code, so you'll use a terminal. There are two ways to run it:

- **[Without Docker](#option-1-without-docker):** best if you want to change the code.
- **[With Docker](#option-2-with-docker):** fewer things to install, and one command starts everything.

### 1. Install the tools

| Tool | Version | Needed for |
|---|---|---|
| [Git](https://git-scm.com/) | Any recent version | Both |
| [Python](https://www.python.org/downloads/) | 3.11 or newer | Without Docker |
| [Node.js](https://nodejs.org/) | 22 or newer (20 also works, 21 isn't supported) | Without Docker |
| [Docker Desktop](https://www.docker.com/products/docker-desktop/), or another setup with Compose 2.24 or newer | Any recent version | With Docker |

To see what you already have, run `git --version`, `python3 --version` (`py --version` on Windows), `node --version` or `docker compose version`.

### 2. Download the code

```bash
git clone https://github.com/ManasBommakanti/pennysafe.git
cd pennysafe
```

### 3. Start the app

#### Option 1: Without Docker

The app has two parts, and each needs its own terminal. Start both in the `pennysafe` folder.

**Terminal 1, the backend, on a Mac or Linux:**

```bash
cd backend
python3 -m venv venv                       # first time only
source venv/bin/activate
pip install -r requirements-dev.txt        # first time, and after updates
python app.py
```

**Terminal 1, the backend, on Windows (PowerShell):**

```powershell
cd backend
py -m venv venv                                              # first time only
venv\Scripts\python -m pip install -r requirements-dev.txt   # first time, and after updates
venv\Scripts\python app.py
```

**Terminal 2, the frontend, on any system:**

```bash
cd frontend
npm install                                # first time, and after updates
npm run dev
```

#### Option 2: With Docker

Start Docker Desktop, then run this in the `pennysafe` folder:

```bash
docker compose up --build
```

The first build takes a few minutes. See [More about Docker](#more-about-docker) for how it stores data.

**On a Mac, you can start it with a click instead.** Run this once in the `pennysafe` folder:

```bash
mac/install-app.sh
```

It adds two apps to the Applications folder inside your home folder. **Pennysafe** starts Docker and the app and opens it in your browser, and **Stop Pennysafe** stops it. You can drag them to your Dock. If you move the project folder, run the command again. There's no Windows version yet.

### 4. Open it

Go to <http://127.0.0.1:5173> in your browser. You should see an empty dashboard. Next, [bring in your data](#bringing-in-your-data), or [try it with fake data first](#try-it-with-fake-data-first).

You don't need any settings or keys to import files from your bank. You only need them to [connect banks through Plaid](#connecting-banks-with-plaid-optional).

### Stopping, restarting and updating

- **Stop:** press Ctrl+C in each terminal, or open **Stop Pennysafe** if you use the Mac app.
- **Start again:** repeat step 3, skipping the lines marked "first time".
- **Update:** stop the app, run `git pull` in the `pennysafe` folder, then repeat step 3 with the install lines.

**Your data is in `database/finance.db`, inside the project folder.** Deleting the folder deletes your data, so back up that file first. If you use Plaid, back up [your key](#privacy-and-security) too.

### If something goes wrong

| Problem | What to do |
|---|---|
| Port 5055 is already in use | Another program has it. Close that program, or [use another port](#using-another-port) |
| `npm` warns about an unsupported engine | You probably have Node 21. Install 22 or newer |
| The page says it can't reach the API | The backend isn't running. Check terminal 1 for an error |
| `docker compose` can't connect | Start Docker Desktop and wait until it says it's running |

The app is developed and tested on macOS. The Windows steps haven't been tested yet, so please [open an issue](https://github.com/ManasBommakanti/pennysafe/issues) if something doesn't work. Issues are public, so leave out anything personal.

### Using another port

This works without Docker. Both parts need to know the new port:

```bash
PORT=5056 python app.py                          # terminal 1
API_URL=http://127.0.0.1:5056 npm run dev        # terminal 2
```

In PowerShell, set it first: `$env:PORT = "5056"` in terminal 1, and `$env:API_URL = "http://127.0.0.1:5056"` in terminal 2. Then run the usual commands.

### More about Docker

There are two Compose files, so fake data and real data can't get mixed up:

| File | For | Settings file | Database |
|---|---|---|---|
| `docker-compose.yml` | your real accounts | `.env.prod` | `./database/finance.db` |
| `docker-compose.sandbox.yml` | Plaid's sandbox or demo data | `.env.local` | in memory, gone when the container stops |

This needs Docker Compose v2.24 or newer, for example Docker Desktop, or `brew install colima docker-compose && colima start`. Open <http://127.0.0.1:5173>.

The sandbox file never mounts `./database` or your Plaid token key, so it can't read or change your real data. The real stack always uses Plaid production and refuses to start without its database folder mounted. Both use ports 5055 and 5173, so stop one (`docker compose down`, or add `-f docker-compose.sandbox.yml`) before starting the other.

### Try it with fake data first

```bash
FINANCE_MODE=demo docker compose -f docker-compose.sandbox.yml up --build   # throwaway demo data, reseeded on every start
```

Or without Docker, after setting up the backend and with its environment active:

```bash
cd backend
python scripts/seed_demo.py                       # writes database/demo.db and database/demo_files/*.csv
FINANCE_DB=../database/demo.db python app.py      # serve the demo database instead of your own
```

Demo mode never touches your real database. The generated files in `database/demo_files/` use real bank export formats, so you can also practice importing them.

### Settings

Settings live in two files at the project root, both ignored by git and Docker builds. Copy `.env.example` to each and keep only what that file needs; every setting is optional.

- **`.env.prod`**: your production Plaid keys. Used by `docker-compose.yml` and by `python app.py`.
- **`.env.local`**: your Plaid client ID and sandbox secret, with `PLAID_ENV=sandbox`. Used by `docker-compose.sandbox.yml`, and locally with `FINANCE_ENV_FILE=.env.local python app.py`.

Only one file is loaded at a time, so sandbox and production keys never mix. A single `.env` from older versions still works when there's no `.env.prod`. Keep both files at `chmod 600`.

| Setting | What it does |
|---|---|
| `PLAID_CLIENT_ID`, `PLAID_SECRET` | Your Plaid keys, for automatic bank sync |
| `PLAID_ENV` | `production` (default; real banks on the free Trial plan) or `sandbox` (fake banks) |
| `PLAID_SANDBOX_SECRET` | Plaid's sandbox secret, used when `PLAID_ENV=sandbox` |
| `FINANCE_DB` | Where the database lives. Defaults to `database/finance.db` |

## Bringing in your data

You can import files, connect banks through Plaid, or both. The app recognizes the same transaction from either source and skips duplicates.

### Importing files

Go to **Accounts & Import** and drop in a file. These formats are recognized automatically:

| Source | Files |
|---|---|
| Chase | Checking and credit card CSV |
| Capital One | Checking and credit card CSV |
| American Express | CSV. Charges are positive in Amex files; the app flips them |
| Bank of America | Checking and credit card CSV |
| Wells Fargo | CSV |
| Any bank | OFX or QFX (Quicken/Money) files |
| Fidelity | Positions CSV (Positions → Download) and activity history CSV (Activity & Orders → History → Download) |

For any other CSV, map the columns once (date, description, amount or debit/credit). Re-importing overlapping dates is safe, and every import can be undone.

### Connecting banks with Plaid (optional)

Plaid's **Trial plan** is free and uses real bank data, for up to 10 bank logins.

1. Sign up at <https://dashboard.plaid.com/signup> and apply for the **Trial** plan.
2. Copy your client ID and **production** secret from Developers → Keys into `.env.prod`.
3. Restart the app, then go to **Accounts & Import**:
   - **Connect a bank** for checking, savings and credit cards. Many banks have you sign in on their own website.
   - **Connect investments** for brokerage and retirement accounts, so holdings and investment activity come through.

Good to know:

- **Each new login permanently uses one of the 10 Trial slots**, even if you disconnect it later. The app refuses to link a bank that's already connected; use **Reconnect** for that bank instead.
- **Accounts you already imported from files are matched automatically** by account type and last four digits, so linking doesn't duplicate their history.
- **Some banks ask you to re-approve access** periodically, often once a year. When a sync reports it, click **Reconnect**.
- **Investment history varies by institution.** Plaid passes along whatever your brokerage shares, which is sometimes only recent activity. Import your brokerage's activity history once to fill in the past; Plaid keeps it current from then on.

### How syncing works

- **Twice a day, automatically.** While the app is running, it syncs every connection at 7 AM and 7 PM in your timezone. If you start the app after a missed time, it syncs within a minute. Nothing syncs while the app is closed.
- **Fresh data from your banks.** Before every sync (Sync all, one bank's **Sync** button, or the schedule), the app asks the bank for new data, waits up to 5 minutes for the answers, then saves them. Without this step, Plaid only hands over its last saved copy, which can be most of a day old. The refresh is free on the Trial plan and charged per call on paid Plaid plans.
- **Sync all** on **Accounts & Import** runs the same process on demand.
- **You can see it happening.** A spinner in the sidebar shows a sync in progress on any page. **Accounts & Import** shows each bank's status (asking the bank, saving, up to date or an error), and every page refreshes when the sync finishes.
- **Settings.** The automatic schedule can be turned off on **Accounts & Import**.

### Testing with Plaid's sandbox

Plaid's sandbox has fake banks, so you can try the Plaid flow without real accounts. Put your client ID and the sandbox secret (Plaid Dashboard → Developers → Keys) in `.env.local`, as shown in `.env.example`, then either:

- **With Docker:** `docker compose -f docker-compose.sandbox.yml up --build` starts with an empty in-memory database in sandbox mode and its own throwaway encryption key. Everything is gone when the container stops.
- **Locally:** `FINANCE_ENV_FILE=.env.local python app.py`, with `FINANCE_DB=database/sandbox.db` in `.env.local`, keeps sandbox data in its own database between runs. Sandbox tokens are encrypted with your regular key at `~/.config/personal-finance/token.key`.

In the app, choose **First Platypus Bank** and sign in with `user_good` / `pass_good`. For richer test data, `python backend/scripts/make_sandbox_users.py` writes two custom test users with invented transactions and investments into `sandbox/`. Create a user in Plaid Dashboard → Sandbox → Users, paste one of the files as its configuration, then sign in to First Platypus Bank with that username and any password.

## What it does

- **Dashboard.** Spending, income, savings and net worth for any period, with a running spending chart against the previous period, plain-language highlights, top and most-frequent merchants, upcoming bills, and 12-month trends, including a monthly savings rate that counts 401(k) payroll contributions. In **Monthly spending by group**, click a group in the legend to hide it; the bars rescale to the rest, and the chart remembers your choice.
- **Transactions.** Search, filter and bulk-edit. Change a category and the app offers to remember it as a rule for that payee. You can also rename messy payees, split one purchase across categories, tag transactions (one at a time or many at once), filter by tag, and exclude rows from reports.
- **Spending.** Breakdown by category and group against the previous period, with a 12-month trend and the merchants behind each category. **Monthly spending stats** show your average, median, highest and lowest month over the last 6, 12 or 24 full months; leave out categories (rent, say) to see what the rest averages.
- **Income.** The same view for money coming in: income by category against the previous period, who paid you, a 12-month trend per source, and monthly income stats (average, median, highest and lowest month) with the same category filter.
- **Merchants.** Where you spend most often and most money: visits, visits per month, average purchase and total.
- **People.** Zelle, Venmo, Apple Cash and Cash App payments grouped by person. Decide what money to and from each person means; for example, a roommate's share of rent can lower your rent spending instead of counting as income. **Stats** show money sent or received per month, the biggest month and the largest payments, overall and per person, with the same category filter.
- **Tags.** Labels that cut across categories, such as a trip, a move or a project. Each tag shows what it cost in total: spending after refunds, money paid back to you, the net cost, and a breakdown by category, by month and by payee. Tag transactions by hand or with a rule; tags you set by hand stay put when rules run. Archive a tag when it's over to keep its history but drop it from the pickers.
- **Budgets.** Monthly targets per category, with a "where you should be today" pace marker and one-click budgets from your 3- or 6-month averages.
- **Investments.** Brokerage, IRA and 401(k) accounts together, or one at a time with the account filter: portfolio value, unrealized gains, dividends, allocation by fund (one circle per fund, sized by value, each fund in its own color), holdings combined across accounts with cost basis, and IRA and 401(k) contributions against the year's IRS limits.
- **Coast FIRE.** How much you need invested today to stop saving for retirement and let growth finish the job. Every investment account counts by default, brokerage included; cash is left out as your emergency fund unless you tick it. Balances are split by tax treatment, with this year's contributions against the IRS limits. The calculator works in today's dollars with the real return (after fees and inflation) and shows your coast number, your FIRE number at retirement, and the age you can stop saving at your monthly contributions. The FIRE number takes off Social Security from your claiming age (62 to 70), adds a bridge for the years before it starts, takes off any pension, and covers tax on pre-tax money. It also knows when each account can be reached without the 10% penalty: brokerage and cash any time, IRAs and 401(k)s at 59½ (55 for a 401(k) with the Rule of 55), HSAs at 65. If you retire earlier than that, you only coast once the accounts already open can pay for every year until the rest open, and you set how much of your saving goes into retirement accounts. It also shows what stopping today would leave you with, the coast number at each age, what changes if returns are a point higher or lower, and the monthly savings needed to coast within 5 or 10 years. Inputs start from your accounts and last 12 months of spending, and are saved as you change them.
- **Recurring.** Subscriptions, bills and paychecks detected from regular, similar-sized payments, with yearly cost and next expected date. The **Calendar** view lays them out by day (paid, expected or late) with a balance line from today forward for the accounts you pick; the line counts bills and paychecks only, not card payments or everyday spending.
- **Rules.** A rules engine you can see and edit, with a live preview of the transactions each rule matches. Rules can match on a date or date range (say, the days of a trip), add tags, and split a transaction across categories by percent or fixed amount, with one part taking the rest (say, 70% of every warehouse-club run to Groceries and the rest to Home). Splits you make or remove by hand stay as they are. Tick several rules to delete them at once.
- **Categories.** Rename, regroup or merge categories. Groups drive the dashboard's group chart and colors.
- **Accounts & Import.** Import bank files, connect banks through Plaid, add manual accounts, and track net worth over time. **Liquid net worth** counts only the accounts you can reach today: by default everything except retirement accounts, HSAs and CDs, and the **Liquid** checkbox on each account changes that. A **Data health** check shows each account's last activity and flags balances that don't add up to their transactions (likely missing ones), possible duplicates, and accounts that have gone quiet, with a quiet Dashboard banner only when something needs a look.

## How categorization works

Banks' own categories are often wrong, so every transaction goes through this pipeline:

1. **Clean the payee.** `SQ *BLUE BOTTLE COFFEE 1234 OAKLAND CA` becomes `Blue Bottle Coffee`. Processor prefixes, store numbers, phone numbers and trailing city/state are removed, and well-known brands are recognized.
2. **Start from the bank's category**, translated to this app's categories.
3. **Run rules.** About 40 built-in rules run first, then yours. Broad rules run before specific ones, so the most specific match wins. Rules can match the raw bank description, cleaned payee, amount (money in or out), account or bank category. They can set the category, rename the payee or add a note.
4. **Your manual choices win.** A category you set by hand is locked, and rules never overwrite it. Choose "Let rules decide" to unlock it.

When you recategorize or rename a transaction, the app offers to save a rule (for example, "payee is Blue Bottle Coffee → Coffee Shops") and applies it to past and future transactions.

Credit card payments and moves between your own accounts are **transfers**, so they never count as spending or income.

## How investments work

- **Holdings are snapshots.** Each positions import or Plaid sync replaces an account's current holdings. Past daily values aren't available from brokerages or Plaid.
- **Investment activity is separate from spending.** Buys, sells, dividends and contributions have their own table and never appear in budgets. Money-market sweeps are recognized and hidden.
- **Transfers to your brokerage** count as saving, not spending.
- **Contribution limits.** IRA contributions are counted from activity. "Prior year" contributions count toward last year. 401(k) activity usually includes your employer's match, so use **Enter yours** on the Investments page to type your own year-to-date total from a pay stub.

## Privacy and security

The app is built to run only on your own computer, with outbound HTTPS calls to Plaid and nothing else.

- **Local only.** The API listens on `127.0.0.1` only (Docker publishes it there too) and has no login, so never expose it to a network. It refuses requests that don't come from a local address, accepts cross-origin requests only from its own frontend, and requires the app's `X-Requested-With` header on every change, so websites open in your browser can't read or change your data.
- **Sandbox and real data are kept apart.** Fake data runs from its own Compose file with its own settings file, an in-memory database and a throwaway encryption key; it never mounts your database folder or your real key.
- **Plaid connections are encrypted** with a key stored outside the database, at `~/.config/personal-finance/token.key` (readable only by you). The key is created the first time you link a bank. **Back it up to your password manager:** without it, every bank has to be linked again, and each new link uses one of your 10 Trial slots. To keep the key elsewhere, set `FINANCE_TOKEN_KEY` (the key itself) or `FINANCE_TOKEN_KEY_FILE` (a path).
- **Secrets stay out of code.** Plaid keys live only in `.env.prod` and `.env.local`, which git and Docker builds ignore. Keep them at `chmod 600`.
- **Your data stays out of git.** Databases, migration backups, bank exports (CSV, OFX, QFX) and settings files are all ignored.
- **Data at rest.** Database files are readable only by you, and deleted rows are wiped from disk. Transactions themselves aren't encrypted by the app, so turn on full-disk encryption (FileVault on a Mac) and encrypt your backups. CSV exports are plain text; delete them when you're done.
- **Plaid identifiers never reach the browser.** The API leaves out Plaid account, connection and transaction IDs from its responses.
- **Disconnecting a bank** revokes its access at Plaid and deletes the connection locally. The app warns you if Plaid didn't confirm.
- **Defensive input handling.** Dates are validated, spreadsheet formulas can't sneak into CSV exports, rule patterns have a time limit so a bad one can't freeze the app, and malformed values get a clear error instead of a crash.
- **Debug mode**, which can run code from the browser, is off unless you start the backend with `FLASK_DEBUG=1`.
- **Dependencies are pinned.** Check them now and then with `npm audit` in `frontend/` and `pip-audit -r backend/requirements.txt`.
- **Backups.** **Export all to CSV**, in the sidebar, saves every transaction with your categories.

## Project layout

```
backend/
  app.py                  Flask app setup
  config.py               settings from .env
  db.py                   database connection, schema setup
  migrations.py           runs versioned migrations from database/migrations/
  security.py             localhost-only checks, Plaid token encryption
  routes/                 REST endpoints (transactions, rules, categories, accounts, imports, plaid, reports, investments, people, retirement)
  services/
    normalize.py          payee cleaning
    defaults.py           default categories, built-in rules, bank category mappings
    rules.py              rules engine (conditions, actions, ranking)
    pipeline.py           payee and category pipeline shared by every source
    importers.py          bank CSV, OFX/QFX and generic CSV parsers
    investment_import.py  Fidelity positions and activity parsers, IRS limits
    ingest.py             duplicate-safe inserts, balance snapshots
    plaid_client.py       Plaid API client (transactions and investments)
    auto_sync.py          refresh-then-sync, twice-daily schedule, progress tracking
    investments.py        holdings, investment activity, portfolio reporting
    retirement.py         Coast FIRE: counted accounts, tax buckets, saved plan inputs
    analytics.py          dashboard, budgets, recurring detection, net worth
  scripts/                demo data and Plaid sandbox test-user generators (invented data only)
  tests/                  pytest suite
database/schema.sql       SQLite schema, version 1 (your database files are git-ignored)
database/migrations/      schema changes since then (V002 and up), applied in order at startup
mac/                      makes the Mac app that starts the Docker version
frontend/                 React 18, Vite and Recharts
  src/retirement.js       Coast FIRE math (tested with `npm test`)
```

Run the tests with `cd backend && venv/bin/python -m pytest`, and the calculator tests with `cd frontend && npm test`.

### Database migrations

`database/schema.sql` is version 1: one file that creates a complete database. Schema changes since then are numbered files in `database/migrations/`, named like Flyway's and starting at `V002`: `V002__add_notes.sql`, or a `.py` file with a `migrate(conn)` function for changes to data. At startup the backend applies any it hasn't run yet, in order, each in its own transaction, so a failed migration leaves the database as it was. SQLite's `PRAGMA user_version` records which version a database is on. Before migrating a database that already has data, the backend saves a copy to `database/backups/`, which git ignores. Delete old copies once you're happy with the upgrade.

To change the schema, add the next numbered file. Don't edit one that has already been released.

## Disclaimer

This software is provided **as is**, without warranty of any kind. You use it at your own risk.

You are responsible for securing your own computer, accounts, API keys, databases and backups. The author is **not responsible** for any loss, theft, exposure or misuse of your financial data or credentials, including through an attacker compromising your computer, network, accounts or this software, or through bugs in this software or in third-party services such as Plaid or your banks.

This app is not financial, tax or legal advice. Check important numbers, such as balances and contribution limits, against your bank, brokerage or a professional.
