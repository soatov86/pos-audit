"""Umumiy servis yordamchilari: mahsulot, qoldiq, harakatlar."""
from __future__ import annotations

import sqlite3
from typing import Any

from pos.db import now, one, q, scalar


class BizError(Exception):
    """Foydalanuvchiga ko'rsatiladigan xato."""


def get_product(conn: sqlite3.Connection, pid: int) -> sqlite3.Row | None:
    return one(conn, "SELECT * FROM products WHERE id = ?", (pid,))


def find_product(conn: sqlite3.Connection, code: str) -> sqlite3.Row | None:
    """SKU, shttrix yoki ID bo'yicha qidirish (variant bo'lsa — variantni qaytaradi)."""
    code = (code or "").strip()
    if not code:
        return None
    row = one(conn, "SELECT * FROM products WHERE barcode = ? AND active = 1", (code,))
    if row:
        return row
    row = one(conn, "SELECT * FROM products WHERE sku = ? AND active = 1", (code,))
    if row:
        return row
    if code.isdigit():
        row = one(conn, "SELECT * FROM products WHERE id = ? AND active = 1", (int(code),))
        if row:
            return row
    return None


def stock_qty(conn: sqlite3.Connection, product_id: int, location_id: int) -> float:
    return scalar(
        conn,
        "SELECT qty FROM stock_levels WHERE product_id = ? AND location_id = ?",
        (product_id, location_id), 0.0,
    )


def stock_json(conn: sqlite3.Connection, product_ids: list[int]) -> dict[int, dict[str, float]]:
    out: dict[int, dict[str, float]] = {p: {} for p in product_ids}
    if not product_ids:
        return out
    marks = ",".join("?" * len(product_ids))
    for r in q(conn, f"SELECT product_id, location_id, qty FROM stock_levels "
                     f"WHERE product_id IN ({marks})", product_ids):
        out.setdefault(r["product_id"], {})[str(r["location_id"])] = r["qty"]
    return out


def add_stock(conn: sqlite3.Connection, product_id: int, location_id: int, qty: float,
              kind: str, ref: str = "", user_id: int | None = None,
              allow_negative: bool = False) -> float:
    """Qoldiqni o'zgartiradi va harakatni yozadi. Yangi qoldiqni qaytaradi."""
    prod = get_product(conn, product_id)
    if prod is None:
        raise BizError("Mahsulot topilmadi")
    if not prod["track_stock"] or prod["is_service"]:
        return 0.0
    cur = scalar(conn, "SELECT qty FROM stock_levels WHERE product_id = ? AND location_id = ?",
                 (product_id, location_id), 0.0)
    new = round(cur + qty, 3)
    if new < 0 and not allow_negative:
        raise BizError(
            f"«{prod['name']}» qoldig'i yetarli emas (mavjud: {cur:g}, talab: {abs(qty):g})"
        )
    conn.execute(
        "INSERT INTO stock_levels(product_id, location_id, qty) VALUES(?,?,?) "
        "ON CONFLICT(product_id, location_id) DO UPDATE SET qty = excluded.qty",
        (product_id, location_id, new),
    )
    conn.execute(
        "INSERT INTO stock_movements(product_id, location_id, qty, kind, ref, user_id, created_at) "
        "VALUES(?,?,?,?,?,?,?)",
        (product_id, location_id, round(qty, 3), kind, ref, user_id, now()),
    )
    return new


def set_stock(conn: sqlite3.Connection, product_id: int, location_id: int, qty: float,
              ref: str = "", user_id: int | None = None) -> float:
    cur = scalar(conn, "SELECT qty FROM stock_levels WHERE product_id = ? AND location_id = ?",
                 (product_id, location_id), 0.0)
    return add_stock(conn, product_id, location_id, round(qty - cur, 3), "count", ref, user_id,
                     allow_negative=True)


def product_payload(conn: sqlite3.Connection, rows: list[sqlite3.Row],
                    location_id: int | None = None) -> list[dict[str, Any]]:
    """Mahsulotlar ro'yxatini panelchaga JSON ko'rinishida tayyorlaydi."""
    from pos.db import money_out

    ids = [r["id"] for r in rows]
    stock = stock_json(conn, ids)
    out = []
    for r in rows:
        d = dict(r)
        d["price"] = money_out(r["price"])
        d["cost_price"] = money_out(r["cost_price"])
        st = stock.get(r["id"], {})
        d["stock"] = round(sum(st.values()), 3)
        d["stock_by_location"] = st
        if location_id is not None:
            d["stock_here"] = round(st.get(str(location_id), 0.0), 3)
        out.append(d)
    return out
