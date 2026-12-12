"""Savdo, to'lov, qaytarish, almashirish va loyalka."""
from __future__ import annotations

import json
import sqlite3

from pos.db import (audit, fmt_money, money, money_out, next_number, now, one, q, scalar,
                    tx)
from pos.services.common import BizError, add_stock, get_product
from pos.services.pricing import compute_cart, finalize, round_cash

KINDS = {"sale", "return", "exchange"}
METHODS = {"cash", "card", "transfer", "bonus", "credit", "voucher"}


def _load_items(conn: sqlite3.Connection, raw_items: list[dict], settings: dict,
                can_override_price: bool, location_id: int) -> list[dict]:
    """Savatcha qatorlarini tayyorlaydi.

    DIQQAT — pul konventsiyasi: API payloadi va compute_cart kiritishi SO'M da
    (kasr son), bazadagi narxlar esa TIYIN da saqlanadi. Shuning uchun bazadan
    olingan narxlar shu yerda so'mga o'tkaziladi (money_out) — aks holda
    compute_cart ularni so'm deb yana 1000 marta ko'paytirib yuboradi.
    """
    if not raw_items:
        raise BizError("Savatcha bo'sh")
    out = []
    for raw in raw_items:
        pid = raw.get("product_id")
        prod = get_product(conn, int(pid)) if pid else None
        if prod is None:
            if raw.get("custom") and raw.get("name"):
                qty = float(raw.get("qty") or 1)
                out.append({
                    "product_id": None, "name": str(raw["name"])[:120], "sku": "",
                    "qty": qty, "price": float(raw.get("price") or 0), "cost_price": 0.0,
                    "tax_percent": float(settings.get("tax_percent") or 0),
                    "discount": float(raw.get("discount") or 0),
                    "line_note": raw.get("note") or "",
                })
                continue
            raise BizError("Mahsulot topilmadi")
        if not prod["active"]:
            raise BizError(f"«{prod['name']}» faol emas")
        qty = float(raw.get("qty") or 0)
        if qty <= 0:
            raise BizError("Miqdor 0 dan katta bo'lishi kerak")
        price = float(raw["price"]) if (can_override_price and raw.get("price") not in
                                        (None, "")) else money_out(prod["price"])
        if price < 0:
            raise BizError("Narx manfiy bo'lishi mumkin emas")
        out.append({
            "product_id": prod["id"], "name": prod["name"], "sku": prod["sku"],
            "qty": qty, "price": price, "cost_price": money_out(prod["cost_price"]),
            "tax_percent": float(prod["tax_percent"]),
            "discount": float(raw.get("discount") or 0), "line_note": raw.get("note") or "",
        })
    return out


def apply_original_prices(conn: sqlite3.Connection, res: dict, settings: dict,
                          original_sale_id) -> dict:
    """Qaytarish/almashirishda qator chegirmalarini ASL hujjatdagi haqiqiy
    summaga moslaydi va `res`ni qaytadan yakunlaydi.

    Qaytarishda aksiyalar qayta qo'llanilmaydi (use_promotions=False), shuning
    uchun aksiya chegirmasi yo'qoladi — uni asl hujjat qatoridan olamiz. Aks
    holda mijoz aksiya bilan to'laganidan ko'ra ko'proq qaytarib olardi.

    HISOBOT (preview) va HUJJAT (create_sale) bir xil sonni ko'rsatishi uchun
    bu funksiya ikkala joyda ham chaqiriladi — avval faqat create_sale'da edi,
    shuning uchun kassa «182 360 qaytariladi» deb ko'rsatib, tasdiqda
    «180 420 qaytariladi, 182 360 kiritildi» degan ziddiyatli xato berardi.
    """
    for ln in res["lines"]:
        if ln["product_id"] is None:
            continue
        orig_ln = one(
            conn,
            "SELECT qty, line_total FROM sale_items WHERE sale_id = ? AND product_id = ? "
            "ORDER BY id LIMIT 1",
            (original_sale_id, ln["product_id"]),
        )
        if orig_ln is None or not orig_ln["qty"]:
            continue
        net_per_unit = int(orig_ln["line_total"]) / float(orig_ln["qty"])
        want_net = int(round(net_per_unit * ln["qty"]))
        ln["discount"] = max(0, min(ln["gross"] - want_net, ln["gross"]))
    return finalize(res["lines"], res["subtotal"], settings, res["promotions"])


