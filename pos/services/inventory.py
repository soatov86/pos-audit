"""Ombor: katalog, xarid buyurtmasi, qabul qilish, inventarizatsiya, ko'chirish."""
from __future__ import annotations

import sqlite3

from pos.db import (fmt_money, money, next_number, now, one, q, scalar, audit,
                    atomic)
from pos.services.common import BizError, add_stock, set_stock


# ------------------------------------------------------------------ katalog
@atomic
def save_product(conn: sqlite3.Connection, data: dict, user: sqlite3.Row, ip: str = "") -> int:
    name = (data.get("name") or "").strip()
    if not name:
        raise BizError("Mahsulot nomi bo'sh bo'lishi mumkin emas")
    sku = (data.get("sku") or "").strip()
    if not sku:
        sku = next_number(conn, "products", "sku", "ART", date_part=False)
    dup = one(conn, "SELECT id FROM products WHERE sku = ? AND id <> ?", (sku, data.get("id") or 0))
    if dup:
        raise BizError(f"«{sku}»-artikuli allaqachon mavjud")
    barcode = (data.get("barcode") or "").strip()
    if barcode:
        dup = one(conn, "SELECT id FROM products WHERE barcode = ? AND id <> ?",
                  (barcode, data.get("id") or 0))
        if dup:
            raise BizError(f"«{barcode}» shttrix allaqachon boshqa mahsulotga biriktirilgan")
    price = money(data.get("price"))
    cost = money(data.get("cost_price"))
    if price < 0 or cost < 0:
        raise BizError("Narx manfiy bo'lishi mumkin emas")
    is_service = 1 if data.get("is_service") else 0
    track = 0 if (is_service or not data.get("track_stock", True)) else 1
    fields = dict(
        sku=sku, barcode=barcode, name=name,
        category_id=data.get("category_id") or None,
        supplier_id=data.get("supplier_id") or None,
        unit=(data.get("unit") or "dona").strip(),
        cost_price=cost, price=price,
        tax_percent=float(data.get("tax_percent") if data.get("tax_percent") not in (None, "")
                          else 15),
        track_stock=track, min_stock=float(data.get("min_stock") or 0),
        active=1 if data.get("active", True) else 0, is_service=is_service,
        note=(data.get("note") or "").strip(),
    )
    if data.get("id"):
        pid = int(data["id"])
        if one(conn, "SELECT id FROM products WHERE id = ?", (pid,)) is None:
            raise BizError("Mahsulot topilmadi")
        cols = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(f"UPDATE products SET {cols}, updated_at = ? WHERE id = ?",
                     (*fields.values(), now(), pid))
        audit(conn, user["id"], "product.update", "product", pid, name, ip)
    else:
        keys = ", ".join(fields)
        marks = ", ".join("?" * len(fields))
        cur = conn.execute(
            f"INSERT INTO products({keys}, created_at) VALUES({marks}, ?)",
            (*fields.values(), now()))
        pid = cur.lastrowid
        audit(conn, user["id"], "product.create", "product", pid, name, ip)
    return pid


@atomic
def delete_product(conn: sqlite3.Connection, pid: int, user: sqlite3.Row, ip: str = "") -> None:
    prod = one(conn, "SELECT * FROM products WHERE id = ?", (pid,))
    if prod is None:
        raise BizError("Mahsulot topilmadi")
    used = scalar(conn, "SELECT COUNT(*) FROM sale_items WHERE product_id = ?", (pid,), 0)
    if used:
        conn.execute("UPDATE products SET active = 0, updated_at = ? WHERE id = ?", (now(), pid))
        audit(conn, user["id"], "product.archive", "product", pid, prod["name"], ip)
        return
    conn.execute("DELETE FROM products WHERE id = ?", (pid,))
    audit(conn, user["id"], "product.delete", "product", pid, prod["name"], ip)


@atomic
def adjust_stock(conn: sqlite3.Connection, product_id: int, location_id: int, qty: float,
                 kind: str, note: str, user: sqlite3.Row, ip: str = "") -> None:
    if kind not in ("manual", "writeoff", "receipt", "count"):
        raise BizError("Noma'lum harakat turi")
    add_stock(conn, product_id, location_id, float(qty), kind, note, user["id"],
              allow_negative=True)
    audit(conn, user["id"], f"stock.{kind}", "product", product_id,
          f"{qty:+g} dona. {note}", ip)


