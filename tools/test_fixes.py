"""(a) tranzaksiya va (b) loyalka birligi tuzatishlarini tekshiradi.

Tekshiriladi:
  1. bootstrap'da loyalty_value / cash_round / loyalty_step SO'M da
  2. Qoldiqdan ortiq savdo → 400 va HECH QANDAY yarim yozuv qolmaydi
  3. Oddiy savdo ishlaydi (buzilmagan)
  4. Ballar bilan to'lov (JS hisoblaganidek: ball x loyalty_value so'm)
"""
import sqlite3
import sys

sys.path.insert(0, ".")
from tools.e2e_roles import Client  # noqa: E402

DB = "data/pos.db"
fails = []


def check(cond, okmsg, badmsg):
    if cond:
        print(f"  [OK]   {okmsg}")
    else:
        print(f"  [FAIL] {badmsg}")
        fails.append(badmsg)


def counts():
    c = sqlite3.connect(DB)
    r = {"sales": c.execute("SELECT COUNT(*) FROM sales").fetchone()[0],
         "items": c.execute("SELECT COUNT(*) FROM sale_items").fetchone()[0],
         "pays": c.execute("SELECT COUNT(*) FROM payments").fetchone()[0],
         "mov": c.execute("SELECT COUNT(*) FROM stock_movements").fetchone()[0],
         "audit": c.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0],
         "loy": c.execute("SELECT COUNT(*) FROM loyalty_transactions").fetchone()[0]}
    c.close()
    return r


c = Client()
c.login("admin", "admin123")

print("\n=== 1. Birliklar (bootstrap) ===")
st, b, _ = c.raw("GET", "/api/bootstrap")
s = b["settings"]
print(f"  loyalty_value={s['loyalty_value']} loyalty_step={s['loyalty_step']} "
      f"cash_round={s['cash_round']} tax_percent={s['tax_percent']}")
check(abs(float(s["loyalty_value"]) - 100) < 0.01,
      f"loyalty_value = {s['loyalty_value']} so'm (kutilgan 100)",
      f"loyalty_value = {s['loyalty_value']} — so'm emas!")
check(abs(float(s["loyalty_step"]) - 10000) < 0.01,
      f"loyalty_step = {s['loyalty_step']} so'm", f"loyalty_step noto'g'ri: {s['loyalty_step']}")
check(abs(float(s["cash_round"]) - 100) < 0.01,
      f"cash_round = {s['cash_round']} so'm", f"cash_round noto'g'ri: {s['cash_round']}")
check(float(s["tax_percent"]) == 15.0, "tax_percent = 15 (o'zgarmadi)",
      f"tax_percent buzildi: {s['tax_percent']}")

# JS formulasi endi to'g'ri qiymat berishi
pts, val = 63, float(s["loyalty_value"])
print(f"  JS useBonus(): 63 ball x {val} so'm = {pts * val} so'mgacha (to'g'ri)")
check(pts * val == 6300, "JS ball chegarasi = 6 300 so'm", "JS chegarasi hali ham xato")

print("\n=== 2. Qoldiqdan ortiq savdo → atomik rollback ===")
st, stk, _ = c.raw("GET", "/api/stock")
row = next(r for r in stk if r["sku"] == "EL001")  # Quloqchin TWS qoldiq 0.46
print(f"  {row['name']}: qoldiq {row['qty']}")
before = counts()
print(f"  oldin: {before}")
st, d, _ = c.raw("POST", "/api/sales", json_body={
    "kind": "sale", "items": [{"product_id": row["id"], "qty": 5}],
    "payments": [{"method": "card", "amount": 700000}]})
after = counts()
print(f"  javob: {st} | {d.get('error') if isinstance(d, dict) else d}")
print(f"  keyin: {after}")
check(st == 400, "qoldiqdan ortiq savdo 400 qaytardi", f"kutilgan 400, kelgan {st}")
for k in before:
    check(before[k] == after[k],
          f"{k}: o'zgarmadi ({after[k]}) — rollback ishlagan",
          f"{k} {before[k]} → {after[k]} bo'lib ketdi (YARIM YOZUV!)")

print("\n=== 3. Noto'g'ri to'lov summasi ham rollback qiladi ===")
before = counts()
st, pv, _ = c.raw("POST", "/api/preview",
                  json_body={"items": [{"product_id": row["id"], "qty": 1}]})
