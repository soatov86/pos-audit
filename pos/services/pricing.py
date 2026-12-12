"""Narx, chegirma, aksiyalar (promotions) va soliq hisobi.

Barcha pul qiymatlari BUTUN tiyin (0.001 so'm) da hisoblanadi — kasr xatolari yo'q.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime

from pos.db import fmt_money, money


def active_promotions(conn: sqlite3.Connection, when: str | None = None) -> list[sqlite3.Row]:
    when = when or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return conn.execute(
        "SELECT * FROM promotions WHERE active = 1 "
        "AND (start_at IS NULL OR start_at <= ?) "
        "AND (end_at IS NULL OR end_at >= ?) "
        "ORDER BY priority ASC, id ASC",
        (when, when),
    ).fetchall()


def _split_amount(amount: int, bases: list[int]) -> list[int]:
    """Summani asoslari (bases) bo'yicha proporsional bo'laklarga ajratadi.

    Har bo'lak alohida `round` qilinsa, bo'laklar yig'indisi `amount` ga teng
    bo'lmasligi mumkin (masalan 2 ta teng bo'lakka 2 000 bo'linmasa, 1 000.5
    quyiga yaxlitlanib 1 tiyin yo'qolardi). Shuning uchun "katta qoldiq"
    usuli ishlatiladi: avval pastki butun qism olinadi, qolgan tiyinlar
    kasr qismi kattaligidan kamayish tartibida beriladi. Natijada bo'laklar
    yig'indisi ANIQ `amount` ga teng va hech bir bo'lak aslidan oshmaydi.
    """
    total_base = sum(bases)
    n = len(bases)
    if amount <= 0 or total_base <= 0:
        return [0] * n
    if n == 1:
        return [min(amount, bases[0])]
    floors: list[int] = []
    rems: list[tuple[float, int]] = []
    for i, b in enumerate(bases):
        exact = amount * b / total_base
        fl = int(exact)
        floors.append(min(fl, b))
        rems.append((exact - fl, i))
    left = amount - sum(floors)
    # Qolgan tiyinlar avval kasr qismi katta bo'lgan, hali to'lmagan bo'laklarga
    for _, i in sorted(rems, key=lambda x: (-x[0], x[1])):
        if left <= 0:
            break
        if floors[i] < bases[i]:
            floors[i] += 1
            left -= 1
    while left > 0:
        room = [i for i in range(n) if floors[i] < bases[i]]
        if not room:
            break
        i = max(room, key=lambda k: bases[k] - floors[k])
        floors[i] += 1
        left -= 1
    return floors


def _distribute_discount(lines: list[dict], off: int) -> None:
    """`off` summani qatorlarning qolgan summasi bo'yicha taqsimlaydi.

    Taqsimot yig'indisi `off` ga teng bo'lishi SHART — aks holda qatorlar
    yig'indisi Jami summadan 1 tiyinga farq qilardi.
    """
    if off <= 0 or not lines:
        return
    bases = [ln["gross"] - ln["discount"] for ln in lines]
    for ln, share in zip(lines, _split_amount(off, bases)):
        ln["discount"] += share


def _promo_applies(promo: sqlite3.Row, item: dict, cat_map: dict[int, int | None]) -> bool:
    if promo["product_id"]:
        return item.get("product_id") == promo["product_id"]
    if promo["category_id"]:
        root = cat_map.get(item.get("product_id") or 0)
        return root == promo["category_id"]
    return True


def compute_cart(conn: sqlite3.Connection, items: list[dict], settings: dict,
                 customer: sqlite3.Row | None = None,
                 manual_discount_total: int = 0,
                 use_promotions: bool = True,
                 user_discount_percent: float = 0.0) -> dict:
    """Savatchani hisoblaydi.

    items: [{"product_id":int, "name":str, "qty":float, "price":float (so'm),
             "cost_price":float, "tax_percent":float|None, "discount":float (so'm),
             "line_note":str}]
    Qaytaradi: {"lines": [...], "subtotal":int, "discount_total":int, "tax_total":int,
                "total":int, "cost_total":int, "promotions":[...]}
    """
    tax_default = float(settings.get("tax_percent") or 0)
    tax_included = bool(settings.get("tax_included"))
    promos = active_promotions(conn) if use_promotions else []
    cat_map: dict[int, int | None] = {}
    for r in conn.execute("SELECT p.id AS pid, p.category_id AS cid, c.parent_id AS parent "
                          "FROM products p LEFT JOIN categories c ON c.id = p.category_id"):
        cid = r["cid"]
        if cid and r["parent"]:
            cid = r["parent"]
        cat_map[r["pid"]] = cid

    lines: list[dict] = []
    subtotal = 0          # chegirmagacha, soliqli to'liq summa (miqdor x narx)
    for raw in items:
        qty = float(raw.get("qty") or 0)
        if qty <= 0:
            continue
        unit = money(raw.get("price"))
        gross = int(round(unit * qty))
        line_manual = money(raw.get("discount"))
        line_manual = max(0, min(line_manual, gross))
        subtotal += gross
        lines.append({
            "product_id": raw.get("product_id"),
            "name": raw.get("name") or "",
            "sku": raw.get("sku") or "",
            "qty": qty,
            "price": unit,
            "cost_price": money(raw.get("cost_price")),
            "tax_percent": float(raw["tax_percent"]) if raw.get("tax_percent") not in (None, "")
            else tax_default,
            "discount": line_manual,
            "gross": gross,
            "line_note": raw.get("line_note") or "",
            "promo_id": None,
            "promo_label": "",
        })

    promo_log: list[dict] = []
    promo_total = 0
    if promos and lines:
        for promo in promos:
            hit = [ln for ln in lines if _promo_applies(promo, ln, cat_map)]
            if not hit:
                continue
            base = sum(ln["gross"] - ln["discount"] for ln in hit)
            qty_hit = sum(ln["qty"] for ln in hit)
            if promo["min_amount"] and base < promo["min_amount"]:
                continue
            if promo["min_qty"] and qty_hit < promo["min_qty"]:
                continue
            kind = promo["kind"]
            if kind == "percent":
                off = int(round(base * float(promo["value"]) / 100.0))
                label = f"{promo['name']} (−{promo['value']:g}%)"
            elif kind == "amount":
                off = min(int(promo["value"]), base)
                label = f"{promo['name']} (−{fmt_money(promo['value'])})"
            elif kind == "bogo":
                free_units = 0.0
                min_q = float(promo["min_qty"] or 3)
                free_qty = float(promo["free_qty"] or 1)
                if min_q > 0:
                    free_units = min(int(qty_hit // min_q) * free_qty, qty_hit)
                cheapest = min(hit, key=lambda ln: ln["price"])
                off = int(round(cheapest["price"] * free_units))
                off = min(off, base)
                label = f"{promo['name']} (3+1)"
            else:  # 'fixed_price' kabi hozircha ishlatilmaydi
                off = 0
                label = promo["name"]
            off = max(0, min(off, base))
            if off <= 0:
                continue
            # chegirmani qatorlar bo'yicha proporsional taqsimlaymiz
            _distribute_discount(hit, off)
            for ln in hit:
                ln["promo_id"] = promo["id"]
                ln["promo_label"] = label
            promo_total += off
            promo_log.append({"id": promo["id"], "name": promo["name"], "amount": off})
            if not promo["stackable"]:
                break

    # mijoz va operatorning qo'ldan qo'yiladigan chegirmasi (umumiy foiz)
    extra_pct = 0.0
    if customer is not None:
        extra_pct += float(customer["discount_percent"] or 0)
    if user_discount_percent:
        extra_pct += float(user_discount_percent)
    extra_off = 0
    if extra_pct > 0:
        base = sum(ln["gross"] - ln["discount"] for ln in lines)
        extra_off = int(round(base * min(extra_pct, 100.0) / 100.0))
        if extra_off > 0:
            # Chegirma nomi brauzer lug'atidan (3 tilda): serverda tarjima
            # bazasi yo'q, shuning uchun kodli belgi yuboriladi, JS tarjima qiladi.
            pct_txt = f"{min(extra_pct, 100):g}%"
            _distribute_discount(lines, extra_off)
            for ln in lines:
                if not ln["promo_label"]:
                    ln["promo_label"] = f"@discount_pct|{pct_txt}"
            promo_log.append({"id": None, "name": f"@discount_pct|{pct_txt}",
                              "amount": extra_off})

    if manual_discount_total:
        base = sum(ln["gross"] - ln["discount"] for ln in lines)
        off = max(0, min(int(manual_discount_total), base))
        if off:
            _distribute_discount(lines, off)
            promo_log.append({"id": None, "name": "@manual_discount", "amount": off})

    net_total = 0
    tax_total = 0
    cost_total = 0
    discount_total = 0
    for ln in lines:
        net = ln["gross"] - ln["discount"]
        tp = ln["tax_percent"]
        base, tax = _tax_split(net, tp, tax_included)
        ln["line_total"] = net if tax_included else base
        ln["tax"] = tax
        ln["net"] = net
        net_total += net
        tax_total += tax
        cost_total += int(round(ln["cost_price"] * ln["qty"]))
        discount_total += ln["discount"]

    total = net_total if tax_included else net_total + tax_total
    return {
        "lines": lines,
        "subtotal": subtotal,
        "discount_total": discount_total,
        "tax_total": tax_total,
        "total": total,
        "cost_total": cost_total,
        "promotions": promo_log,
    }


def _tax_split(net: int, tp: float, tax_included: bool) -> tuple[int, int]:
    """(soliq bazasi, soliq) — net summadan.

    `tp` -100 yoki undan kichik bo'lsa maxraj nolga aylanadi (ZeroDivisionError),
    shuning uchun foiz [-100, 1000] oralig'iga qisqartiriladi.
    """
    tp = max(-99.99, min(1000.0, float(tp or 0)))
    if tax_included:
        base = int(round(net / (1 + tp / 100.0)))
        return base, net - base
    return net, int(round(net * tp / 100.0))


def finalize(lines: list[dict], subtotal: int, settings: dict,
             promo_log: list[dict] | None = None) -> dict:
    """Qatorlar yig'indisini qaytadan hisoblaydi.

    Qatorlarning `discount` maydoni tashqaridan o'zgartirilganda (masalan,
    qaytarishda asl savdodagi haqiqiy summaga moslanganda) shu funksiya chaqiriladi,
    aks holda `total` eski chegirmalar bilan qoladi.
    """
    tax_included = bool(settings.get("tax_included"))
    net_total = tax_total = cost_total = discount_total = 0
    for ln in lines:
        net = ln["gross"] - ln["discount"]
        base, tax = _tax_split(net, ln["tax_percent"], tax_included)
        ln["line_total"] = net if tax_included else base
        ln["tax"] = tax
        ln["net"] = net
        net_total += net
        tax_total += tax
        cost_total += int(round(ln["cost_price"] * ln["qty"]))
        discount_total += ln["discount"]
    return {
        "lines": lines,
        "subtotal": subtotal,
        "discount_total": discount_total,
        "tax_total": tax_total,
        "total": net_total if tax_included else net_total + tax_total,
        "cost_total": cost_total,
        "promotions": promo_log or [],
    }


def round_cash(amount: int, step: int) -> int:
    """Naqd to'lovni yaxlitlash (tiyin). step=0 — yaxlitlanmaydi."""
    if not step or step <= 0:
        return amount
    return int(round(amount / step) * step)
