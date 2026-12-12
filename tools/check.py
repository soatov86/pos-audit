"""Baza va pul hisob-kitobini tez tekshiruvchi yordamchi skript (ishga tushirish:
    .venv\\Scripts\\python.exe -m tools.check
"""
import sqlite3

from pos.config import Config

c = sqlite3.connect(Config.DB_PATH)
c.row_factory = sqlite3.Row


def so(v):
    return round((v or 0) / 1000.0, 2)


print("— oxirgi savdo qatorlari (so'mda):")
for r in c.execute("SELECT name, qty, price, line_total FROM sale_items "
                   "ORDER BY id DESC LIMIT 6"):
    print(f"   {r['name']:<28} qty={r['qty']:<6} narx={so(r['price']):>12,.0f} "
          f"summa={so(r['line_total']):>14,.2f}")

row = c.execute("SELECT COUNT(*) n, AVG(total) avg, SUM(total) s FROM sales "
                "WHERE kind='sale'").fetchone()
print(f"\n— savdolar: {row['n']} ta, o'rtacha {so(row['avg']):,.0f} so'm, "
      f"jami {so(row['s']):,.0f} so'm")
print("— turlari:", [tuple(r) for r in c.execute(
    "SELECT kind, COUNT(*) FROM sales GROUP BY kind")])

# Soliq narxga kiritilgan (tax_included=1) bo'lsa: total = subtotal - chegirma
# (soliq shu summaning ICHIDA); kiritilmagan bo'lsa: total = asos + soliq.
tax_incl = c.execute("SELECT value FROM settings WHERE key='tax_included'").fetchone()["value"]
if tax_incl == "1":
    cond = "ABS(total - (subtotal - discount_total)) > 2"
else:
    cond = "ABS(total - (subtotal - discount_total + tax_total)) > 2"
bad = c.execute(f"SELECT COUNT(*) FROM sales WHERE {cond}").fetchone()[0]
print(f"— hisob mosmas savdolar soni (tax_included={tax_incl}): {bad}")

inc = c.execute(
    "SELECT COUNT(*) FROM sales s WHERE kind='sale' AND EXISTS "
    "(SELECT 1 FROM payments p WHERE p.sale_id = s.id) AND "
    "(SELECT COALESCE(SUM(p.amount),0) FROM payments p WHERE p.sale_id = s.id) "
    "+ 1 < s.total + s.tip"
).fetchone()[0]
print(f"— to'lovi yetishmaydigan savdolar: {inc}")

print("— ballar:", tuple(c.execute(
    "SELECT SUM(points_earned), SUM(points_redeemed) FROM sales").fetchone()))
print("— eng katta 3 savdo (so'm):",
      [(r[0], so(r[1])) for r in c.execute(
          "SELECT number, total FROM sales ORDER BY total DESC LIMIT 3")])
print("— aksiyalar:", [(r["name"], r["kind"], so(r["value"]) if r["kind"] == "amount"
                        else r["value"], so(r["min_amount"]))
                       for r in c.execute("SELECT name, kind, value, min_amount FROM promotions")])
print("— smenalar:", [tuple(r) for r in c.execute(
    "SELECT status, COUNT(*) FROM shifts GROUP BY status")])
print("— eng katta smena savdosi (so'm):", so(c.execute(
    "SELECT MAX(rev) FROM (SELECT SUM(total) rev FROM sales GROUP BY shift_id)").fetchone()[0]))
print("— mijozlar ballari:", [tuple(r) for r in c.execute(
    "SELECT name, points FROM customers ORDER BY points DESC LIMIT 3")])