# ------------------------------------------------------------------ xarid buyurtmasi
@atomic
def save_po(conn: sqlite3.Connection, data: dict, user: sqlite3.Row, ip: str = "") -> int:
    lines = data.get("lines") or []
    if not data.get("id") and not lines:
        raise BizError("Buyurtmaga kamida bitta mahsulot qo'shing")
    if data.get("id"):
        po = one(conn, "SELECT * FROM purchase_orders WHERE id = ?", (data["id"],))
        if po is None:
            raise BizError("Buyurtma topilmadi")
        if po["status"] == "received":
            raise BizError("Qabul qilingan buyurtmani o'zgartirib bo'lmaydi")
        po_id = int(data["id"])
        conn.execute(
            "UPDATE purchase_orders SET supplier_id = ?, location_id = ?, expected_at = ?, "
            "note = ? WHERE id = ?",
            (data.get("supplier_id") or None, data.get("location_id") or po["location_id"],
             data.get("expected_at") or None, data.get("note") or "", po_id))
        conn.execute("DELETE FROM po_lines WHERE po_id = ?", (po_id,))
    else:
        number = next_number(conn, "purchase_orders", "number", "XAR")
        cur = conn.execute(
            "INSERT INTO purchase_orders(number, supplier_id, location_id, status, expected_at, "
            "note, created_by, created_at) VALUES(?,?,?,?,?,?,?,?)",
            (number, data.get("supplier_id") or None, data.get("location_id"), "draft",
             data.get("expected_at") or None, data.get("note") or "", user["id"], now()))
        po_id = cur.lastrowid
    for ln in lines:
        pid = int(ln["product_id"])
        qty = float(ln.get("qty") or 0)
        if qty <= 0:
            raise BizError("Miqdor 0 dan katta bo'lishi kerak")
        conn.execute(
            "INSERT INTO po_lines(po_id, product_id, qty, unit_cost) VALUES(?,?,?,?)",
            (po_id, pid, qty, money(ln.get("unit_cost"))))
    audit(conn, user["id"], "po.save", "purchase_order", po_id, f"{len(lines)} qator", ip)
    return po_id


@atomic
def po_status(conn: sqlite3.Connection, po_id: int, status: str, user: sqlite3.Row,
              ip: str = "") -> None:
    if status not in ("draft", "sent", "received", "cancelled"):
        raise BizError("Noma'lum holat")
    po = one(conn, "SELECT * FROM purchase_orders WHERE id = ?", (po_id,))
    if po is None:
        raise BizError("Buyurtma topilmadi")
    if status == "received":
        raise BizError("Qabul qilish «qabul qilish» amali orqali bajariladi")
    conn.execute("UPDATE purchase_orders SET status = ? WHERE id = ?", (status, po_id))
    audit(conn, user["id"], f"po.{status}", "purchase_order", po_id, po["number"], ip)


@atomic
def receive_po(conn: sqlite3.Connection, po_id: int, received: dict, user: sqlite3.Row,
               settings: dict, ip: str = "") -> dict:
    """received: {po_line_id: qty}. Qoldiqni oshiradi va tannarxni yangilaydi."""
    po = one(conn, "SELECT * FROM purchase_orders WHERE id = ?", (po_id,))
    if po is None:
        raise BizError("Buyurtma topilmadi")
    if po["status"] == "cancelled":
        raise BizError("Bekor qilingan buyurtmani qabul qilib bo'lmaydi")
    lines = q(conn, "SELECT * FROM po_lines WHERE po_id = ?", (po_id,))
    if not lines:
        raise BizError("Buyurtma bo'sh")
    done = 0
    for ln in lines:
        qty = float(received.get(str(ln["id"])) or received.get(ln["id"]) or 0)
        if qty <= 0:
            continue
        left = float(ln["qty"]) - float(ln["received_qty"])
        if left <= 1e-9:
            # Bu qator allaqachon to'liq qabul qilingan — yana qo'shsa
            # received_qty buyurtmadan ortib ketardi.
            continue
        qty = min(qty, left)
        add_stock(conn, ln["product_id"], po["location_id"], qty, "po", po["number"],
                  user["id"], allow_negative=True)
        conn.execute("UPDATE po_lines SET received_qty = received_qty + ? WHERE id = ?",
                     (qty, ln["id"]))
        if ln["unit_cost"]:
            conn.execute("UPDATE products SET cost_price = ?, updated_at = ? WHERE id = ?",
                         (int(ln["unit_cost"]), now(), ln["product_id"]))
        done += 1
    left_all = scalar(conn, "SELECT COALESCE(SUM(qty - received_qty), 0) FROM po_lines "
                             "WHERE po_id = ?", (po_id,), 0.0)
    status = "received" if left_all <= 1e-9 else "partial"
    conn.execute("UPDATE purchase_orders SET status = ?, received_at = ? WHERE id = ?",
                 (status, now(), po_id))
    audit(conn, user["id"], "po.receive", "purchase_order", po_id,
          f"{done} pozitsiya qabul qilindi", ip)
    return {"status": status, "positions": done}


