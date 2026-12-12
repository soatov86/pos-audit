"""Katalog (mahsulot, kategoriya, mijoz, aksiya, xodim, sozlama) testlari."""
from __future__ import annotations

import pytest


def test_product_crud(admin):
    created = admin.api("/api/products", "POST", {
        "name": "Test mahsulot", "sku": "TEST-001", "barcode": "9990000001",
        "price": 12345.678, "cost_price": 9000, "unit": "dona", "min_stock": 5,
        "tax_percent": 15,
    })["id"]

    p = admin.api(f"/api/products/{created}")
    assert p["name"] == "Test mahsulot"
    assert p["price"] == pytest.approx(12345.678)      # so'mda, kasr saqlanadi

    admin.api("/api/products", "POST", {"id": created, "name": "Test mahsulot 2",
                                        "price": 15000, "cost_price": 9000})
    assert admin.api(f"/api/products/{created}")["name"] == "Test mahsulot 2"

    assert admin.api(f"/api/products/{created}", "DELETE")["ok"]


def test_duplicate_sku_rejected(admin):
    r = admin.post("/api/products", json={"name": "Duplikat", "sku": "DC001", "price": 100})
    assert r.status_code == 400
    assert "allaqachon mavjud" in r.get_json()["error"]


def test_search_and_scan(admin):
    res = admin.api("/api/products?search=Coca")
    assert res["total"] >= 1
    assert res["items"][0]["sku"] == "DC001"

    by_barcode = admin.api("/api/products/scan/4870001001")
    assert by_barcode["sku"] == "DC001"
    by_sku = admin.api("/api/products/scan/DC001")
    assert by_sku["id"] == by_barcode["id"]


def test_price_is_stored_in_tiyin(admin, db_path):
    """Narx bazada butun tiyinda saqlanadi — kasr xatolari bo'lmasligi kerak."""
    import sqlite3
    conn = sqlite3.connect(str(db_path))
    row = conn.execute("SELECT price FROM products WHERE sku = 'DC001'").fetchone()
    conn.close()
    assert isinstance(row[0], int)
    assert row[0] == 14_000_000            # 14 000 so'm x 1000


def test_product_archived_if_sold(admin):
    """Savdosi bor mahsulot o'chirilmaydi — arxivlanadi (active=0)."""
    p = admin.product("DC001")
    admin.open_shift()
    admin.sell([{"product_id": p["id"], "qty": 1}])
    assert admin.delete("/api/products/%d" % p["id"]).status_code == 200
    assert admin.api("/api/products/%d" % p["id"])["active"] == 0


def test_product_hard_delete_if_unused(admin):
    pid = admin.api("/api/products", "POST", {"name": "O'chadigan", "sku": "DEL-1",
                                              "price": 100, "cost_price": 50})["id"]
    assert admin.delete(f"/api/products/{pid}").status_code == 200
    assert admin.get(f"/api/products/{pid}").status_code == 404


def test_categories_and_units(admin):
    cats = admin.api("/api/categories")
    assert len(cats) >= 5
    assert "dona" in admin.api("/api/units")


def test_customer_crud_and_card(admin):
    cid = admin.api("/api/customers", "POST", {
        "name": "Test mijoz", "phone": "+998 90 000-00-01", "card_number": "TESTC1",
        "discount_percent": 5,
    })["id"]

    by_card = admin.api("/api/customers/by-card/TESTC1")
    assert by_card["id"] == cid
    assert by_card["discount_percent"] == 5

    pts = admin.api(f"/api/customers/{cid}/points", "POST", {"points": 50, "note": "start"})
    assert pts["points"] == 50
    assert admin.api(f"/api/customers/{cid}", "DELETE")["ok"]


def test_customer_points_not_negative(admin):
    cid = admin.api("/api/customers", "POST", {"name": "Ballsiz", "card_number": "NOPS1"})["id"]
    r = admin.post(f"/api/customers/{cid}/points", json={"points": -10})
    assert r.status_code == 400


def test_duplicate_card_rejected(admin):
    r = admin.post("/api/customers", json={"name": "Ikkinchi", "card_number": "NIG0001"})
    assert r.status_code == 400


