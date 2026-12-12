import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("FINANCE_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("FINANCE_ENV_FILE", str(tmp_path / "no-settings"))  # never load your real Plaid keys
    for var in ("PLAID_CLIENT_ID", "PLAID_SECRET", "PLAID_SANDBOX_SECRET", "PLAID_ENV"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("FINANCE_TOKEN_KEY_FILE", str(tmp_path / "token.key"))  # never the real key
    monkeypatch.delenv("FINANCE_TOKEN_KEY", raising=False)
    monkeypatch.setenv("FINANCE_AUTO_SYNC", "0")  # no background thread in tests
    import importlib
    import config
    importlib.reload(config)
    import app as app_module
    importlib.reload(app_module)
    application = app_module.create_app()
    application.config["TESTING"] = True
    with application.test_client() as c:
        c.environ_base["HTTP_X_REQUESTED_WITH"] = "test"  # what the frontend sends on writes
        yield c
