"""Baza izchilligini tekshiradi (o'qish only — hech narsani o'zgartirmaydi).

Tekshiriladi:
  1. To'lovsiz savdolar («yarim hujjat») va paid != total
  2. Mijoz balini loyalty_transactions yig'indisi bilan solishtirish
  3. Qaytarishlar: original_sale_id, miqdor chegarasi, ball qaytimi
  4. Qoldiq: stock_levels vs stock_movements yig'indisi
  5. Bo'sh savdolar (qatorsiz) va qaytarib bo'lingan hujjatlar
"""
import sqlite3
import sys

# Windows konsoli cp1251 da «←», «✓» kabi belgilar kodlanmaydi va skript
# yozib bo'lgan hisobotning o'rtasida UnicodeEncodeError bilan qulaydi.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DB = "data/pos.db"
c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row
problems = []


def head(t):
    print("\n" + "=" * 62)
    print(t)
    print("=" * 62)


head("1. TO'LOVSIZ yoki summasi mos kelmaydigan savdolar")
rows = c.execute("""
    SELECT s.id, s.number, s.kind, s.total, s.paid, s.created_at,
           (SELECT COUNT(*) FROM sale_items si WHERE si.sale_id = s.id) AS items,
           (SELECT COUNT(*) FROM payments p WHERE p.sale_id = s.id) AS pays,
           (SELECT COALESCE(SUM(ABS(p.amount)),0) FROM payments p WHERE p.sale_id = s.id) AS pay_sum
    FROM sales s ORDER BY s.id""").fetchall()
n_bad = 0
no_pay = []
for r in rows:
    bad = []
    if r["kind"] in ("sale", "return") and r["pays"] == 0 and r["total"] != 0:
        bad.append("to'lov yozuvi YO'Q")
    if abs(abs(r["paid"]) - abs(r["pay_sum"])) > 1:
        bad.append(f"paid={r['paid']/1000:.0f} != to'lovlar {r['pay_sum']/1000:.0f}")
    if r["items"] == 0:
        bad.append("qator YO'Q")
    if bad:
        n_bad += 1
        if n_bad <= 10:  # ro'yxatni qisqa tutamiz: birinchi 10 tasi
            print(f"  [{r['id']}] {r['number']} {r['kind']} {r['created_at']}: " + "; ".join(bad))
        if "to'lov yozuvi YO'Q" in bad:
            no_pay.append(r)
if n_bad == 0:
    print("  toza")
else:
    problems.append(f"{n_bad} ta hujjatda to'lov/qator muammosi")

head("2. Mijoz ballari: customers.points vs loyalty_transactions")
for r in c.execute("""
    SELECT cu.id, cu.name, cu.points,
           COALESCE((SELECT SUM(lt.points) FROM loyalty_transactions lt
                     WHERE lt.customer_id = cu.id), 0) AS calc
    FROM customers cu ORDER BY cu.id"""):
    ok = r["points"] == r["calc"]
    print(f"  [{'OK' if ok else 'FAIL'}] {r['name']}: points={r['points']} "
          f"transaktsiyalar={r['calc']}")
    if not ok:
        problems.append(f"{r['name']}: ball {r['points']} != {r['calc']}")

head("3. Qaytarishlar")
rets = c.execute("""
    SELECT s.id, s.number, s.kind, s.original_sale_id, s.total, s.paid,
           s.points_earned, s.points_redeemed,
           (SELECT number FROM sales o WHERE o.id = s.original_sale_id) AS orig_num,
           (SELECT total FROM sales o WHERE o.id = s.original_sale_id) AS orig_total,
           (SELECT points_redeemed FROM sales o WHERE o.id = s.original_sale_id) AS orig_red,
           (SELECT points_earned FROM sales o WHERE o.id = s.original_sale_id) AS orig_earn
    FROM sales s WHERE s.kind IN ('return','exchange') ORDER BY s.id""").fetchall()
if not rets:
    print("  qaytarishlar yo'q")
