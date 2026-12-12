"""Ma'lumotlar bazasi bilan ishlash: ulanish, sxema, sozlamalar, yordamchilar."""
from __future__ import annotations

import functools
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, date
from typing import Any, Iterable

from werkzeug.security import check_password_hash, generate_password_hash

SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")

MONEY_DIV = 1000.0  # pul qiymatlari tiyin (0.001 so'm) da saqlanadi


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today() -> str:
    return date.today().isoformat()


def money(v: Any) -> int:
    """Har qanday qiymatni butun tiyinga aylantiradi."""
    if v is None or v == "":
        return 0
    return int(round(float(v) * MONEY_DIV))


def money_out(v: Any) -> float:
    return round(float(v or 0) / MONEY_DIV, 3)


def fmt_money(v: Any) -> str:
    """12345678 -> '12 345.68' (so'm, minglik bo'shliqlar bilan)."""
    x = (v or 0) / MONEY_DIV
    s = f"{x:,.2f}".replace(",", " ")
    if s.endswith(".00"):
        s = s[:-3]
    return s


def connect(db_path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 8000")
    return conn


def init_db(db_path: str) -> None:
    with open(SCHEMA_PATH, "r", encoding="utf-8") as fh:
        sql = fh.read()
    conn = connect(db_path)
    try:
        conn.executescript(sql)
        # Eski bazalarda PIN oddiy matn saqlangan — bir marta hash qilinadi.
        migrate_pin_hashes(conn)
    finally:
        conn.close()


def q(conn: sqlite3.Connection, sql: str, args: Iterable[Any] = ()) -> list[sqlite3.Row]:
    return conn.execute(sql, tuple(args)).fetchall()


def one(conn: sqlite3.Connection, sql: str, args: Iterable[Any] = ()) -> sqlite3.Row | None:
    return conn.execute(sql, tuple(args)).fetchone()


def scalar(conn: sqlite3.Connection, sql: str, args: Iterable[Any] = (), default: Any = 0) -> Any:
    row = conn.execute(sql, tuple(args)).fetchone()
    if row is None or row[0] is None:
        return default
    return row[0]


# ------------------------------------------------------------------ sozlamalar
DEFAULTS: dict[str, str] = {
    "company_name": "Namuna Savdo MMM",
    "company_address": "Toshkent sh., Navoiy ko'chasi 10",
    "company_phone": "+998 71 200-10-10",
    "company_tax_id": "308 612 457",
    "currency": "so'm",
    "receipt_footer": "Xaridingiz uchun rahmat!",
    "tax_percent": "15",
    "tax_included": "1",
    "loyalty_rate": "1",
    "loyalty_step": "10000",
    "loyalty_value": "100",
    "cash_round": "100",
    "allow_negative_stock": "0",
    "require_customer_refund": "1",
    "pin_length_min": "4",
}


def get_settings(conn: sqlite3.Connection) -> dict[str, str]:
    rows = q(conn, "SELECT key, value FROM settings")
    out = dict(DEFAULTS)
    for r in rows:
        out[r["key"]] = r["value"]
    return out


def get_setting(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = one(conn, "SELECT value FROM settings WHERE key = ?", (key,))
    if row is None or row["value"] is None:
        return DEFAULTS.get(key, default)
    return row["value"]


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value)),
    )


# KONVENSIYA (pul birliklari) — chalkashlikdan saqlanish uchun:
#   settings_map()  — SERVISLAR uchun: loyalty_step / loyalty_value / cash_round
#                     TIYIN da (money() orqali), chunki ular bilan hisob-kitob
#                     bazadagi tiyinga aylantirilgan summalarda bajariladi.
#   settings_for_client() — BRAUZER (bootstrap) va SHABLONLAR uchun: o'sha
#                     kalitlar SO'M da. Panelcha va Jinja "so'm" deb yozilgan
#                     maydonlarda so'm kutadi — tiyin bersangiz 1000 barobar
#                     kattalashib ketadi (loyalka xatosi shu yerda chiqqan).
def settings_for_client(s: dict[str, Any]) -> dict[str, Any]:
    """settings_map() natijasini brauzer/shablon uchun so'mga qaytaradi."""
    out = dict(s)
    for k in ("loyalty_step", "loyalty_value", "cash_round"):
        out[k] = money_out(s.get(k) or 0)
    return out


