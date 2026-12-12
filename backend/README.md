# Backend

Flask + SQLite API for the finance dashboard. See the root README for setup.

- `python app.py` serves on http://127.0.0.1:5000. Set `FINANCE_DB` to use a different database file.
- `python scripts/seed_demo.py` builds a demo database from realistic fake bank exports.
- `python -m pytest` runs the test suite.
