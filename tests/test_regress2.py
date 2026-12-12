"""So'nggi tuzatilgan xatolarga qarab yozilgan regressiya testlari.

Har bir test — aniq bir xato: tuzatish qaytarib olinса test chidaydi.
"""
from __future__ import annotations

import pytest


# ------------------------------------------------------------------ aksiyalar
def test_promotion_amount_saved_in_som(admin):
    """'amount' turidagi aksiya qiymati so'mda saqlanadi (1000× xatosi)."""
    pid = admin.api("/api/products?search=Olma")["items"][0]["id"]
    promo_id = admin.api("/api/promotions", "POST", {
        "name": "Regress 2000", "kind": "amount", "value": 2000, "min_amount": 0,
        "product_id": pid, "active": True, "priority": 1})["id"]
    try:
        row = next(p for p in admin.api("/api/promotions") if p["id"] == promo_id)
        assert row["value"] == pytest.approx(2000)      # API — so'mda
        prev = admin.api("/api/preview", "POST", {"items": [{"product_id": pid, "qty": 1}]})
        hit = next(p for p in prev["promotions"] if p["id"] == promo_id)
        assert hit["amount"] == pytest.approx(2000)     # preview ham so'mda
        assert prev["discount_total"] == pytest.approx(2000)
    finally:
        admin.delete(f"/api/promotions/{promo_id}")


# ------------------------------------------------------------------ xodimlar
def test_admin_cannot_block_self_before_write(admin):
    """O'zini bloklash taqiqi UPDATE'dan OLDIN: akkaunt faol qoladi."""
    me = next(u for u in admin.api("/api/users") if u["login"] == "admin")
    r = admin.post("/api/users", json={"id": me["id"], "login": "admin", "name": me["name"],
                                       "role": "admin", "active": False})
    assert r.status_code == 400
    after = next(u for u in admin.api("/api/users") if u["id"] == me["id"])
    assert after["active"] == 1


# ------------------------------------------------------------------ ruxsatlar
def test_dashboard_requires_reports_perm(seller):
    assert seller.get("/api/dashboard").status_code == 403
    assert seller.get("/admin/dashboard").status_code == 403


def test_cashier_cannot_touch_other_held_sale(seller, cashier):
    """IDOR: pauza'dagi savdo faqat egasiki (yoki reports ruxsati borki)."""
    hid = seller.api("/api/held", "POST", {"name": "Begona", "payload": {"items": []}})["id"]
    assert cashier.get(f"/api/held/{hid}").status_code == 403
    assert cashier.delete(f"/api/held/{hid}").status_code == 403
    assert seller.get(f"/api/held/{hid}").status_code == 200

    # begona held_id uzatib uni o'chirib bo'lmaydi
    cashier.open_shift()
    p = cashier.product("DC001")
    r = cashier.sell([{"product_id": p["id"], "qty": 1}], held_id=hid)
    assert r.status_code in (400, 403)
    assert seller.get(f"/api/held/{hid}").status_code == 200


def test_money_discount_requires_permission(cashier):
    """Pulli chegirma (qator va umumiy) ham discount.small talab qiladi."""
    cashier.open_shift()
    p = cashier.product("DC001")
    r = cashier.sell([{"product_id": p["id"], "qty": 1, "discount": 500}],
                     payments=[{"method": "cash", "amount": 10 ** 9}])
    assert r.status_code == 403
    r = cashier.sell([{"product_id": p["id"], "qty": 1}], manual_discount=500,
                     payments=[{"method": "cash", "amount": 10 ** 9}])
    assert r.status_code == 403


# ------------------------------------------------------------------ smena
def test_shift_difference_counts_all_payment_methods(seller):
    """Karta sanoqi «farq»ga tushib qolmasligi kerak (faqat naqd emas)."""
    seller.open_shift(100000)
    p = seller.product("DC001")
    prev = seller.api("/api/preview", "POST", {"items": [{"product_id": p["id"], "qty": 1}]})
    r = seller.sell([{"product_id": p["id"], "qty": 1}],
                    payments=[{"method": "card", "amount": prev["total"]}])
    assert r.status_code == 200, r.text
    z = seller.api("/api/shift/close", "POST",
                   {"counts": {"cash": 100000, "card": prev["total"]}})
    assert z["difference"] == pytest.approx(0, abs=0.01)
    # yopilgan smenada kutilgan summa ham barcha metodlar bo'yicha
    assert z["expected_cash"] == pytest.approx(100000 + prev["total"], abs=0.01)


# ------------------------------------------------------------------ sozlamalar
def test_settings_rejects_non_numeric_tax(admin):
    r = admin.post("/api/settings", json={"tax_percent": "abc"})
    assert r.status_code == 400
    assert admin.post("/api/settings", json={"tax_percent": "15"}).status_code == 200


def test_bad_location_id_is_400_not_500(admin):
    assert admin.get("/api/reports/sales-by-day?location_id=abc").status_code == 400


# ------------------------------------------------------------------ ombor
def test_receive_does_not_exceed_ordered_qty(warehouse):
    """Allaqachon qabul qilingan qatorga yana qo'shilsa ortiqcha qoldiq ochmasin."""
    loc = warehouse.api("/api/bootstrap")["locations"][0]["id"]
    sup = warehouse.api("/api/suppliers")
    p = warehouse.api("/api/products?limit=1")["items"][0]
    po_id = warehouse.api("/api/po", "POST", {
        "supplier_id": sup[0]["id"] if sup else None, "location_id": loc,
        "lines": [{"product_id": p["id"], "qty": 10, "unit_cost": 1000}]})["id"]
    line = warehouse.api(f"/api/po/{po_id}")["lines"][0]
    warehouse.api(f"/api/po/{po_id}/receive", "POST", {"received": {str(line["id"]): 10}})
    warehouse.api(f"/api/po/{po_id}/receive", "POST", {"received": {str(line["id"]): 99}})
    assert warehouse.api(f"/api/po/{po_id}")["lines"][0]["received_qty"] == pytest.approx(10)


# ------------------------------------------------------------------ kirish
def test_login_next_cannot_redirect_outside(app, post_login):
    """Open redirect: /login?next=//evil.example.com ichki manzilga qaytaradi."""
    c = app.test_client()
    r = post_login(c, "admin", "admin123", next_url="//evil.example.com/x")
    assert r.status_code == 302
    assert "evil.example.com" not in r.headers["Location"]


def test_login_next_backslash_cannot_redirect_outside(app, post_login):
    r"""`/\evil.example` ham tashqariga chiqmasin (ba'zi brauzerlar `\`=`/`)."""
    c = app.test_client()
    r = post_login(c, "admin", "admin123", next_url="/%5Cevil.example")
    assert r.status_code == 302
    assert "evil.example" not in r.headers["Location"]
