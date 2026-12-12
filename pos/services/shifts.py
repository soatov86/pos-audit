"""Kassa almashuvi (X/Z hisobot)."""
from __future__ import annotations

import sqlite3

from pos.db import next_number, now, one, q, scalar, audit, atomic
from pos.services.common import BizError


def current_shift(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row | None:
    return one(conn, "SELECT * FROM shifts WHERE user_id = ? AND status = 'open' "
                     "ORDER BY id DESC LIMIT 1", (user_id,))


@atomic
def open_shift(conn: sqlite3.Connection, user: sqlite3.Row, location_id: int, opening_cash: int,
               ip: str = "") -> dict:
    if current_shift(conn, user["id"]):
        raise BizError("Sizda allaqachon ochiq smena bor — avval uni yoping")
    number = next_number(conn, "shifts", "number", "SM")
    cur = conn.execute(
        "INSERT INTO shifts(number, user_id, location_id, opening_cash, status, opened_at) "
        "VALUES(?,?,?,?, 'open', ?)",
        (number, user["id"], location_id, int(opening_cash), now()))
    audit(conn, user["id"], "shift.open", "shift", cur.lastrowid,
          f"boshlang'ich naqd {opening_cash}", ip)
    return shift_report(conn, cur.lastrowid, "X")


def payments_summary(conn: sqlite3.Connection, user_id: int, since: str) -> dict:
    rows = q(conn, "SELECT method, COALESCE(SUM(amount),0) AS amount, COALESCE(SUM(tip),0) AS tip "
                    "FROM payments WHERE shift_id IN (SELECT id FROM shifts WHERE user_id = ?) "
                    "AND created_at >= ? GROUP BY method", (user_id, since))
    out = {}
    for r in rows:
        out[r["method"]] = {"amount": r["amount"], "tip": r["tip"]}
    return out


def shift_report(conn: sqlite3.Connection, shift_id: int, kind: str = "X") -> dict:
    from pos.db import money_out
    sh = one(conn, "SELECT * FROM shifts WHERE id = ?", (shift_id,))
    if sh is None:
        raise BizError("Smena topilmadi")
    since = sh["opened_at"]
    sales_cnt = scalar(conn, "SELECT COUNT(*) FROM sales WHERE shift_id = ? AND kind = 'sale'",
                       (shift_id,), 0)
    ret_cnt = scalar(conn, "SELECT COUNT(*) FROM sales WHERE shift_id = ? AND kind = 'return'",
                     (shift_id,), 0)
    revenue = scalar(conn, "SELECT COALESCE(SUM(total),0) FROM sales WHERE shift_id = ? "
                           "AND kind IN ('sale','return')", (shift_id,), 0)
    discounts = scalar(conn, "SELECT COALESCE(SUM(discount_total),0) FROM sales WHERE shift_id = ?",
                       (shift_id,), 0)
    taxes = scalar(conn, "SELECT COALESCE(SUM(tax_total),0) FROM sales WHERE shift_id = ?",
                   (shift_id,), 0)
    cost = scalar(conn, "SELECT COALESCE(SUM(cost_total),0) FROM sales WHERE shift_id = ?",
                  (shift_id,), 0)
    pays = q(conn, "SELECT method, COALESCE(SUM(amount),0) AS amount, COALESCE(SUM(tip),0) AS tip "
                   "FROM payments WHERE shift_id = ? GROUP BY method ORDER BY method", (shift_id,))
    pay_rows = [{"method": r["method"], "amount": money_out(r["amount"]),
                 "tip": money_out(r["tip"])} for r in pays]
    cash = next((p["amount"] + p["tip"] for p in pay_rows if p["method"] == "cash"), 0.0)
    expected_cash = round(sh["opening_cash"] / 1000.0 + cash, 3)
    counted = money_out(sh["counted_cash"]) if sh["counted_cash"] is not None else None
    # Smena yopilgan bo'lsa kutilgan summa DB'dagi bilan olinadi: u barcha
    # to'lov turlari bo'yicha sanoqqa mos hisoblangan (close_shift),
    # ochiq smenada esa naqd bo'yicha hisoblanadi.
    if sh["status"] == "closed" and sh["expected_cash"] is not None:
        expected_cash = money_out(sh["expected_cash"])
    counts = {}
    if sh["closing_counts"]:
        try:
            import json
            counts = json.loads(sh["closing_counts"])
        except ValueError:
            counts = {}
    return {
        "id": sh["id"], "number": sh["number"], "kind": kind, "status": sh["status"],
        "user_id": sh["user_id"], "location_id": sh["location_id"],
        "opened_at": sh["opened_at"], "closed_at": sh["closed_at"],
        "opening_cash": money_out(sh["opening_cash"]),
        "sales_count": sales_cnt, "returns_count": ret_cnt,
        "revenue": money_out(revenue), "discounts": money_out(discounts),
        "taxes": money_out(taxes), "cost": money_out(cost),
        "profit": money_out(revenue - cost),
        "payments": pay_rows,
        "expected_cash": expected_cash,
        "counted_cash": counted,
        "difference": money_out(sh["difference"]) if sh["difference"] is not None else None,
        "closing_counts": {k: money_out(v) for k, v in counts.items()},
    }


@atomic
def close_shift(conn: sqlite3.Connection, shift_id: int, counts: dict, note: str,
                user: sqlite3.Row, ip: str = "") -> dict:
    import json
    sh = one(conn, "SELECT * FROM shifts WHERE id = ?", (shift_id,))
    if sh is None:
        raise BizError("Smena topilmadi")
    if sh["status"] != "open":
        raise BizError("Smena allaqachon yopilgan")
    rep = shift_report(conn, shift_id, "X")
    # Sanoq HAR BIR to'lov turi bo'yicha kiritiladi (UI'da ham shunday),
    # shuning uchun farq ham metod bo'yicha hisoblanadi.
    # XATO (eski): counted_total = barcha metodlar yig'indisi, expected_tiyn
    # = FAQAT naqd. Karta sanoqi kiritilsa farq asossiz katta chiqardi.
    counted_tiyn = 0
    for method, val in (counts or {}).items():
        try:
            v = float(val or 0)
        except (TypeError, ValueError):
            raise BizError("Sanoq qiymati son bo'lishi kerak")
        counted_tiyn += int(round(v * 1000))
    # Kutilgan pul — har metod bo'yicha (boshlang'ich naqd naqdga qo'shiladi,
    # UI'da ham «Kutilayotgan naqd» maydoni shu qiymatni ko'rsatadi)
    expected_tiyn = int(round(float(rep["opening_cash"]) * 1000))
    for p in rep["payments"]:
        expected_tiyn += int(round((p["amount"] + p["tip"]) * 1000))
    diff_tiyn = counted_tiyn - expected_tiyn
    conn.execute(
        "UPDATE shifts SET status = 'closed', closed_at = ?, counted_cash = ?, expected_cash = ?, "
        "difference = ?, closing_counts = ?, note = ? WHERE id = ?",
        (now(), counted_tiyn, expected_tiyn, diff_tiyn,
         json.dumps({k: int(round(float(v or 0) * 1000)) for k, v in (counts or {}).items()}),
         note, shift_id))
    audit(conn, user["id"], "shift.close", "shift", shift_id,
          f"farq {diff_tiyn}", ip)
    return shift_report(conn, shift_id, "Z")


def shift_rows(conn: sqlite3.Connection, limit: int = 100,
               user_id: int | None = None) -> list[dict]:
    """Smenalar ro'yxati. `user_id` berilsa — faqat o'sha xodimniklari
    (`shift.view` ruxsati bo'lmagan foydalanuvchi begona smenalarini,
    ya'ni birovning kassa pulini ko'ra olmaydi)."""
    from pos.db import money_out
    args: list = []
    sql = ("SELECT s.*, u.name AS user_name, l.name AS loc_name, "
           "(SELECT COALESCE(SUM(total),0) FROM sales WHERE shift_id = s.id) AS revenue "
           "FROM shifts s LEFT JOIN users u ON u.id = s.user_id "
           "LEFT JOIN locations l ON l.id = s.location_id WHERE 1=1")
    if user_id:
        sql += " AND s.user_id = ?"
        args.append(user_id)
    sql += " ORDER BY s.id DESC LIMIT ?"
    args.append(limit)
    out = []
    for r in q(conn, sql, tuple(args)):
        d = dict(r)
        d["opening_cash"] = money_out(r["opening_cash"])
        d["revenue"] = money_out(r["revenue"])
        d["counted_cash"] = money_out(r["counted_cash"]) if r["counted_cash"] is not None else None
        d["difference"] = money_out(r["difference"]) if r["difference"] is not None else None
        out.append(d)
    return out