def preview(conn: sqlite3.Connection, payload: dict, settings: dict,
            user: sqlite3.Row | None = None, location_id: int = 1) -> dict:
    from pos.db import money_out
    customer = None
    if payload.get("customer_id"):
        customer = one(conn, "SELECT * FROM customers WHERE id = ?", (payload["customer_id"],))
    items = _load_items(conn, payload.get("items") or [], settings,
                        bool(payload.get("allow_price")), location_id)
    res = compute_cart(
        conn, items, settings, customer=customer,
        manual_discount_total=money(payload.get("manual_discount")),
        use_promotions=bool(payload.get("use_promotions", True)),
        user_discount_percent=float(payload.get("discount_percent") or 0),
    )
    if payload.get("kind") in ("return", "exchange") and payload.get("original_sale_id"):
        res = apply_original_prices(conn, res, settings, payload["original_sale_id"])
    lines = []
    for ln in res["lines"]:
        lines.append({
            "product_id": ln["product_id"], "name": ln["name"], "sku": ln["sku"],
            "qty": ln["qty"], "price": money_out(ln["price"]),
            "discount": money_out(ln["discount"]), "tax": money_out(ln["tax"]),
            "total": money_out(ln["net"]), "promo": ln["promo_label"],
            "note": ln["line_note"],
        })
    return {
        "lines": lines,
        "subtotal": money_out(res["subtotal"]),
        "discount_total": money_out(res["discount_total"]),
        "tax_total": money_out(res["tax_total"]),
        "total": money_out(res["total"]),
        # Aksiya summasi ham SO'M da: `promotions` ichida tiyin qolsa, brauzer
        # va tekshiruvlarda 1000 barobar katta son ko'rinardi.
        "promotions": [{**p, "amount": money_out(p.get("amount"))}
                       for p in res["promotions"]],
    }


def create_sale(conn: sqlite3.Connection, payload: dict, user: sqlite3.Row,
                location_id: int, settings: dict, shift_id: int | None = None,
                ip: str = "") -> dict:
    """Savdo yaratadi: tekshiradi, hisoblaydi, qoldiqni yozadi, to'lovni qayd etadi.

    ATOMIK: savdo, uning qatorlari, qoldiq o'zgarishi, to'lovlar va loyalka
    ballari bitta tranzaksiyada yoziladi. Oraliq qadamda xato bo'lsa (masalan
    qoldiq yetmasa) hammasi qaytariladi — to'lovsiz "yarim chek" qolmaydi.
    """
    with tx(conn):
        return _create_sale(conn, payload, user, location_id, settings, shift_id, ip)