# ------------------------------------------------------------------ inventarizatsiya
@atomic
def save_count(conn: sqlite3.Connection, data: dict, user: sqlite3.Row, ip: str = "") -> int:
    location_id = data.get("location_id")
    if data.get("id"):
        cnt = one(conn, "SELECT * FROM stock_counts WHERE id = ?", (data["id"],))
        if cnt is None:
            raise BizError("Inventarizatsiya topilmadi")
        if cnt["status"] == "posted":
            raise BizError("Yopilgan inventarizatsiyani o'zgartirib bo'lmaydi")
        count_id = int(data["id"])
        conn.execute("UPDATE stock_counts SET note = ? WHERE id = ?",
                     (data.get("note") or "", count_id))
    else:
        number = next_number(conn, "stock_counts", "number", "INV")
        cur = conn.execute(
            "INSERT INTO stock_counts(number, location_id, category_id, status, note, user_id, "
            "created_at) VALUES(?,?,?,?,?,?,?)",
            (number, location_id, data.get("category_id") or None, "draft",
             data.get("note") or "", user["id"], now()))
        count_id = cur.lastrowid
        sql = ("SELECT id FROM products WHERE active = 1 AND track_stock = 1 AND is_service = 0")
        args: list = []
        if data.get("category_id"):
            sql += (" AND category_id IN (SELECT id FROM categories WHERE id = ? OR parent_id = ?)")
            args = [data["category_id"], data["category_id"]]
        pids = [r["id"] for r in q(conn, sql + " ORDER BY name", args)]
        for pid in pids:
            sys_qty = scalar(conn, "SELECT qty FROM stock_levels WHERE product_id = ? AND "
                                   "location_id = ?", (pid, location_id), 0.0)
            conn.execute("INSERT INTO stock_count_lines(count_id, product_id, system_qty) "
                         "VALUES(?,?,?)", (count_id, pid, sys_qty))
    for ln in (data.get("lines") or []):
        conn.execute("UPDATE stock_count_lines SET counted_qty = ? WHERE count_id = ? AND id = ?",
                     (float(ln["counted_qty"]) if ln.get("counted_qty") not in (None, "") else None,
                      count_id, int(ln["id"])))
    audit(conn, user["id"], "count.save", "stock_count", count_id, "", ip)
    return count_id


@atomic
def post_count(conn: sqlite3.Connection, count_id: int, user: sqlite3.Row,
               location_id: int, ip: str = "") -> dict:
    cnt = one(conn, "SELECT * FROM stock_counts WHERE id = ?", (count_id,))
    if cnt is None:
        raise BizError("Inventarizatsiya topilmadi")
    if cnt["status"] == "posted":
        raise BizError("Allaqachon yopilgan")
    lines = q(conn, "SELECT * FROM stock_count_lines WHERE count_id = ? AND counted_qty IS NOT NULL",
              (count_id,))
    changed = 0
    diff_sum = 0.0
    for ln in lines:
        diff = round(float(ln["counted_qty"]) - float(ln["system_qty"]), 3)
        if abs(diff) < 1e-9:
            continue
        set_stock(conn, ln["product_id"], cnt["location_id"], float(ln["counted_qty"]),
                  cnt["number"], user["id"])
        changed += 1
        diff_sum += diff
    conn.execute("UPDATE stock_counts SET status = 'posted' WHERE id = ?", (count_id,))
    audit(conn, user["id"], "count.post", "stock_count", count_id,
          f"{changed} pozitsiya tuzatildi (farq {diff_sum:g})", ip)
    return {"changed": changed, "diff": round(diff_sum, 3)}


