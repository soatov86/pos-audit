"""Hisobotlar va dashboard."""
from __future__ import annotations

import sqlite3

from pos.db import money_out, one, q, scalar

DAY = "date(created_at)"


def _scope(location_id: int | None, sql: str, args: list, col: str = "location_id") -> str:
    if location_id:
        sql += f" AND {col} = ?"
        args.append(location_id)
    return sql


def kpis(conn: sqlite3.Connection, d1: str, d2: str, location_id: int | None = None) -> dict:
    args: list = [d1, d2 + " 23:59:59"]
    where = "WHERE kind IN ('sale','return') AND created_at >= ? AND created_at <= ?"
    where = _scope(location_id, where, args, "location_id")
    # `discount_total` va `tax_total` qaytarish (return) hujjatlarida ham MUSBAT
    # yoziladi (`sales.finalize`), `total`/`cost_total` esa manfiy. Shuning uchun
    # ularni return uchun ayirish kerak — aks holda qaytarish bor bo'lsa chegirma
    # va soliq ikki barobar ko'rsatiladi.
    row = one(conn, f"""
        SELECT COUNT(*) AS cnt,
               COALESCE(SUM(total),0) AS revenue,
               COALESCE(SUM(CASE WHEN kind='return' THEN -discount_total
                                 ELSE discount_total END),0) AS discounts,
               COALESCE(SUM(CASE WHEN kind='return' THEN -tax_total
                                 ELSE tax_total END),0) AS taxes,
               COALESCE(SUM(CASE WHEN kind='sale' THEN total ELSE 0 END),0) AS sales_revenue,
               COALESCE(SUM(cost_total),0) AS cost,
               COALESCE(SUM(CASE WHEN kind='return' THEN 1 ELSE 0 END),0) AS rets,
               COALESCE(SUM(CASE WHEN kind='sale' THEN 1 ELSE 0 END),0) AS sales_cnt
        FROM sales {where}""", args)
    revenue = row["revenue"]
    cost = row["cost"]
    # O'rtacha chek faqat SAVDOLAR bo'yicha: returnlar soni maxrajga tushsa
    # ko'rsatkich sun'iy pasayadi.
    cnt = row["sales_cnt"] or 1
    cust = scalar(conn, f"SELECT COUNT(DISTINCT customer_id) FROM sales {where} "
                        f"AND customer_id IS NOT NULL", args, 0)
    # Ombor qiymati ham tanlangan joy (location) bo'yicha hisoblansin —
    # avval u filtrsiz edi va bitta do'konga butun tarmoq qiymati chiqardi.
    stock_args: list = []
    stock_sql = ("SELECT COALESCE(SUM(sl.qty * p.cost_price),0) FROM stock_levels sl "
                 "JOIN products p ON p.id = sl.product_id WHERE p.active = 1")
    if location_id:
        stock_sql += " AND sl.location_id = ?"
        stock_args.append(location_id)
    stock_value = scalar(conn, stock_sql, tuple(stock_args), 0)
    return {
        "revenue": money_out(revenue),
        "orders": row["cnt"],
        "avg_check": money_out(int(row["sales_revenue"] // cnt)),
        "gross_profit": money_out(revenue - cost),
        "margin": round((revenue - cost) / revenue * 100, 1) if revenue else 0.0,
        "discounts": money_out(row["discounts"]),
        "taxes": money_out(row["taxes"]),
        "returns": row["rets"],
        "customers": cust,
        "stock_value": money_out(stock_value),
    }


def sales_by_day(conn: sqlite3.Connection, d1: str, d2: str,
                 location_id: int | None = None) -> list[dict]:
    args: list = [d1, d2 + " 23:59:59"]
    sql = ("SELECT date(created_at) AS d, COALESCE(SUM(total),0) AS revenue, COUNT(*) AS orders "
           "FROM sales WHERE kind IN ('sale','return') AND created_at >= ? AND created_at <= ?")
    sql = _scope(location_id, sql, args)
    sql += " GROUP BY d ORDER BY d"
    return [{"date": r["d"], "revenue": money_out(r["revenue"]), "orders": r["orders"]}
            for r in q(conn, sql, args)]


def sales_by_hour(conn: sqlite3.Connection, d1: str, d2: str,
                  location_id: int | None = None) -> list[dict]:
    args: list = [d1, d2 + " 23:59:59"]
    sql = ("SELECT substr(created_at, 12, 2) AS h, COALESCE(SUM(total),0) AS revenue, "
           "COUNT(*) AS orders FROM sales WHERE kind IN ('sale','return') "
           "AND created_at >= ? AND created_at <= ?")
    sql = _scope(location_id, sql, args)
    sql += " GROUP BY h ORDER BY h"
    return [{"hour": f"{r['h']}:00", "revenue": money_out(r["revenue"]), "orders": r["orders"]}
            for r in q(conn, sql, args)]


def top_products(conn: sqlite3.Connection, d1: str, d2: str, limit: int = 10,
                 location_id: int | None = None) -> list[dict]:
    args: list = [d1, d2 + " 23:59:59"]
    # `sale_items.qty` returnlarda ham musbat saqlanadi (manfiy faqat qoldiq
    # harakatida), shuning uchun `abs()` emas — return miqdori AYIRILADI.
    sql = ("SELECT si.product_id, si.name, "
           "SUM(CASE WHEN s.kind='sale' THEN si.qty ELSE -si.qty END) AS qty, "
           "SUM(CASE WHEN s.kind='sale' THEN si.line_total ELSE -si.line_total END) AS revenue "
           "FROM sale_items si JOIN sales s ON s.id = si.sale_id "
           "WHERE s.kind IN ('sale','return') AND s.created_at >= ? AND s.created_at <= ?")
    sql = _scope(location_id, sql, args, "s.location_id")
    sql += " GROUP BY si.product_id, si.name ORDER BY revenue DESC LIMIT ?"
    args.append(limit)
    return [{"name": r["name"], "qty": round(r["qty"], 3), "revenue": money_out(r["revenue"])}
            for r in q(conn, sql, args)]


def by_category(conn: sqlite3.Connection, d1: str, d2: str,
                location_id: int | None = None) -> list[dict]:
    args: list = [d1, d2 + " 23:59:59"]
    # Alias "cat_name": sale_items jadvalida ham name ustuni bor, shuning uchun
    # GROUP BY name SQLite'da "ambiguous column name" beradi.
    sql = ("SELECT COALESCE(c.name, 'Kategoriyasiz') AS cat_name, "
           "SUM(CASE WHEN s.kind='sale' THEN si.line_total ELSE -si.line_total END) AS revenue, "
           "SUM(CASE WHEN s.kind='sale' THEN si.qty ELSE -si.qty END) AS qty "
           "FROM sale_items si JOIN sales s ON s.id = si.sale_id "
           "LEFT JOIN products p ON p.id = si.product_id "
           "LEFT JOIN categories c ON c.id = COALESCE(p.category_id, 0) "
           "WHERE s.kind IN ('sale','return') AND s.created_at >= ? AND s.created_at <= ?")
    sql = _scope(location_id, sql, args, "s.location_id")
    sql += " GROUP BY cat_name ORDER BY revenue DESC"
    return [{"name": r["cat_name"], "qty": round(r["qty"], 3), "revenue": money_out(r["revenue"])}
            for r in q(conn, sql, args)]


def by_payment(conn: sqlite3.Connection, d1: str, d2: str,
               location_id: int | None = None) -> list[dict]:
    args: list = [d1, d2 + " 23:59:59"]
    # `payments.amount` returnlarda manfiy yoziladi, `tip` esa ishorasiz
    # qoladi — qaytarish uchun ayirib hisoblanadi.
    sql = ("SELECT p.method, SUM(p.amount) AS amount, "
           "SUM(CASE WHEN s.kind='return' THEN -p.tip ELSE p.tip END) AS tip FROM payments p "
           "JOIN sales s ON s.id = p.sale_id "
           "WHERE s.kind IN ('sale','return') AND s.created_at >= ? AND s.created_at <= ?")
    sql = _scope(location_id, sql, args, "s.location_id")
    sql += " GROUP BY p.method ORDER BY amount DESC"
    return [{"method": r["method"], "amount": money_out(r["amount"]), "tip": money_out(r["tip"])}
            for r in q(conn, sql, args)]


def by_user(conn: sqlite3.Connection, d1: str, d2: str,
            location_id: int | None = None) -> list[dict]:
    args: list = [d1, d2 + " 23:59:59"]
    sql = ("SELECT u.name, COUNT(s.id) AS orders, COALESCE(SUM(s.total),0) AS revenue, "
           "COALESCE(SUM(CASE WHEN s.kind='return' THEN -s.discount_total "
           "ELSE s.discount_total END),0) AS discounts, "
           "COALESCE(SUM(s.total - s.cost_total),0) AS profit "
           "FROM sales s JOIN users u ON u.id = s.user_id "
           "WHERE s.kind IN ('sale','return') AND s.created_at >= ? AND s.created_at <= ?")
    sql = _scope(location_id, sql, args, "s.location_id")
    sql += " GROUP BY u.id, u.name ORDER BY revenue DESC"
    out = []
    for r in q(conn, sql, args):
        out.append({"name": r["name"], "orders": r["orders"],
                    "revenue": money_out(r["revenue"]), "discounts": money_out(r["discounts"]),
                    "profit": money_out(r["profit"])})
    return out


def by_location(conn: sqlite3.Connection, d1: str, d2: str) -> list[dict]:
    args: list = [d1, d2 + " 23:59:59"]
    return [{"name": r["name"], "orders": r["orders"], "revenue": money_out(r["revenue"])}
            for r in q(conn,
                       "SELECT l.name, COUNT(s.id) AS orders, COALESCE(SUM(s.total),0) AS revenue "
                       "FROM sales s JOIN locations l ON l.id = s.location_id "
                       "WHERE s.kind IN ('sale','return') AND s.created_at >= ? AND s.created_at <= ?"
                       " GROUP BY l.id ORDER BY revenue DESC", args)]


def stock_report(conn: sqlite3.Connection, location_id: int | None = None,
                 limit: int = 500) -> list[dict]:
    args: list = []
    sql = ("SELECT p.id, p.sku, p.name, p.unit, p.min_stock, p.price, p.cost_price, "
           "COALESCE(SUM(sl.qty),0) AS qty, "
           "COALESCE(SUM(sl.qty),0) * p.cost_price AS stock_cost, "
           "COALESCE(SUM(sl.qty),0) * p.price AS stock_sale "
           "FROM products p LEFT JOIN stock_levels sl ON sl.product_id = p.id "
           "WHERE p.active = 1 AND p.track_stock = 1 AND p.is_service = 0")
    if location_id:
        sql += " AND (sl.location_id = ? OR sl.location_id IS NULL)"
        args.append(location_id)
    sql += " GROUP BY p.id ORDER BY stock_cost DESC LIMIT ?"
    args.append(limit)
    out = []
    for r in q(conn, sql, args):
        out.append({"sku": r["sku"], "name": r["name"], "unit": r["unit"],
                    "qty": round(r["qty"], 3), "min_stock": r["min_stock"],
                    "price": money_out(r["price"]), "cost_price": money_out(r["cost_price"]),
                    "stock_cost": money_out(r["stock_cost"]),
                    "stock_sale": money_out(r["stock_sale"])})
    return out


def movement_report(conn: sqlite3.Connection, d1: str, d2: str,
                    location_id: int | None = None, limit: int = 500) -> list[dict]:
    args: list = [d1, d2 + " 23:59:59"]
    sql = ("SELECT m.created_at, m.kind, m.qty, m.ref, p.name, p.unit, l.name AS loc "
           "FROM stock_movements m JOIN products p ON p.id = m.product_id "
           "LEFT JOIN locations l ON l.id = m.location_id WHERE m.created_at >= ? AND m.created_at <= ?")
    if location_id:
        sql += " AND m.location_id = ?"
        args.append(location_id)
    sql += " ORDER BY m.id DESC LIMIT ?"
    args.append(limit)
    return [dict(r) for r in q(conn, sql, args)]


def customers_top(conn: sqlite3.Connection, d1: str, d2: str, limit: int = 20) -> list[dict]:
    return [{"name": r["name"], "orders": r["orders"], "revenue": money_out(r["revenue"]),
             "points": r["points"]}
            for r in q(conn,
                       "SELECT c.name, COUNT(s.id) AS orders, COALESCE(SUM(s.total),0) AS revenue, "
                       "c.points FROM customers c JOIN sales s ON s.customer_id = c.id "
                       "WHERE s.kind = 'sale' AND s.created_at >= ? AND s.created_at <= ? "
                       "GROUP BY c.id ORDER BY revenue DESC LIMIT ?", (d1, d2 + " 23:59:59", limit))]


def dashboard(conn: sqlite3.Connection, location_id: int | None = None) -> dict:
    from datetime import date, timedelta
    today = date.today().isoformat()
    month1 = today[:8] + "01"
    y = date.today()
    last30 = (y - timedelta(days=29)).isoformat()
    return {
        "today": kpis(conn, today, today, location_id),
        "month": kpis(conn, month1, today, location_id),
        "trend": sales_by_day(conn, last30, today, location_id),
        "top": top_products(conn, month1, today, 8, location_id),
        "low": None,
        "recent": sales_list(conn, limit=8, location_id=location_id),
        "hour": sales_by_hour(conn, month1, today, location_id),
    }


def sales_list(conn: sqlite3.Connection, d1: str | None = None, d2: str | None = None,
               user_id: int | None = None, kind: str | None = None, customer_id: int | None = None,
               limit: int = 100, location_id: int | None = None,
               search: str | None = None) -> list[dict]:
    args: list = []
    sql = ("SELECT s.id, s.number, s.kind, s.total, s.paid, s.change, s.created_at, "
           "u.name AS user_name, c.name AS customer_name, l.name AS loc_name "
           "FROM sales s LEFT JOIN users u ON u.id = s.user_id "
           "LEFT JOIN customers c ON c.id = s.customer_id "
           "LEFT JOIN locations l ON l.id = s.location_id WHERE 1=1")
    if d1:
        sql += " AND s.created_at >= ?"
        args.append(d1)
    if d2:
        sql += " AND s.created_at <= ?"
        args.append(d2 + " 23:59:59")
    if user_id:
        sql += " AND s.user_id = ?"
        args.append(user_id)
    if kind:
        sql += " AND s.kind = ?"
        args.append(kind)
    if customer_id:
        sql += " AND s.customer_id = ?"
        args.append(customer_id)
    if location_id:
        sql += " AND s.location_id = ?"
        args.append(location_id)
    # Chek raqami / mijoz bo'yicha qidiruv SERVERDA bajariladi.
    # Avval bu qidiruv JS tomonida `limit=200` olingan ro'yxat ustida
    # qilinardi — natijada eski (chegara tashqarisidagi) chek topilmayardi.
    s = (search or "").strip()
    if s:
        sql += " AND (s.number LIKE ? OR CAST(s.id AS TEXT) = ? OR c.name LIKE ? OR c.phone LIKE ?)"
        like = f"%{s.upper()}%"
        args += [like, s, f"%{s}%", f"%{s}%"]
    sql += " ORDER BY s.id DESC LIMIT ?"
    args.append(limit)
    out = []
    for r in q(conn, sql, args):
        d = dict(r)
        d["total"] = money_out(r["total"])
        d["paid"] = money_out(r["paid"])
        d["change"] = money_out(r["change"])
        out.append(d)
    return out


def to_csv(rows: list[dict], headers: list[str] | None = None) -> str:
    import csv
    import io
    if not rows:
        return ""
    buf = io.StringIO()
    keys = headers or list(rows[0].keys())
    w = csv.writer(buf, delimiter=";")
    w.writerow(keys)
    for r in rows:
        w.writerow([r.get(k, "") for k in keys])
    return "\ufeff" + buf.getvalue()
