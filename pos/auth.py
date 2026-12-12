"""Autentifikatsiya va ruxsatlar."""
from __future__ import annotations

import functools
from datetime import datetime, timedelta

from flask import abort, g, jsonify, redirect, render_template, request, session, url_for

from pos.db import (audit, check_user_password, check_user_pin, connect, one, q, scalar,
                    user_perms)
from pos.security import csrf_ok, safe_next

ROLES = {
    "admin": "Administrator",
    "manager": "Menejer",
    "seller": "Sotuvchi",
    "warehouse": "Omborchi",
    "cashier": "Kassir",
}

# Rol bo'yicha standart imkoniyatlar (perms ustunida qo'shimchalari saqlanadi)
ROLE_PERMS: dict[str, set[str]] = {
    "admin": {"*"},
    "manager": {"pos", "products.view", "products.edit", "stock.view", "stock.edit",
                "orders.view", "orders.edit", "reports", "customers", "shift.view",
                "promotions", "audit.view", "users.view"},
    "seller": {"pos", "products.view", "stock.view", "customers", "shift.own",
               "discount.small", "returns.own"},
    "warehouse": {"products.view", "stock.view", "stock.edit", "orders.view", "orders.edit",
                  "transfers"},
    "cashier": {"pos", "products.view", "shift.own", "stock.view"},
}

MAX_ATTEMPTS = 5
LOCK_MINUTES = 10


def has_perm(user, perm: str) -> bool:
    if user is None:
        return False
    perms = set(ROLE_PERMS.get(user["role"], set())) | set(user_perms(user))
    if "*" in perms or perm in perms:
        return True
    if perm.endswith(".own") and perm[:-4] in perms:
        return True
    return False


def load_user(conn):
    uid = session.get("uid")
    if not uid:
        return None
    user = one(conn, "SELECT * FROM users WHERE id = ? AND active = 1", (uid,))
    return user


def locked_out(conn, login: str, ip: str) -> int:
    """Qolgan blok daqiqalari (0 = blok yo'q)."""
    since = (datetime.now() - timedelta(minutes=LOCK_MINUTES)).strftime("%Y-%m-%d %H:%M:%S")
    fails = scalar(conn, "SELECT COUNT(*) FROM login_attempts WHERE login = ? AND ok = 0 "
                         "AND created_at >= ? AND ip = ?", (login, since, ip), 0)
    if fails >= MAX_ATTEMPTS:
        last = one(conn, "SELECT created_at FROM login_attempts WHERE login = ? AND ok = 0 "
                         "AND ip = ? ORDER BY id DESC LIMIT 1", (login, ip))
        if last:
            try:
                t0 = datetime.strptime(last["created_at"], "%Y-%m-%d %H:%M:%S")
            except ValueError:
                return 0
            left = (t0 + timedelta(minutes=LOCK_MINUTES) - datetime.now()).total_seconds() / 60.0
            return max(1, int(left + 0.999))
    return 0


def register_attempt(conn, login: str, ip: str, ok: bool) -> None:
    conn.execute("INSERT INTO login_attempts(login, ip, ok, created_at) VALUES(?,?,?,?)",
                 (login, ip, 1 if ok else 0, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))


def do_login(conn, user, ip: str, method: str) -> None:
    session.clear()
    session.permanent = True
    session["uid"] = user["id"]
    session["role"] = user["role"]
    session["uname"] = user["name"]
    conn.execute("UPDATE users SET last_login = ? WHERE id = ?",
                 (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), user["id"]))
    audit(conn, user["id"], f"login.{method}", "user", user["id"], user["login"], ip)


def login_view(conn):
    error = ""
    if request.method == "POST":
        # Kirish formasida ham CSRF tekshiriladi: aks holda begona sayt
        # foydalanuvchini joriy sessiyasida boshqa hisobga "kiritib" yubora
        # olardi (login CSRF).
        if not csrf_ok():
            return render_template("login.html",
                                   error="Sessiya muddati tugagan. Sahifani yangilang"), 400
        ip = request.remote_addr or ""
        login = (request.form.get("login") or "").strip()
        pin = (request.form.get("pin") or "").strip()
        password = request.form.get("password") or ""
        if not login:
            error = "Loginni kiriting"
        else:
            left = locked_out(conn, login, ip)
            if left:
                error = f"Juda ko'p urinish. {left} daqiqadan so'ng qayta urinib ko'ring"
            else:
                user = one(conn, "SELECT * FROM users WHERE login = ? AND active = 1", (login,))
                ok = False
                method = "password"
                if user is not None:
                    if password and check_user_password(user, password):
                        ok = True
                    else:
                        # Kirish varag'ida bitta maydon bor: foydalanuvchi PIN'ni
                        # shu parol maydoniga yozadi (sahifa "raqamli login + PIN"
                        # deb va'da qiladi). Shuning uchun raqamli kiritiqani
                        # PIN sifatida ham sinab ko'ramiz.
                        pin_try = pin or (password if password.isdigit() else "")
                        if pin_try and check_user_pin(user, pin_try):
                            ok = True
                            method = "pin"
                register_attempt(conn, login, ip, ok)
                if ok:
                    do_login(conn, user, ip, method)
                    # Open redirect oldini oladi: faqat ichki manzilga qaytiladi.
                    return redirect(safe_next(request.args.get("next"), url_for("home")))
                error = "Login yoki parol/PIN noto'g'ri"
    return render_template("login.html", error=error)


def login_required(view):
    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        if g.user is None:
            if request.path.startswith("/api/"):
                return jsonify({"error": "Tizimga kirish talab qilinadi"}), 401
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapper


def perm_required(perm: str, api: bool = False):
    def deco(view):
        @functools.wraps(view)
        def wrapper(*args, **kwargs):
            if g.user is None:
                return jsonify({"error": "Tizimga kirish talab qilinadi"}), 401
            if not has_perm(g.user, perm):
                if api or request.path.startswith("/api/"):
                    return jsonify({"error": "Bu amal uchun ruxsat yo'q"}), 403
                abort(403, description="Bu bo'lim uchun ruxsatingiz yo'q")
            return view(*args, **kwargs)
        return wrapper
    return deco


def perm_any_required(*perms: str):
    """Ruxsatlardan ANY biri bo'lsa o'tkazadi (API uchun, JSON 403).

    Kerak: bitta ma'lumotni bir necha bo'lim ishlatadi (masalan kategoriya
    ro'yxati ham mahsulot, ham aksiya sahifasida) — shunda har bir bo'limning
    o'z ruxsati yetadi.
    """
    def deco(view):
        @functools.wraps(view)
        def wrapper(*args, **kwargs):
            if g.user is None:
                return jsonify({"error": "Tizimga kirish talab qilinadi"}), 401
            if not any(has_perm(g.user, p) for p in perms):
                return jsonify({"error": "Bu amal uchun ruxsat yo'q"}), 403
            return view(*args, **kwargs)
        return wrapper
    return deco


def role_required(*roles: str):
    def deco(view):
        @functools.wraps(view)
        def wrapper(*args, **kwargs):
            if g.user is None:
                return jsonify({"error": "Tizimga kirish talab qilinadi"}), 401
            if g.user["role"] not in roles and not has_perm(g.user, "*"):
                abort(403, description="Bu bo'lim uchun ruxsatingiz yo'q")
            return view(*args, **kwargs)
        return wrapper
    return deco
