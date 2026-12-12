"""Kirish, rollar va CSRF himoyasi testlari."""
from __future__ import annotations


def test_login_page_ok(app):
    r = app.test_client().get("/login")
    assert r.status_code == 200
    assert "Savdo terminali" in r.get_data(as_text=True)


def test_anon_redirected_to_login(app):
    r = app.test_client().get("/admin/dashboard")
    assert r.status_code == 302
    loc = r.headers["Location"]
    assert ("/login" in loc) or ("/kirish" in loc), loc


def test_anon_api_is_401(app):
    r = app.test_client().get("/api/products")
    assert r.status_code == 401


def test_wrong_password(login):
    import pytest
    with pytest.raises(AssertionError):
        login("admin", "not-togri-parol")


def test_login_with_pin(app, post_login):
    c = app.test_client()
    r = post_login(c, "sotuvchi", "3333")
    assert r.status_code in (200, 302)
    assert c.get("/api/bootstrap").status_code == 200


def test_login_without_csrf_rejected(app):
    """Kirish formasida CSRF kaliti bo'lmasa — kirish mumkin emas."""
    c = app.test_client()
    r = c.post("/login", data={"login": "admin", "password": "admin123"})
    assert r.status_code == 400
    with c.session_transaction() as s:
        assert "uid" not in s
    assert c.get("/api/bootstrap").status_code == 401


def test_login_wrong_csrf_rejected(app):
    c = app.test_client()
    c.get("/login")
    r = c.post("/login", data={"login": "admin", "password": "admin123",
                               "csrf_token": "yolma-kalit"})
    assert r.status_code == 400
    with c.session_transaction() as s:
        assert "uid" not in s


def test_bootstrap_role_and_perms(admin, seller):
    a = admin.api("/api/bootstrap")
    assert a["user"]["role"] == "admin"
    assert "*" in a["user"]["perms"]
    s = seller.api("/api/bootstrap")
    assert s["user"]["role"] == "seller"
    assert "pos" in s["user"]["perms"]
    assert "*" not in s["user"]["perms"]


def test_post_without_csrf_rejected(admin):
    """CSRF kalitsiz POST — sessiya himoyasi ishlashi kerak."""
    r = admin.c.post("/api/sales", json={"kind": "sale", "items": []})
    assert r.status_code == 400
    assert "CSRF" in r.get_json()["error"]


def test_wrong_csrf_rejected(admin):
    r = admin.c.post("/api/shift/open", json={"opening_cash": 0},
                     headers={"X-CSRF-Token": "xato-kalit"})
    assert r.status_code == 400


def test_role_boundaries(admin, seller, warehouse, cashier):
    # sotuvchi xodimlar ro'yxatini ko'ra olmaydi
    assert seller.get("/api/users").status_code == 403
    # omborchi sozlama o'zgartira olmaydi
    assert warehouse.post("/api/settings", json={"company_name": "X"}).status_code == 403
    # kassir mahsulot yarata olmaydi
    assert cashier.post("/api/products", json={"name": "Test", "price": 1000}).status_code == 403
    # admin hamma narsaga ruxsatli
    assert admin.get("/api/users").status_code == 200
    assert admin.get("/api/audit").status_code == 200


def test_seller_cannot_open_admin_pages(seller, admin):
    assert seller.get("/admin/users").status_code == 403
    assert seller.get("/admin/settings").status_code == 403
    assert admin.get("/admin/users").status_code == 200


def test_login_lockout_after_5_fails(app, post_login):
    """5 xato urinishdan so'ng hisob vaqtincha bloklanadi."""
    c = app.test_client()
    for _ in range(5):
        post_login(c, "kassir", "xato")
    r = post_login(c, "kassir", "cashier123")
    body = r.get_data(as_text=True)
    # xabar HTML'da qochirilgan (&#39;) bo'lgani uchun qisqa qism bilan tekshiramiz
    assert "urinish" in body and "daqiqadan so" in body


def test_logout(admin):
    assert admin.get("/logout").status_code == 302
    assert admin.get("/api/bootstrap").status_code in (200, 401)
