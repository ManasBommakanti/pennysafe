import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent
ROOT_DIR = BACKEND_DIR.parent



def settings_file():
    """Which settings file to load: FINANCE_ENV_FILE if set (relative to the repo root),
    else .env.prod for real data, else the older single .env. Only one is loaded, so
    sandbox and production keys never mix. In Docker the compose file passes the
    settings in directly and none of these files is inside the container."""
    chosen = os.environ.get("FINANCE_ENV_FILE")
    if chosen:
        return ROOT_DIR / chosen
    prod = ROOT_DIR / ".env.prod"
    return prod if prod.exists() else ROOT_DIR / ".env"


ENV_FILE = settings_file()
load_dotenv(ENV_FILE)  # never overrides variables already set in the environment
load_dotenv(BACKEND_DIR / ".env", override=True)

# A relative FINANCE_DB (e.g. database/sandbox.db) is relative to the repo root, wherever the app is started from.
DB_PATH = ROOT_DIR / os.environ.get("FINANCE_DB", "database/finance.db")
SCHEMA_PATH = ROOT_DIR / "database" / "schema.sql"

PLAID_CLIENT_ID = os.environ.get("PLAID_CLIENT_ID", "")
PLAID_ENV = os.environ.get("PLAID_ENV", "production")  # Trial plan uses the production host
# Plaid issues separate sandbox and production secrets. In sandbox mode PLAID_SANDBOX_SECRET wins if it's set.
PLAID_SECRET = (PLAID_ENV == "sandbox" and os.environ.get("PLAID_SANDBOX_SECRET")) or os.environ.get("PLAID_SECRET", "")
