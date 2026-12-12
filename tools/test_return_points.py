"""Qaytarishda loyalka ballari qaytarilishini tekshiradi.

Stsenariylar:
  1. Ballar + naqd aralash savdo → QISMAN qaytarish: ballar summa nisbatida
     qayadi (yechilgan ball qisman qaytariladi, savdoda qo'shilgan ball olinadi)
  2. Asl savdodan ko'p qaytarish → 400 va yarim hujjat qolmaydi
  3. Bir marta qaytarilgan savdoni qayta qaytarish → 400
  4. To'liq qaytarish → barcha ballar to'liq qaytadi, mijoz boshlang'ich holatga
     qaytadi (pul + ball + qoldiq)
"""
import sqlite3
import sys

sys.path.insert(0, ".")
from tools.e2e_roles import Client  # noqa: E402

DB = "data/pos.db"
fails = []


def check(cond, ok, bad):
    print(f"  [{'OK' if cond else 'FAIL'}]   {ok if cond else bad}")
    if not cond:
        fails.append(bad)


def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c


def points(cid):
    c = db()
    v = c.execute("SELECT points FROM customers WHERE id = ?", (cid,)).fetchone()[0]
    c.close()
    return v


def sale_counts():
    c = db()
    r = {"sales": c.execute("SELECT COUNT(*) FROM sales").fetchone()[0],
         "pay": c.execute("SELECT COUNT(*) FROM payments").fetchone()[0],
         "loy": c.execute("SELECT COUNT(*) FROM loyalty_transactions").fetchone()[0]}
    c.close()
    return r


c = Client()
c.login("admin", "admin123")

# ---- tayyorgarlik: mijoz 5 (Qodirova Zilola) uchun yetarli ball
st, boot, _ = c.raw("GET", "/api/bootstrap")
VAL = float(boot["settings"]["loyalty_value"])       # 1 ball = 100 so'm
STEP = float(boot["settings"]["loyalty_step"])       # 1 ball / 10 000 so'm
CID = 5
p0 = points(CID)
print(f"\nMijoz 5: {p0} ball | 1 ball = {VAL} so'm | 1 ball = {STEP:,.0f} so'm savdoga")

# 2 ta mahsulot: qimmatroq (EL004) va arzon (DC004)
st, stk, _ = c.raw("GET", "/api/stock")
A = next(r for r in stk if r["sku"] == "EL004")
B = next(r for r in stk if r["sku"] == "DC004")

print("\n=== 1. Aralash to'lov va QISMAN qaytarish ===")
st, pv, _ = c.raw("POST", "/api/preview", json_body={
    "items": [{"product_id": A["id"], "qty": 1}, {"product_id": B["id"], "qty": 3}],
    "customer_id": CID})
total = float(pv["total"])
use = min(p0 * VAL, total)
left = round(total - use, 3)
st, s1, _ = c.raw("POST", "/api/sales", json_body={
    "kind": "sale", "customer_id": CID,
    "items": [{"product_id": A["id"], "qty": 1}, {"product_id": B["id"], "qty": 3}],
    "payments": [{"method": "bonus", "amount": use}, {"method": "card", "amount": left}]})
check(st == 200, f"savdo {s1['number']}: jami {total}, ball {use}, karta {left}",
      f"savdo buzildi: {st} {s1}")
red, earn = s1["points_redeemed"], s1["points_earned"]
p1 = points(CID)
check(p1 == p0 - red + earn, f"ball: {p0} − {red} + {earn} = {p1}",
      f"ball noto'g'ri: kutilgan {p0 - red + earn}, fakt {p1}")

# ---- B mahsulotini qaytarish (nisbat < 1)
st, cart, _ = c.raw("GET", f"/api/sales/{s1['id']}/cart")
lineB = next(x for x in cart["items"] if x["sku"] == "DC004")
st, pvB, _ = c.raw("POST", "/api/preview", json_body={
    "kind": "return", "original_sale_id": s1["id"], "customer_id": CID,
    "items": [{"product_id": B["id"], "qty": 3}]})
back = float(pvB["total"])
print(f"  qaytariladi: {lineB['name']} 3 dona = {back} so'm ({back / total:.0%} savdodan)")
st, r1, _ = c.raw("POST", "/api/sales", json_body={
    "kind": "return", "original_sale_id": s1["id"], "customer_id": CID,
    "items": [{"product_id": B["id"], "qty": 3}],
    "payments": [{"method": "card", "amount": back}]})
check(st == 200, f"qisman qaytarish {r1['number']}: {back} so'm",
      f"qaytarish ishlamadi: {st} {r1}")
