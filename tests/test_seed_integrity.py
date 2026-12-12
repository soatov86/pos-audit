"""Seed'dan keyin to'lovsiz savdo qolmasligini tekshiruvchi test."""
import sqlite3

from pos.seed import seed


def test_seed_sales_have_payments(tmp_path):
    db = tmp_path / "pos.db"
    seed(str(db), history=True)
    c = sqlite3.connect(str(db)); c.row_factory = sqlite3.Row
    nopay = c.execute("""SELECT COUNT(*) FROM sales s WHERE s.kind='sale'
        AND NOT EXISTS (SELECT 1 FROM payments p WHERE p.sale_id=s.id)""").fetchone()[0]
    total = c.execute("SELECT COUNT(*) FROM sales WHERE kind='sale'").fetchone()[0]
    c.close()
    print(f"\nsale={total} nopay={nopay}")
    assert nopay == 0, f"{nopay} ta to'lovsiz savdo"