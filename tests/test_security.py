"""`pos.security` yordamchilari: CSRF va ochiq redirect filtri."""
from __future__ import annotations

import pytest

from pos.security import csrf_ok, csrf_token, referrer_path, safe_next


@pytest.mark.parametrize("bad", [
    "//evil.com/x", "/\\evil.com", "/%5Cevil.com", "https://evil.com", "http://evil.com",
    "javascript:alert(1)", "", None, "/\t/evil.com", "/x\r\nSet-Cookie: a=1",
])
def test_safe_next_rejects_external(bad):
    assert safe_next(bad, "/home") == "/home"


@pytest.mark.parametrize("good", ["/admin/users", "/hisobotlar/sales?from=1", "/", "/terminal",
                                  "  /terminal  "])
def test_safe_next_allows_internal(good):
    assert safe_next(good, "/home") == good.strip()


def test_safe_next_keeps_query(app):
    with app.test_request_context("/"):
        assert safe_next("/a?b=1&c=2") == "/a?b=1&c=2"


def test_referrer_path_only_local(app):
    with app.test_request_context("/", headers={"Referer": "http://127.0.0.1:8080/admin/users?x=1",
                                                "Host": "127.0.0.1:8080"}):
        assert referrer_path("/home") == "/admin/users?x=1"
    # begona host -> fallback
    with app.test_request_context("/", headers={"Referer": "http://evil.com/admin"},
                                 base_url="http://127.0.0.1:8080"):
        assert referrer_path("/home") == "/home"
    # referer yo'q -> fallback
    with app.test_request_context("/"):
        assert referrer_path("/home") == "/home"


def test_csrf_token_stable_and_checked(app):
    with app.test_request_context("/"):
        t = csrf_token()
        assert t and csrf_token() == t
        assert not csrf_ok()          # kalit yuborilmagan
    # Shu sessiya kalitini header orqali yuborsak — qabul qilinadi.
    with app.test_request_context("/", headers={"X-CSRF-Token": t}) as ctx:
        from flask import session as fl_session
        fl_session["csrf"] = t
        assert csrf_ok()
    # Noto'g'ri kalit rad etiladi.
    with app.test_request_context("/", headers={"X-CSRF-Token": "yolma"}) as ctx:
        from flask import session as fl_session
        fl_session["csrf"] = t
        assert not csrf_ok()


def test_csrf_form_field_accepted(app):
    with app.test_request_context("/login") as ctx:
        token = csrf_token()
    with app.test_request_context("/", method="POST",
                                  data={"csrf_token": token}):
        # sessiya yangilanadi, shuning uchun kalitni shu kontekstga qo'yamiz
        from flask import session as fl_session
        fl_session["csrf"] = token
        assert csrf_ok()
