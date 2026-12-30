"""Single place where a transaction gets its payee and category.

Order of operations (each step can be overridden by the next):
  1. payee   = cleaned bank description (or Plaid's merchant name)
  2. category = mapped from the bank's own category, if any
  3. rules run (built-in, then yours); "add tag" actions collect in txn['tag_ids'], a split in txn['split']
  4. anything you set by hand (locked) is never touched
"""
from services.defaults import map_bank_category
from services.normalize import clean_payee
from services import splits
from services.rules import apply_rules, compute_split, load_rules, rank_rules
from services.tags import all_tag_ids, save_rule_tags


class Categorizer:
    def __init__(self, conn):
        self.conn = conn
        self.rules = rank_rules(load_rules(conn))
        self.cat_ids = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM categories")}

    def base(self, txn, merchant_hint=None):
        if not txn.get("payee_locked"):
            txn["payee"] = merchant_hint or clean_payee(txn.get("imported_payee", ""))
        if not txn.get("category_locked"):
            name = map_bank_category(txn.get("bank_category"))
            txn["category_id"] = self.cat_ids.get(name) if name else None

    def run(self, txn, merchant_hint=None):
        self.base(txn, merchant_hint)
        txn["tag_ids"] = set()
        txn["split"] = None
        return apply_rules(txn, self.rules)


def recategorize_all(conn, where="1=1", params=()):
    """Re-run the pipeline on existing transactions. Returns how many changed."""
    cz = Categorizer(conn)
    changed = 0
    rows = conn.execute(
        f"SELECT id, account_id, date, amount, imported_payee, payee, bank_category, category_id, pending, "
        f"category_locked, payee_locked, tags_locked, split_locked, is_split_parent, notes, merchant_hint FROM transactions WHERE parent_id IS NULL AND {where}",
        params,
    ).fetchall()
    current_tags = all_tag_ids(conn)
    current_parts = splits.parts_by_parent(conn, [r["id"] for r in rows if r["is_split_parent"] and not r["split_locked"]])
    for r in rows:
        txn = dict(r)
        before = (txn["payee"], txn["category_id"], txn["notes"])
        cz.run(txn, txn.get("merchant_hint"))
        moved = (txn["payee"], txn["category_id"], txn["notes"]) != before
        if moved:
            conn.execute(
                "UPDATE transactions SET payee=?, category_id=?, notes=? WHERE id=?",
                (txn["payee"], txn["category_id"], txn["notes"], txn["id"]),
            )
        if not txn["tags_locked"] and save_rule_tags(conn, txn["id"], txn["tag_ids"], current_tags.get(txn["id"], set())):
            moved = True
        parts = compute_split(txn["amount"], txn["split"]) if txn["split"] else None
        if splits.sync_rule_split(conn, txn, parts, current_parts.get(txn["id"], [])):
            moved = True
        changed += moved
    conn.commit()
    return changed
