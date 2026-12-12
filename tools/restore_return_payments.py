"""To'lovsiz QAYtarishlarga payments yozish (manfiy summa)."""
import sqlite3
import sys
from datetime import datetime

from pos.config import Config

APPLY = "--apply" in sys.argv

c = sqlite3.connect(Config.DB_PATH)
c.row_factory = sqlite3.Row
rows = c.execute("""SELECT s.id, s.number, s.total, s.paid, s.shift_id, s.created_at
    FROM sales s WHERE s.kind='return'
    AND NOT EXISTS (SELECT 1 FROM payments p WHERE p.sale_id=s.id)
    AND s.paid > 0 ORDER BY s.id""").fetchall()
print(f"to'ldiriladigan qaytarishlar: {len(rows)}")
for r in rows:
    print(f"  [{r['id']}] {r['number']} paid={r['paid']} shift={r['shift_id']}")

if APPLY:
    for r in rows:
        c.execute("INSERT INTO payments(sale_id, method, amount, tip, ref, shift_id, created_at) "
                  "VALUES(?,?,?,?,?,?,?)",
                  (r["id"], "cash", -r["paid"], 0, "restore", r["shift_id"],
                   r["created_at"] or datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    c.commit()
    left = c.execute("""SELECT COUNT(*) FROM sales s WHERE s.kind='return'
        AND NOT EXISTS (SELECT 1 FROM payments p WHERE p.sale_id=s.id)""").fetchone()[0]
    print(f"APPLY qilindi. Qolgan to'lovsiz qaytarish: {left}")
else:
    print("(dry-run)")
c.close()