@contextmanager
def tx(conn: sqlite3.Connection):
    """Butun biznes amalini bitta tranzaksiyada bajaradi.

    Ulanish autocommit rejimida (isolation_level=None), ya'ni har bir
    INSERT/UPDATE darhol yoziladi. Shuning uchun bir nechta yozuv qiladigan
    amallar (savdo + qatorlar + qoldiq + to'lov + ballar) shu kontekst ichida
    chaqirilishi shart: xato bo'lsa hammasi qaytariladi va "yarim hujjat"
    qolmaydi.
    """
    if conn.in_transaction:
        # Chaqiruvchi allaqachon tranzaksiya ochgan — ichki tranzaksiya ochmaymiz,
        # javobgarlik tashqi chaqiruvchida qoladi.
        yield
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except Exception:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def atomic(fn):
    """Servis funksiyasini BITTA tranzaksiyada bajaradi (`tx()`).

    Ikki sabab:
    1) atomiklik — ko'p qadamli hujjat (bosh qator + qatorlar + qoldiq + audit)
       o'rtada xato bo'lsa «yarim hujjat» bo'lib qolmaydi;
    2) poyga (race) — `BEGIN IMMEDIATE` yozuv blokini darhol oladi, shuning
       uchun ikki parallel so'rov `next_number()` da bir xil raqamni oladi yoki
       ballarni bir-birining ustiga yozib yubormaydi (UNIQUE raqam columni
       buzilishi shu yerda yuz berar edi).
    """
    @functools.wraps(fn)
    def wrapper(conn, *args, **kwargs):
        with tx(conn):
            return fn(conn, *args, **kwargs)
    return wrapper


def settings_map(conn: sqlite3.Connection) -> dict[str, Any]:
    """Servislar uchun sozlamalar (pul kalitlari TIYIN da — yuqoridagi konvensiyaga q.)"""
    s = get_settings(conn)
    return {
        **s,
        "tax_percent": float(s.get("tax_percent") or 0),
        "tax_included": s.get("tax_included") == "1",
        "loyalty_rate": float(s.get("loyalty_rate") or 0),
        "loyalty_step": money(s.get("loyalty_step") or 0),
        "loyalty_value": money(s.get("loyalty_value") or 0),
        "cash_round": money(s.get("cash_round") or 0),
        "allow_negative_stock": s.get("allow_negative_stock") == "1",
        "require_customer_refund": s.get("require_customer_refund") == "1",
    }


# ----------------------------------------------------------------------- foydalanuvchi
def hash_password(pw: str) -> str:
    return generate_password_hash(pw)


def is_hashed(value: Any) -> bool:
    """Werkzeug hash'i (`pbkdf2:...$salt$hash`, `scrypt:...`) ekanini aniqlaydi."""
    s = str(value or "")
    return s.startswith(("pbkdf2:", "scrypt:")) and s.count("$") >= 2


def check_user_password(user: sqlite3.Row | None, pw: str) -> bool:
    if not user:
        return False
    return check_password_hash(user["password_hash"], pw)


def check_user_pin(user: sqlite3.Row | None, pin: str) -> bool:
    """PIN tekshirish.

    XAVFSIZLIK: PIN avval bazada ODDIY MATN da saqlanar edi — bazaga kirish
    olgan kishi barcha terminal PIN'larini bilib qo'yar edi. Endi hash
    (`pin` ustunida werkzeug hash) saqlanadi. Eski (hashlanmagan) yozuvlar
    ham qabul qilinadi — ular `migrate_pin_hashes()` bilan bir marta
    yangilanadi, shunda eski bazalar ishlashda davom etadi.
    """
    if not user or not user["pin"]:
        return False
    stored = str(user["pin"])
    if is_hashed(stored):
        return check_password_hash(stored, str(pin))
    return str(pin) == stored


def migrate_pin_hashes(conn: sqlite3.Connection) -> int:
    """Eski (hashlanmagan) PIN'larni bir marta hash qilib yangilaydi.

    `init_db()` har bir ilova ishga tushganda chaqiriladi, shuning uchun
    alohida migratsiya buyrug'i talab qilinmaydi. Qaytaradi yangilangan
    yozuvlar soni.
    """
    rows = q(conn, "SELECT id, pin FROM users WHERE pin IS NOT NULL AND pin <> ''")
    n = 0
    for r in rows:
        if is_hashed(r["pin"]):
            continue
        conn.execute("UPDATE users SET pin = ? WHERE id = ?",
                     (hash_password(str(r["pin"])), r["id"]))
        n += 1
    return n


def user_perms(user: sqlite3.Row | None) -> list[str]:
    if not user:
        return []
    try:
        return json.loads(user["perms"] or "[]")
    except (ValueError, TypeError):
        return []


def audit(conn: sqlite3.Connection, user_id: int | None, action: str,
          entity: str = "", entity_id: Any = "", detail: str = "", ip: str = "") -> None:
    conn.execute(
        "INSERT INTO audit_log(user_id, action, entity, entity_id, detail, ip, created_at) "
        "VALUES(?,?,?,?,?,?,?)",
        (user_id, action, entity, str(entity_id or ""), detail[:1000], ip, now()),
    )


def next_number(conn: sqlite3.Connection, table: str, column: str, prefix: str,
                date_part: bool = True) -> str:
    """Hujjat raqami: SOUV-2026-000121 ko'rinishida."""
    if date_part:
        head = f"{prefix}-{date.today().year}-"
    else:
        head = f"{prefix}-"
    row = one(
        conn,
        f"SELECT {column} FROM {table} WHERE {column} LIKE ? ORDER BY length({column}) DESC, "
        f"{column} DESC LIMIT 1",
        (head + "%",),
    )
    seq = 1
    if row:
        try:
            seq = int(str(row[column]).rsplit("-", 1)[-1]) + 1
        except ValueError:
            seq = 1
    return f"{head}{seq:06d}"