if st == 200:
    ratio = back / total
    exp_back = round(red * ratio)
    exp_take = round(earn * ratio)
    p2 = points(CID)
    print(f"  ball: qaytadi {r1['points_earned']} (kutilgan ~{exp_back}), "
          f"olinadi {r1['points_redeemed']} (kutilgan ~{exp_take})")
    check(abs(r1["points_earned"] - exp_back) <= 1,
          f"yechilgan ball nisbatda qaytdi: {r1['points_earned']}",
          f"yechilgan ball noto'g'ri: {r1['points_earned']} vs {exp_back}")
    check(abs(r1["points_redeemed"] - exp_take) <= 1,
          f"savdo balli nisbatda olindi: {r1['points_redeemed']}",
          f"savdo balli noto'g'ri: {r1['points_redeemed']} vs {exp_take}")
    check(p2 == p1 + r1["points_earned"] - r1["points_redeemed"],
          f"mijoz balli: {p1} + {r1['points_earned']} − {r1['points_redeemed']} = {p2}",
          f"mijoz balli chalkash: kutilgan {p1 + r1['points_earned'] - r1['points_redeemed']}, fakt {p2}")

print("\n=== 2. Ko'p qaytarish → 400, yarim hujjat qolmaydi ===")
before = sale_counts()
st, d, _ = c.raw("POST", "/api/sales", json_body={
    "kind": "return", "original_sale_id": s1["id"], "customer_id": CID,
    "items": [{"product_id": A["id"], "qty": 5}],
    "payments": [{"method": "card", "amount": 1}]})
after = sale_counts()
check(st == 400, f"400 qaytardi: {d.get('error') if isinstance(d, dict) else d}",
      f"kutilgan 400, kelgan {st}")
check(before == after, f"yarim hujjat qolmadi {after}", f"yozuvlar o'zgardi {before}→{after}")

print("\n=== 3. Qaytarilgan qatorni qayta qaytarish → 400 ===")
st, d, _ = c.raw("POST", "/api/sales", json_body={
    "kind": "return", "original_sale_id": s1["id"], "customer_id": CID,
    "items": [{"product_id": B["id"], "qty": 1}],
    "payments": [{"method": "card", "amount": 1}]})
check(st == 400, f"400 qaytardi: {d.get('error') if isinstance(d, dict) else d}",
      f"takroriy qaytarish o'tib ketdi: {st} {d}")

print("\n=== 4. To'liq qaytarish → barcha ballar qaytadi ===")
st, cart, _ = c.raw("GET", f"/api/sales/{s1['id']}/cart")
rest = [x for x in cart["items"] if x["qty"] > 0]
st, pvF, _ = c.raw("POST", "/api/preview", json_body={
    "kind": "return", "original_sale_id": s1["id"], "customer_id": CID,
    "items": [{"product_id": x["product_id"], "qty": x["qty"]} for x in rest]})
backF = float(pvF["total"])
st, r2, _ = c.raw("POST", "/api/sales", json_body={
    "kind": "return", "original_sale_id": s1["id"], "customer_id": CID,
    "items": [{"product_id": x["product_id"], "qty": x["qty"]} for x in rest],
    "payments": [{"method": "card", "amount": backF}]})
check(st == 200, f"qolgan qismi qaytarildi {r2['number']}: {backF} so'm",
      f"to'liq qaytarish ishlamadi: {st} {r2}")
p3 = points(CID)
total_back = r1["points_earned"] + (r2["points_earned"] or 0)
total_take = r1["points_redeemed"] + (r2["points_redeemed"] or 0)
check(abs(total_back - red) <= 2 and abs(total_take - earn) <= 2,
      f"jami: yechilgan {red} qaytdi ({total_back}), savdo balli {earn} olindi ({total_take})",
      f"ballar to'liq qoplanmadi: qaytdi {total_back}/{red}, olindi {total_take}/{earn}")
check(abs(p3 - p0) <= 2, f"mijoz boshlang'ich ballga qaytdi: {p0} → {p3}",
      f"mijoz balli qaytmadi: {p0} → {p3}")
check(abs((back + backF) - total) <= 1,
      f"pul ham to'liq qaytdi: {back} + {backF} = {back + backF} (savdo {total})",
      f"pul qaytmadi: {back} + {backF} vs {total}")

c.logout()
print("\n" + "=" * 58)
print("YAKUN:", "BARCHASI OK" if not fails else f"{len(fails)} xato")
for f in fails:
    print("  -", f)
sys.exit(1 if fails else 0)