def _create_sale(conn: sqlite3.Connection, payload: dict, user: sqlite3.Row,
                 location_id: int, settings: dict, shift_id: int | None,
                 ip: str) -> dict:
    kind = payload.get("kind", "sale")
    if kind not in KINDS:
        raise BizError("Noma'lum hujjat turi")
    customer = None
    if payload.get("customer_id"):
        customer = one(conn, "SELECT * FROM customers WHERE id = ?", (payload["customer_id"],))
        if customer is None:
            raise BizError("Mijoz topilmadi")

    items = _load_items(conn, payload.get("items") or [], settings,
                        bool(payload.get("allow_price")), location_id)
    if kind in ("return", "exchange"):
        orig_id = payload.get("original_sale_id")
        orig = one(conn, "SELECT * FROM sales WHERE id = ?", (orig_id,)) if orig_id else None
        if orig is None:
            raise BizError("Asl savdo topilmadi")
        if orig["kind"] not in ("sale", "return"):
            raise BizError("Faqat yakuniy savdoni qaytarish mumkin")
        if settings.get("require_customer_refund") and not customer:
            raise BizError("Qaytarish uchun mijozni tanlang")

    res = compute_cart(
        conn, items, settings, customer=customer,
        manual_discount_total=money(payload.get("manual_discount")),
        use_promotions=bool(payload.get("use_promotions", True)) and kind == "sale",
        user_discount_percent=float(payload.get("discount_percent") or 0),
    )

    # ---- doimiylik tekshiruvi: qaytarish miqdori asl savdodan oshmasin
    # (to'lov tekshiruvidan OLDIN qilinadi — aks holda mijozga noto'g'ri xato
    # ko'rinadi: avval "to'lov teng emas", keyin "ko'p qaytarish")
    if kind in ("return", "exchange"):
        for ln in res["lines"]:
            if ln["product_id"] is None:
                continue
            already = scalar(
                conn,
                "SELECT COALESCE(SUM(si.qty), 0) FROM sale_items si JOIN sales s ON s.id = si.sale_id "
                "WHERE s.original_sale_id = ? AND si.product_id = ?",
                (payload.get("original_sale_id"), ln["product_id"]), 0.0,
            )
            orig_qty = scalar(
                conn, "SELECT COALESCE(SUM(qty), 0) FROM sale_items WHERE sale_id = ? AND product_id = ?",
                (payload.get("original_sale_id"), ln["product_id"]), 0.0,
            )
            if ln["qty"] + already > orig_qty + 1e-9:
                raise BizError(
                    f"«{ln['name']}» ni ko'pi bilan {orig_qty - already:g} dona qaytarish mumkin"
                )

    # ---- qaytarish summasi asl savdodagi HAQIQIY summaga teng bo'lishi kerak
    # (preview ham shu funksiyani ishlatadi — kassa bilan hujjat bir xil sonni
    # ko'rsatishi uchun).
    if kind in ("return", "exchange"):
        res = apply_original_prices(conn, res, settings, payload.get("original_sale_id"))

    total = res["total"]
    sign = -1 if kind in ("return", "exchange") else 1
    # qaytarishda mijozga qaytariladigan summa — musbat sona, hujjatda manfiy
    payable = abs(total)

    payments = payload.get("payments") or []
    if kind == "sale" and not payments:
        raise BizError("To'lov kiritilmadi")
    paid_total = 0
    tip_total = 0
    bonus_used = 0
    pay_rows = []
    for p in payments:
        method = (p.get("method") or "").strip()
        if method not in METHODS:
            raise BizError(f"Noma'lum to'lov turi: {method}")
        amt = money(p.get("amount"))
        tip = money(p.get("tip"))
        if amt < 0 or tip < 0:
            raise BizError("To'lov summasi manfiy bo'lishi mumkin emas")
        if amt == 0 and tip == 0:
            continue
        if method == "bonus":
            bonus_used += amt
        paid_total += amt
        tip_total += tip
        pay_rows.append((method, amt, tip, p.get("ref") or ""))

    if kind == "sale":
        if paid_total + 1 < total + tip_total:
            raise BizError(
                f"To'lov yetarli emas: {fmt_money(paid_total)} kiritildi, "
                f"{fmt_money(total + tip_total)} kerak"
            )
    else:
        if pay_rows and paid_total != payable:
            raise BizError(
                f"Qaytarish summasi bilan to'lov summasi teng emas: {fmt_money(payable)} "
                f"qaytariladi, {fmt_money(paid_total)} kiritildi"
            )

    # ---- loyalka
    # KONVENSIYA: services'ga keladigan `settings` — db.settings_map() natijasi.
    # Unda loyalty_step / loyalty_value / cash_round ALLOQACHON tiyinga aylantirilgan
    # (tax_percent — son, tax_included — bool). Shuning uchun bu yerda qayta money()
    # chaqirilmaydi, aks holda qiymat 1000 marta ko'payib ketadi.
    points_earned = 0
    points_redeemed = 0
    if kind == "sale" and customer is not None:
        rate = float(settings.get("loyalty_rate") or 0)
        step = int(settings.get("loyalty_step") or 0)
        if rate > 0 and step > 0:
            points_earned = int((total // step) * rate)
    if bonus_used:
        value = int(settings.get("loyalty_value") or 0)
        if value <= 0:
            raise BizError("Ballarning qiymati sozlanmagan")
        points_redeemed = int((bonus_used + value - 1) // value)
        if customer is None:
            raise BizError("Ballarni ishlatish uchun mijozni tanlang")
        if kind == "sale" and points_redeemed > (customer["points"] or 0):
            raise BizError(
                f"Mijozda yetarli ball yo'q: {points_redeemed} kerak, {customer['points']} bor"
            )

    # ---- qaytarishda loyalka ballari ham orqaga qaytariladi
    # Asl savdoda qo'shilgan ball yechib olinadi, yechilgan ball mijozga
    # qaytariladi. Qisman qaytarishda summa nisbati bo'yicha hisoblanadi.
    #
    # MUHIM (sabb): savdoda `points_redeemed` yuqoriga yaxlitlanadi
    # (ceil), bu yerda esa `round` ishlatilgani uchun simmetriya buzilardi —
    # masalan 3 balli mijoz qisman qaytarishda 108 ball "qo'shib" olardi.
    # Endi to'liq qaytarishda asl hujjatdagi qiymatlar OLIMOGA olinadi,
    # qisman qaytarishda esa mijozda mavjud ballar bilan CHEKLANADI.
    if kind in ("return", "exchange") and customer is not None \
            and orig["customer_id"] == customer["id"]:
        o_total = abs(int(orig["total"] or 0))
        if o_total:
            full = payable >= o_total - 1
            ratio = 1.0 if full else payable / o_total
            orig_redeemed = int(orig["points_redeemed"] or 0)   # savdoda yechilgan
            orig_earned = int(orig["points_earned"] or 0)       # savdoda qo'shilgan
            if full:
                back, take = orig_redeemed, orig_earned
            else:
                back = int(round(orig_redeemed * ratio))
                take = int(round(orig_earned * ratio))
            # Mijozga qaytariladigan ball — ko'pi bilan savdoda yechilgani;
            # undan ko'pini berish hisobni buzadi (xato: 3 ball -> 109 ball).
            points_earned = min(back, orig_redeemed)
            # Mijozdan olinadigan ball — ko'pi bilan uning HOZIRGI bali.
            points_redeemed = min(take, int(customer["points"] or 0))

    # ---- yaxlitlash (faqat naqd ortiqcha pul uchun)
    change = max(0, paid_total - (total + tip_total)) if kind == "sale" else 0
    cr = int(settings.get("cash_round") or 0)   # settings_map'da allaqachon tiyin
    if change and cr:
        change = round_cash(change, cr)

    number = next_number(conn, "sales", "number", "SO" if kind == "sale" else
                         ("QAY" if kind == "return" else "ALM"))
    cur = conn.execute(
        "INSERT INTO sales(number, kind, status, location_id, user_id, customer_id, shift_id, "
        "subtotal, discount_total, tax_total, tip, total, paid, change, cost_total, "
        "points_earned, points_redeemed, note, original_sale_id, external_id, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (number, kind, "completed", location_id, user["id"],
         customer["id"] if customer else None, shift_id,
         res["subtotal"], res["discount_total"], res["tax_total"], tip_total,
         sign * total, paid_total if kind == "sale" else payable, change,
         sign * res["cost_total"], points_earned, points_redeemed,
         payload.get("note") or "", payload.get("original_sale_id"),
         payload.get("external_id") or "", now()),
    )
    sale_id = cur.lastrowid

    for ln in res["lines"]:
        conn.execute(
            "INSERT INTO sale_items(sale_id, product_id, name, sku, qty, price, cost_price, "
            "tax_percent, discount, line_total, promo_id, note) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (sale_id, ln["product_id"], ln["name"], ln["sku"], ln["qty"], ln["price"],
             ln["cost_price"], ln["tax_percent"], ln["discount"], ln["net"], ln["promo_id"],
             ln["line_note"]),
        )
        if ln["product_id"] is None:
            continue
        prod = get_product(conn, ln["product_id"])
        if prod and prod["track_stock"] and not prod["is_service"]:
            delta = -ln["qty"] if kind == "sale" else ln["qty"]
            add_stock(conn, ln["product_id"], location_id, delta,
                      "sale" if kind == "sale" else "return", number, user["id"],
                      allow_negative=bool(settings.get("allow_negative_stock")))

    for method, amt, tip, ref in pay_rows:
        conn.execute(
            "INSERT INTO payments(sale_id, method, amount, tip, ref, shift_id, created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (sale_id, method, amt if kind == "sale" else -amt, tip, ref, shift_id, now()),
        )

    if customer is not None and (points_earned or points_redeemed):
        refunding = kind in ("return", "exchange")
        if points_redeemed:
            conn.execute("UPDATE customers SET points = points - ? WHERE id = ?",
                         (points_redeemed, customer["id"]))
            conn.execute(
                "INSERT INTO loyalty_transactions(customer_id, points, kind, sale_id, note, "
                "user_id, created_at) VALUES(?,?,?,?,?,?,?)",
                (customer["id"], -points_redeemed, "redeem", sale_id,
                 (f"{orig['number']} bo'yicha qaytarildi" if refunding
                  else f"{fmt_money(bonus_used)} so'mga ishlatildi"), user["id"], now()))
        if points_earned:
            conn.execute("UPDATE customers SET points = points + ? WHERE id = ?",
                         (points_earned, customer["id"]))
            conn.execute(
                "INSERT INTO loyalty_transactions(customer_id, points, kind, sale_id, note, "
                "user_id, created_at) VALUES(?,?,?,?,?,?,?)",
                (customer["id"], points_earned, "earn", sale_id,
                 (f"{orig['number']} yechilgan ballari qaytarildi" if refunding
                  else "Savdodan ball"), user["id"], now()))

    if kind == "sale" and customer is not None:
        conn.execute("UPDATE customers SET credit = credit WHERE id = ?", (customer["id"],))

    audit(conn, user["id"], f"sale.{kind}", "sale", sale_id,
          f"{number} / {fmt_money(abs(total))} so'm", ip)
    return receipt(conn, sale_id)


def receipt(conn: sqlite3.Connection, sale_id: int) -> dict:
    from pos.db import money_out
    s = one(conn, "SELECT * FROM sales WHERE id = ?", (sale_id,))
    if s is None:
        raise BizError("Savdo topilmadi")
    items = [dict(r) for r in q(conn, "SELECT * FROM sale_items WHERE sale_id = ? ORDER BY id",
                                (sale_id,))]
    for it in items:
        it["price"] = money_out(it["price"])
        it["discount"] = money_out(it["discount"])
        it["total"] = money_out(abs(it["line_total"]))
        it["qty"] = abs(it["qty"])
    pays = [dict(r) for r in q(conn, "SELECT * FROM payments WHERE sale_id = ? ORDER BY id",
                               (sale_id,))]
    for p in pays:
        p["amount"] = money_out(abs(p["amount"]))
        p["tip"] = money_out(p["tip"])
    user = one(conn, "SELECT id, name, login FROM users WHERE id = ?", (s["user_id"],))
    cust = one(conn, "SELECT * FROM customers WHERE id = ?", (s["customer_id"],)) \
        if s["customer_id"] else None
    loc = one(conn, "SELECT * FROM locations WHERE id = ?", (s["location_id"],))
    points_left = cust["points"] if cust else 0
    if s["points_redeemed"]:
        row = one(conn, "SELECT points FROM customers WHERE id = ?", (s["customer_id"],))
        points_left = (row["points"] if row else 0)
    return {
        "id": s["id"],
        "number": s["number"],
        "kind": s["kind"],
        "created_at": s["created_at"],
        "user": dict(user) if user else {},
        "customer": dict(cust) if cust else None,
        "location": dict(loc) if loc else {},
        "items": items,
        "payments": pays,
        "subtotal": money_out(abs(s["subtotal"])),
        "discount_total": money_out(abs(s["discount_total"])),
        "tax_total": money_out(abs(s["tax_total"])),
        "tip": money_out(s["tip"]),
        "total": money_out(abs(s["total"])),
        "paid": money_out(abs(s["paid"])),
        "change": money_out(s["change"]),
        "points_earned": s["points_earned"],
        "points_redeemed": s["points_redeemed"],
        "points_left": points_left,
        "note": s["note"],
        "original_sale_id": s["original_sale_id"],
    }


def sale_to_cart(conn: sqlite3.Connection, sale_id: int) -> dict:
    """Qaytarish/almashirish uchun asl savdoni savatcha ko'rinishida qaytaradi."""
    from pos.db import money_out
    s = one(conn, "SELECT * FROM sales WHERE id = ?", (sale_id,))
    if s is None:
        raise BizError("Savdo topilmadi")
    items = []
    for r in q(conn, "SELECT si.*, "
                     "(SELECT COALESCE(SUM(si2.qty),0) FROM sale_items si2 "
                     " JOIN sales s2 ON s2.id = si2.sale_id WHERE s2.original_sale_id = si.sale_id "
                     " AND si2.product_id = si.product_id) AS returned "
                     "FROM sale_items si WHERE si.sale_id = ? ORDER BY si.id", (sale_id,)):
        left = abs(r["qty"]) - abs(r["returned"])
        items.append({
            "product_id": r["product_id"], "name": r["name"], "sku": r["sku"],
            "qty": max(0.0, left), "orig_qty": abs(r["qty"]), "returned": abs(r["returned"]),
            "price": money_out(r["price"]), "cost_price": money_out(r["cost_price"]),
            "tax_percent": r["tax_percent"],
        })
    return {
        "id": s["id"], "number": s["number"], "created_at": s["created_at"],
        "customer_id": s["customer_id"], "total": money_out(abs(s["total"])),
        "kind": s["kind"], "items": items,
    }


def hold_sale(conn: sqlite3.Connection, user_id: int, location_id: int, name: str,
              payload: dict) -> int:
    cur = conn.execute(
        "INSERT INTO held_sales(name, user_id, location_id, payload, created_at) VALUES(?,?,?,?,?)",
        (name or "Savdo", user_id, location_id, json.dumps(payload, ensure_ascii=False), now()),
    )
    return cur.lastrowid


def list_held(conn: sqlite3.Connection, user_id: int | None, location_id: int) -> list[dict]:
    sql = ("SELECT id, name, user_id, location_id, payload, created_at FROM held_sales "
           "WHERE location_id = ?")
    args: list = [location_id]
    if user_id is not None:
        sql += " AND user_id = ?"
        args.append(user_id)
    sql += " ORDER BY id DESC"
    out = []
    for r in q(conn, sql, args):
        d = dict(r)
        try:
            p = json.loads(d["payload"])
            d["items_count"] = len(p.get("items") or [])
        except ValueError:
            d["items_count"] = 0
        d.pop("payload", None)
        u = one(conn, "SELECT name FROM users WHERE id = ?", (d["user_id"],))
        d["user_name"] = u["name"] if u else ""
        out.append(d)
    return out


def get_held(conn: sqlite3.Connection, held_id: int) -> dict:
    r = one(conn, "SELECT * FROM held_sales WHERE id = ?", (held_id,))
    if r is None:
        raise BizError("Pauza'dagi savdo topilmadi")
    d = dict(r)
    d["payload"] = json.loads(d["payload"])
    return d


def delete_held(conn: sqlite3.Connection, held_id: int) -> None:
    conn.execute("DELETE FROM held_sales WHERE id = ?", (held_id,))