total = float(pv["total"])
st, d, _ = c.raw("POST", "/api/sales", json_body={
    "kind": "sale", "items": [{"product_id": row["id"], "qty": 1}],
    "payments": [{"method": "cash", "amount": total - 1000}]})
after = counts()
print(f"  javob: {st} | {d.get('error') if isinstance(d, dict) else d}")
check(st == 400 and all(before[k] == after[k] for k in before),
      f"to'lov yetmasa ham hammasi qaytarildi ({after})",
      f"yarim yozuv qoldi: {before} → {after}")

print("\n=== 4. Oddiy savdo buzilmagan ===")
st, stk, _ = c.raw("GET", "/api/stock")
ok_row = next(r for r in stk if r["sku"] == "DC004")  # Suv Aqua
before = counts()
st, pv, _ = c.raw("POST", "/api/preview",
                  json_body={"items": [{"product_id": ok_row["id"], "qty": 2}]})
t = float(pv["total"])
st, sale, _ = c.raw("POST", "/api/sales", json_body={
    "kind": "sale", "items": [{"product_id": ok_row["id"], "qty": 2}],
    "payments": [{"method": "cash", "amount": t}]})
after = counts()
check(st == 200 and isinstance(sale, dict) and sale.get("number"),
      f"muvaffaqiyatli savdo {sale.get('number') if isinstance(sale, dict) else '?'} jami {t}",
      f"savdo buzildi: {st} {sale}")
check(after["sales"] == before["sales"] + 1 and after["pays"] == before["pays"] + 1
      and after["items"] == before["items"] + 1,
      f"yozuvlar to'liq qo'shildi (savdo+qator+to'lov)", f"yozuvlar to'liq emas: {after}")

print("\n=== 5. Ballar bilan to'lov (mijoz 63 ball) ===")
st, custs, _ = c.raw("GET", "/api/customers?limit=50")
lst = custs if isinstance(custs, list) else custs.get("items", [])
an = next((x for x in lst if "Toshpo" in (x.get("name") or "")), None)
pts0 = an["points"]
print(f"  {an['name']}: {pts0} ball")
st, stk, _ = c.raw("GET", "/api/stock")
r2 = next(r for r in stk if r["sku"] == "DC004")
st, pv, _ = c.raw("POST", "/api/preview",
                  json_body={"items": [{"product_id": r2["id"], "qty": 10}],
                             "customer_id": an["id"]})
t = float(pv["total"])
use = min(pts0 * float(s["loyalty_value"]), t)   # JS mantig'i
left = round(t - use, 3)
print(f"  jami {t} | JS ball bilan yopadi: {use} | qolgan {left}")
st, sale, _ = c.raw("POST", "/api/sales", json_body={
    "kind": "sale", "items": [{"product_id": r2["id"], "qty": 10}], "customer_id": an["id"],
    "payments": [{"method": "bonus", "amount": use}, {"method": "card", "amount": left}]})
check(st == 200 and isinstance(sale, dict) and sale.get("number"),
      f"ball + karta aralash to'lov ISHLADI: {sale.get('number') if isinstance(sale, dict) else '?'} "
      f"(yechilgan ball {sale.get('points_redeemed') if isinstance(sale, dict) else '?'})",
      f"ball to'lovi ishlamadi: {st} {sale.get('error') if isinstance(sale, dict) else sale}")
if isinstance(sale, dict) and sale.get("number"):
    st, cc, _ = c.raw("GET", f"/api/customers/{an['id']}")
    redeemed = sale.get("points_redeemed") or 0
    earned = sale.get("points_earned") or 0
    expect_pts = pts0 - redeemed + earned
    check(cc.get("points") == expect_pts,
          f"ballar to'g'ri: {pts0} − yechilgan {redeemed} + yangi {earned} = {cc.get('points')}",
          f"ballar noto'g'ri: {pts0} → {cc.get('points')}, kutilgan {expect_pts}")

c.logout()
print("\n" + "=" * 60)
print(f"YAKUN: {'BARCHASI OK' if not fails else str(len(fails)) + ' xato'}")
for f in fails:
    print("  -", f)
sys.exit(1 if fails else 0)