def test_promotion_amount_in_som(admin):
    """Summa aksiya qiymati so'mda qaytadi, foiz — foizda."""
    promos = admin.api("/api/promotions")
    assert promos
    percent = next(p for p in promos if p["kind"] == "percent")
    amount = next(p for p in promos if p["kind"] == "amount")
    assert percent["value"] == pytest.approx(10)             # 10%
    assert amount["value"] == pytest.approx(2000)            # 2 000 so'm
    assert amount["min_amount"] == pytest.approx(30000)      # 30 000 so'm


def test_bogo_promotion_applies(admin):
    """'3 dona olsang 1 dona bepul' aksiya mevalarga ishlaydi."""
    apples = admin.api("/api/products?search=Olma")["items"]
    if not apples:
        pytest.skip("demo katalogda olma yo'q")
    p = apples[0]
    prev = admin.api("/api/preview", "POST", {"items": [{"product_id": p["id"], "qty": 4}]})
    assert prev["promotions"], "BOGO aksiya qo'llanilmadi"
    assert prev["discount_total"] > 0


def test_user_crud_and_pin_rule(admin):
    uid = admin.api("/api/users", "POST", {
        "login": "yangixodim", "name": "Testov Test", "password": "parol123",
        "role": "seller", "pin": "7777",
    })["id"]
    users = admin.api("/api/users")
    row = next(u for u in users if u["id"] == uid)
    assert row["pin"] == "***"                    # PIN hech qachon qaytarilmaydi
    assert "pos" in row["perms"]

    # PIN 4 belgidan qisqa — rad etiladi
    r = admin.post("/api/users", json={"login": "qisqapin", "name": "Qisqa PIN",
                                       "password": "parol123", "role": "seller", "pin": "12"})
    assert r.status_code == 400

    # login band
    r2 = admin.post("/api/users", json={"login": "yangixodim", "name": "Boshqa",
                                        "password": "parol123", "role": "seller"})
    assert r2.status_code == 400

    # bloklaymiz va qaytamiz
    assert admin.api(f"/api/users/{uid}/toggle", "POST", {})["active"] == 0
    assert admin.api(f"/api/users/{uid}/toggle", "POST", {})["active"] == 1


def test_admin_cannot_block_self(admin):
    me = admin.api("/api/bootstrap")["user"]["id"]
    r = admin.post(f"/api/users/{me}/toggle", json={})
    assert r.status_code == 400


def test_settings_save_returns_new_values(admin):
    r = admin.api("/api/settings", "POST", {"company_name": "Yangi Savdo MMM",
                                            "tax_percent": "12"})
    assert r["company_name"] == "Yangi Savdo MMM"
    assert str(r["tax_percent"]) in ("12", "12.0")

    # API javobi brauzer konvensiyasiga mos: pul kalitlari SO'M da qaytadi
    # (panelcha so'mni so'm deb ko'rsatishi kerak; tiyinga aylantirish
    #  servis tomonida settings_map() ichida money() orqali bo'ladi).
    r2 = admin.api("/api/settings", "POST", {"loyalty_step": "5000"})
    assert float(r2["loyalty_step"]) == 5_000
    # saqlangandan so'ng savdo hisob-kitobi tiyin konvensiyasiga mos ishlashi:
    # 5000 so'mlik 1 qadam = 1 ball qoidasiga ko'ra 10 000 so'mlik savdo 1 ball beradi
    boot = admin.api("/api/bootstrap")
    assert float(boot["settings"]["loyalty_step"]) == 5_000


def test_audit_log_records_actions(admin, seller):
    seller.open_shift()
    p = seller.product("DC001")
    seller.sell([{"product_id": p["id"], "qty": 1}])
    rows = admin.api("/api/audit?limit=50")
    actions = {r["action"] for r in rows}
    assert "shift.open" in actions
    assert "sale.sale" in actions


def test_new_user_can_login(app, admin, post_login):
    admin.api("/api/users", "POST", {"login": "yenisht", "name": "Kirish Test",
                                     "password": "testparol", "role": "seller"})
    c = app.test_client()
    r = post_login(c, "yenisht", "testparol")
    assert r.status_code in (200, 302)
    assert c.get("/api/bootstrap").status_code == 200
