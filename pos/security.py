"""CSRF kaliti va yo'naltirish (redirect) xavfsizligi.

Avval bu funksiya `pos/app.py` ichida lokal yozilgan edi va faqat `/api/`
so'rovlarida ishlatilardi — natijada oddiy HTML formalar (`/login`) CSRF
tekshiruvidan tashqarida qolardi. Shuning uchun umumiy modulga chiqarildi.
"""
from __future__ import annotations

import hmac
import secrets
from urllib.parse import urlsplit

from flask import session

CSRF_SESSION_KEY = "csrf"


def csrf_token() -> str:
    """Sessiya uchun CSRF kaliti (bo'lmasa yaratiladi)."""
    if CSRF_SESSION_KEY not in session:
        session[CSRF_SESSION_KEY] = secrets.token_hex(16)
    return session[CSRF_SESSION_KEY]


def csrf_ok() -> bool:
    """Kalit header'da (`X-CSRF-Token`) yoki formada (`csrf_token`) kelishi mumkin."""
    from flask import request

    sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token") or ""
    stored = session.get(CSRF_SESSION_KEY)
    return bool(stored) and hmac.compare_digest(str(sent), str(stored))


def safe_next(target, default: str = "/") -> str:
    r"""Faqat SHU sayt ichidagi manzilga qaytaradigan filtr.

    Ochiq redirect (open redirect) oldini oladi. Brauzerlar `\` ni `/` deb
    talqin qilishi mumkin, shuning uchun `/\evil.com` ham rad etiladi.
    """
    to = str(target or "").strip()
    if not to.startswith("/"):
        return default
    # `//evil.com` (protocol-relative) va `/\evil.com`, `\/\/` variantlari
    if to[1:2] in ("/", "\\"):
        return default
    # Boshqaruv belgilari va bo'shliq orqali aldash (`/ x`, `/\t/evil.com`)
    if any(ch in to for ch in "\t\r\n\x00"):
        return default
    # URL kodlangan `/` va `\` (`/%5Cevil.com`, `/%2Fevil.com`): ba'zi
    # server/brauzerlar bunday manzilni separator deb talqin qiladi.
    # Faqat YO'L qismi tekshiriladi — so'rov parametridagi `%2F` zararsiz.
    path_part = to.split("?", 1)[0].lower()
    if "%2f" in path_part or "%5c" in path_part:
        return default
    return to


def referrer_path(fallback: str = "/") -> str:
    """Referer'dan faqat yo'l (path+query) qismini olib, xavfsiz qaytaradi.

    Referer to'liq URL bo'lgani uchun (`http://host/admin/users`) uni
    to'g'ridan-to'g'ri `redirect()` ga berish xato.
    """
    from flask import request

    ref = request.referrer or ""
    if not ref:
        return fallback
    parts = urlsplit(ref)
    # Begona host/port yoki sxema bo'lsa — fallback
    if parts.scheme or parts.netloc:
        local = urlsplit(request.host_url)
        if parts.netloc.lower() != local.netloc.lower():
            return fallback
    path = parts.path or "/"
    if parts.query:
        path = f"{path}?{parts.query}"
    return safe_next(path, fallback)
