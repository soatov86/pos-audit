"""Mavjud bazani tiklash: to'lovsiz savdolarga payments yozish.

Faqat `kind='sale'` va payments'i YO'Q savdolar uchun. Summa = total (tiyin).
Method — savdodagi boshqa to'lov bo'lmasa 'cash' (demo maqsadida).
"""
import sqlite3
import sys
from datetime import datetime

from pos.config import Config

APPLY = "--apply" in sys.argv

c = sqlite3.connect(Config.DB_PATH)
c.row_factory = sqlite3.Row
rows = c.execute("""SELECT s.id, s.number, s.total, s.shift_id, s.created_at
    FROM sales s WHERE s.kind='sale'
    AND NOT EXISTS (SELECT 1 FROM payments p WHERE p.sale_id=s.id)
    AND s.total > 0 ORDER BY s.id""").fetchall()
print(f"to'ldiriladigan savdolar: {len(rows)}")
for r in rows[:5]:
    print(f"  [{r['id']}] {r['number']} total={r['total']} shift={r['shift_id']}")

if APPLY:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for r in rows:
        c.execute("INSERT INTO payments(sale_id, method, amount, tip, ref, shift_id, created_at) "
                  "VALUES(?,?,?,?,?,?,?)",
                  (r["id"], "cash", r["total"], 0, "restore", r["shift_id"], r["created_at"] or now))
    c.commit()
    left = c.execute("""SELECT COUNT(*) FROM sales s WHERE s.kind='sale'
        AND NOT EXISTS (SELECT 1 FROM payments p WHERE p.sale_id=s.id)""").fetchone()[0]
    print(f"APPLY qilindi. Qolgan to'lovsiz savdolar: {left}")
else:
    print("(dry-run — --apply bilan yoziladi)")
c.close()