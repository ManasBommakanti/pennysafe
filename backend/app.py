"""Personal finance dashboard API (Flask + SQLite).

Run:  python app.py          (serves on http://127.0.0.1:5000)
"""
import os

from flask import Flask, jsonify
from flask_cors import CORS

import config
import security
from db import close_db, connect, init_db
from routes import accounts, categories, data_health, imports, investments, people, plaid, reports, retirement, rules, tags, transactions
from routes.util import bad_request
from services import auto_sync


def create_app():
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024
    CORS(app, origins=["http://localhost:5173", "http://127.0.0.1:5173"])

    app.before_request(security.guard_local_requests)

    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = connect()
    init_db(conn)
    security.encrypt_existing_tokens(conn)
    conn.close()
    # Your bank data: readable by your macOS user only (every database here, not just the active one).
    for p in config.DB_PATH.parent.glob("*.db*"):
        os.chmod(p, 0o600)

    for module in (transactions, categories, rules, accounts, data_health, imports, investments, people, plaid, reports, retirement, tags):
        app.register_blueprint(module.bp)
    app.teardown_appcontext(close_db)

    @app.errorhandler(ValueError)
    def bad_value(e):
        # e.g. limit=abc or date=13/45: answer 400 instead of a server error.
        return bad_request(f"Invalid value: {e}")

    @app.get("/api/health")
    def health():
        return jsonify({"ok": True, "db": config.DB_PATH.name})

    auto_sync.start()  # background Plaid sync twice a day; see services/auto_sync.py
    return app


app = create_app()

if __name__ == "__main__":
    # Bound to localhost only: this server holds your bank data and has no login.
    # The debugger can run code from the browser, so it's opt-in: FLASK_DEBUG=1 python app.py
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 5000)),
            debug=os.environ.get("FLASK_DEBUG") == "1")
