"""Protections for an API that has no login and only runs on this machine.

1. Host check: reject requests whose Host header isn't a local name. Stops DNS
   rebinding, where a web page re-points its own domain at 127.0.0.1 to read the API.
   Outside Docker the connection itself must also come from this machine: a Host header
   is just text another computer can fake, so if the server is ever started on a network
   address (HOST=0.0.0.0) nobody else on the Wi-Fi can read your data. In Docker the
   port is published on 127.0.0.1 only (docker-compose.yml), which does the same job.
2. Write check: every non-GET request must carry X-Requested-With (the frontend
   adds it). Browsers won't send a custom header cross-site without a CORS
   preflight, which only the app's own origins pass, so a page you happen to have
   open can't import files, change rules or start Plaid calls behind your back.
3. Plaid access tokens are encrypted at rest with a key kept outside the database
   (default ~/.config/personal-finance/token.key), so a copied or backed-up
   finance.db doesn't hand out live bank connections.
"""
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from flask import jsonify, request

LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]"}
IN_DOCKER = os.environ.get("FINANCE_IN_DOCKER") == "1"
if IN_DOCKER:
    LOCAL_HOSTS.add("backend")  # the docker-compose service name; set by backend/Dockerfile
LOOPBACK_ADDRS = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
WRITE_HEADER = "X-Requested-With"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def guard_local_requests():
    if not IN_DOCKER and request.remote_addr not in LOOPBACK_ADDRS:
        return jsonify({"error": "This API only answers requests from this computer."}), 403
    host = (request.host or "").rsplit(":", 1)[0].lower()
    if host not in LOCAL_HOSTS:
        return jsonify({"error": "This API only answers on localhost."}), 403
    if request.method not in SAFE_METHODS and not request.headers.get(WRITE_HEADER):
        return jsonify({"error": f"Missing {WRITE_HEADER} header."}), 403
    return None


# ---------------- Plaid token encryption ----------------

PREFIX = "enc:v1:"


def _key_file():
    return Path(os.environ.get("FINANCE_TOKEN_KEY_FILE") or Path.home() / ".config" / "personal-finance" / "token.key")


def _fernet(create=False):
    key = os.environ.get("FINANCE_TOKEN_KEY")
    if not key:
        path = _key_file()
        if not path.exists():
            if not create:
                return None
            path.parent.mkdir(parents=True, exist_ok=True)
            os.chmod(path.parent, 0o700)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(Fernet.generate_key().decode())
        key = path.read_text().strip()
    return Fernet(key.encode())


class TokenKeyError(Exception):
    pass


def encrypt_token(token):
    if not token or token.startswith(PREFIX):
        return token
    return PREFIX + _fernet(create=True).encrypt(token.encode()).decode()


def decrypt_token(stored):
    if not stored or not stored.startswith(PREFIX):
        return stored  # written before encryption existed; encrypt_existing_tokens upgrades it
    f = _fernet()
    if f is None:
        raise TokenKeyError(f"The key that protects your Plaid connections is missing ({_key_file()}). "
                            "Restore it from your backup, or set FINANCE_TOKEN_KEY.")
    try:
        return f.decrypt(stored[len(PREFIX):].encode()).decode()
    except InvalidToken:
        raise TokenKeyError("Your Plaid connections were encrypted with a different key. Restore the original key file.")


def encrypt_existing_tokens(conn):
    rows = conn.execute("SELECT id, access_token FROM plaid_items WHERE access_token NOT LIKE ?", (PREFIX + "%",)).fetchall()
    for r in rows:
        conn.execute("UPDATE plaid_items SET access_token=? WHERE id=?", (encrypt_token(r["access_token"]), r["id"]))
    if rows:
        conn.commit()
