"""Rules that the app writes down for you when you recategorize or rename.

Like Actual Budget: categorizing a payee creates (or updates) a rule
"payee is X -> category Y"; renaming creates a pre-stage rule
"payee is <old> -> payee <new>" so it runs before category rules.
"""
import json

from services.pipeline import recategorize_all
from services.rules import load_rules


def find_learned(conn, stage, payee, action_field):
    for r in load_rules(conn):
        if r["origin"] != "learned" or r["stage"] != stage:
            continue
        c = r["conditions"]
        if (len(c) == 1 and c[0].get("field") == "payee" and c[0].get("op") == "is"
                and str(c[0].get("value", "")).lower() == payee.lower()
                and any(a.get("field") == action_field for a in r["actions"])):
            return r
    return None


def learn_category(conn, payee, category_id, apply_existing=True):
    existing = find_learned(conn, "default", payee, "category")
    actions = json.dumps([{"field": "category", "value": int(category_id)}])
    if existing:
        conn.execute("UPDATE rules SET actions=?, enabled=1 WHERE id=?", (actions, existing["id"]))
        rule_id = existing["id"]
    else:
        conds = json.dumps([{"field": "payee", "op": "is", "value": payee}])
        rule_id = conn.execute("INSERT INTO rules (stage, conditions, actions, origin) VALUES ('default', ?, ?, 'learned')",
                               (conds, actions)).lastrowid
    conn.commit()
    changed = recategorize_all(conn, "payee = ? COLLATE NOCASE", (payee,)) if apply_existing else 0
    return rule_id, changed


def learn_rename(conn, from_payee, to_payee):
    existing = find_learned(conn, "pre", from_payee, "payee")
    actions = json.dumps([{"field": "payee", "value": to_payee}])
    if existing:
        conn.execute("UPDATE rules SET actions=?, enabled=1 WHERE id=?", (actions, existing["id"]))
        rule_id = existing["id"]
    else:
        conds = json.dumps([{"field": "payee", "op": "is", "value": from_payee}])
        rule_id = conn.execute("INSERT INTO rules (stage, conditions, actions, origin) VALUES ('pre', ?, ?, 'learned')",
                               (conds, actions)).lastrowid
    conn.commit()
    changed = recategorize_all(conn, "payee = ? COLLATE NOCASE", (from_payee,))
    return rule_id, changed