for r in rets:
    if r["original_sale_id"] is None:
        print(f"  [FAIL] {r['number']}: original_sale_id BO'SH")
        problems.append(f"{r['number']}: original yo'q")
        continue
    # miqdor chegarasi
    over = c.execute("""
        SELECT p.name, SUM(ABS(si.qty)) AS back
        FROM sale_items si JOIN sale_items oi
             ON oi.sale_id = ? AND oi.product_id = si.product_id
        JOIN products p ON p.id = si.product_id
        WHERE si.sale_id = ?
        GROUP BY si.product_id HAVING back > ABS(oi.qty) + 0.0001""",
                     (r["original_sale_id"], r["id"])).fetchall()
    # barcha qaytarishlar yig'indisi
    tot_back = c.execute("""
        SELECT COALESCE(SUM(ABS(si.qty)),0) FROM sale_items si
        JOIN sales s2 ON s2.id = si.sale_id
        WHERE s2.original_sale_id = ?""", (r["original_sale_id"],)).fetchone()[0]
    tot_orig = c.execute("""
        SELECT COALESCE(SUM(ABS(qty)),0) FROM sale_items WHERE sale_id = ?""",
                         (r["original_sale_id"],)).fetchone()[0]
    # ball qaytimi
    o_total = abs(r["orig_total"] or 0)
    back_ratio = abs(r["total"]) / o_total if o_total else 0
    exp_back = round((r["orig_red"] or 0) * back_ratio)
    exp_take = round((r["orig_earn"] or 0) * back_ratio)
    ok_p = abs((r["points_earned"] or 0) - exp_back) <= 1 and \
        abs((r["points_redeemed"] or 0) - exp_take) <= 1
    msg = (f"{r['number']} ← {r['orig_num']}: pul {abs(r['total'])/1000:,.0f} "
           f"({back_ratio:.0%}), miqdor {tot_back:g}/{tot_orig:g}, "
           f"ball +{r['points_earned']} (kut. {exp_back}) −{r['points_redeemed']} "
           f"(kut. {exp_take})")
    ok = not over and tot_back <= tot_orig + 1e-6 and ok_p
    print(f"  [{'OK' if ok else 'FAIL'}] {msg}")
    if over:
        problems.append(f"{r['number']}: ko'p qaytarilgan {[o['name'] for o in over]}")
    if tot_back > tot_orig + 1e-6:
        problems.append(f"{r['number']}: asl miqdordan ko'p")
    if not ok_p:
        problems.append(f"{r['number']}: ball qaytimi noto'g'ri")

head("4. Qoldiq: stock_levels vs stock_movements")
rows = c.execute("""
    SELECT p.id, p.sku, p.name, sl.location_id, sl.qty, l.name AS loc,
           COALESCE((SELECT SUM(m.qty) FROM stock_movements m
                     WHERE m.product_id = p.id AND m.location_id = sl.location_id), 0) AS mv
    FROM stock_levels sl JOIN products p ON p.id = sl.product_id
    JOIN locations l ON l.id = sl.location_id
    WHERE p.active = 1 AND p.track_stock = 1 AND p.is_service = 0""").fetchall()
bad = [r for r in rows if abs(r["qty"] - r["mv"]) > 0.0001]
print(f"  {len(rows)} yozuv tekshirildi, farq: {len(bad)}")
for r in bad[:15]:
    print(f"  [FARQ] {r['sku']} {r['name']} ({r['loc']}): qoldiq={r['qty']} "
          f"harakatlar={r['mv']}")
if bad:
    problems.append(f"{len(bad)} ta qoldiq yozuvida harakatlar bilan farq")

head("5. Qaytarib bo'lingan savdolar")
for r in c.execute("""
    SELECT s.number, s.kind,
      (SELECT COALESCE(SUM(ABS(qty)),0) FROM sale_items WHERE sale_id = s.id) AS orig,
      (SELECT COALESCE(SUM(ABS(si.qty)),0) FROM sale_items si
         JOIN sales s2 ON s2.id = si.sale_id WHERE s2.original_sale_id = s.id) AS back
    FROM sales s WHERE s.kind = 'sale' AND s.id >= 512 ORDER BY s.id"""):
    full = abs(r["orig"] - r["back"]) < 1e-6
    tag = " — TO'LIQ" if full else ""
    print(f"  {r['number']}: {r['back']:g}/{r['orig']:g} qaytarilgan{tag}")

print("\n" + "=" * 62)
print("XULOSA:", "IZCHILLIK BUZILMAGAN" if not problems else f"{len(problems)} muammo:")
for p in problems:
    print("  -", p)
c.close()
sys.exit(1 if problems else 0)
