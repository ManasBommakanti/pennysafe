from datetime import date

from flask import jsonify


def bad_request(message, status=400):
    resp = jsonify({"error": message})
    resp.status_code = status
    return resp


MIN_YEAR, MAX_YEAR = 1900, 2100  # anything outside is a half-typed date (e.g. year 0002), not a real range


def period_args(args):
    """start/end query params, defaulting to the current month. Raises ValueError with a readable message."""
    today = date.today()
    start = args.get("start") or today.replace(day=1).isoformat()
    end = args.get("end") or today.isoformat()
    try:
        s, e = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError:
        raise ValueError("dates must look like 2026-12-31") from None
    if not (MIN_YEAR <= s.year <= MAX_YEAR and MIN_YEAR <= e.year <= MAX_YEAR):
        raise ValueError(f"dates must be between {MIN_YEAR} and {MAX_YEAR}")
    if s > e:
        raise ValueError("the start date must be on or before the end date")
    return start, end