# ------------------------------------------------------------------ ko'chirish
@atomic
def save_transfer(conn: sqlite3.Connection, data: dict, user: sqlite3.Row, ip: str = "") -> int:
    frm, to = data.get("from_id"), data.get("to_id")
    if not frm or not to or int(frm) == int(to):
        raise BizError("Qayerdan va qayerga papkalari farq qilishi kerak")
    lines = [ln for ln in (data.get("lines") or []) if float(ln.get("qty") or 0) > 0]
    if not lines:
        raise BizError("Kamida bitta mahsulot kiriting")
    number = next_number(conn, "transfers", "number", "KOCH")
    cur = conn.execute(
        "INSERT INTO transfers(number, from_id, to_id, status, note, user_id, created_at) "
        "VALUES(?,?,?,?,?,?,?)",
        (number, frm, to, "draft", data.get("note") or "", user["id"], now()))
    tr_id = cur.lastrowid
    for ln in lines:
        conn.execute("INSERT INTO transfer_lines(transfer_id, product_id, qty) VALUES(?,?,?)",
                     (tr_id, int(ln["product_id"]), float(ln["qty"])))
    audit(conn, user["id"], "transfer.create", "transfer", tr_id, number, ip)
    return tr_id


@atomic
def send_transfer(conn: sqlite3.Connection, tr_id: int, user: sqlite3.Row, settings: dict,
                  ip: str = "") -> None:
    tr = one(conn, "SELECT * FROM transfers WHERE id = ?", (tr_id,))
    if tr is None:
        raise BizError("Ko'chirish topilmadi")
    if tr["status"] != "draft":
        raise BizError("Ko'chirish allaqachon yuborilgan")
    for ln in q(conn, "SELECT * FROM transfer_lines WHERE transfer_id = ?", (tr_id,)):
        add_stock(conn, ln["product_id"], tr["from_id"], -float(ln["qty"]), "transfer_out",
                  tr["number"], user["id"],
                  allow_negative=bool(settings.get("allow_negative_stock")))
    conn.execute("UPDATE transfers SET status = 'sent', sent_at = ? WHERE id = ?", (now(), tr_id))
    audit(conn, user["id"], "transfer.send", "transfer", tr_id, tr["number"], ip)


@atomic
def receive_transfer(conn: sqlite3.Connection, tr_id: int, user: sqlite3.Row,
                     ip: str = "") -> None:
    tr = one(conn, "SELECT * FROM transfers WHERE id = ?", (tr_id,))
    if tr is None:
        raise BizError("Ko'chirish topilmadi")
    if tr["status"] != "sent":
        raise BizError("Faqat yuborilgan ko'chirishni qabul qilish mumkin")
    for ln in q(conn, "SELECT * FROM transfer_lines WHERE transfer_id = ?", (tr_id,)):
        add_stock(conn, ln["product_id"], tr["to_id"], float(ln["qty"]), "transfer_in",
                  tr["number"], user["id"], allow_negative=True)
    conn.execute("UPDATE transfers SET status = 'received' WHERE id = ?", (tr_id,))
    audit(conn, user["id"], "transfer.receive", "transfer", tr_id, tr["number"], ip)


def low_stock(conn: sqlite3.Connection, location_id: int | None = None,
              limit: int = 50) -> list[dict]:
    sql = ("SELECT p.id, p.sku, p.name, p.unit, p.min_stock, p.price, p.cost_price, "
           "COALESCE(SUM(sl.qty), 0) AS qty "
           "FROM products p LEFT JOIN stock_levels sl ON sl.product_id = p.id "
           "WHERE p.active = 1 AND p.track_stock = 1 AND p.is_service = 0 ")
    args: list = []
    if location_id:
        sql += " AND (sl.location_id = ? OR sl.location_id IS NULL)"
        args.append(location_id)
    sql += " GROUP BY p.id HAVING qty <= p.min_stock ORDER BY (qty - p.min_stock) ASC LIMIT ?"
    args.append(limit)
    out = []
    for r in q(conn, sql, args):
        d = dict(r)
        d["qty"] = round(d["qty"], 3)
        out.append(d)
    return out
