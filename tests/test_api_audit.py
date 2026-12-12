"""Xavfsizlik auditi (3-bosqich) regressiya testlari.

Topilgan 5 ta xatoga qarab yozilgan — har bir test aniq bitta xatoni
qaytarishni oldini oladi:

1. IDOR: `/api/sales/<id>/cart` va `/api/sales/<id>/refund` faqat
   `returns.own` ruxsatini tekshirardi, hujjat EGASI tekshirilmagan edi —
   istalgan sotuvchi begona chekni ochib, uni to'liq qaytarib naqd pul
   olib qo'yishi mumkin edi.
2. `/api/counts/<id>` va `/api/transfers/<id>` detallari faqat login bilan
   ochilar edi (ro'yxat esa ruxsat talab qilardi) — sotuvchi tannarx
   (`cost_price`) bilan sanoqni, ko'chirish tafsilotlarini o'qirdi.
3. `/api/products*` va `/api/stock*` o'qish endpointlarida ruxsat
   tekshiruvi umuman yo'q edi (`cost_price` ochiq).
"""
from __future__ import annotations

import pytest


def _sell(client, sku="DC001", qty=1, customer_id=None):
    """Savdo qiladi va (savdo, mahsulot) qaytaradi."""
    p = client.product(sku)
    r = client.sell([{"product_id": p["id"], "qty": qty}], customer_id=customer_id)
    assert r.status_code == 200, r.text
    return r.get_json(), p


def _refund(client, sale_id, product_id, qty=1, customer_id=None):
    body = {"items": [{"product_id": product_id, "qty": qty}]}
    if customer_id:
        body["customer_id"] = customer_id
    body["payments"] = [{"method": "cash", "amount": sale_id["total"]}]
    return client.c.post(f"/api/sales/{sale_id['id']}/refund", json=body,
                         headers={"X-CSRF-Token": client.csrf})


# ------------------------------------------------------------------ 1-2: IDOR
def test_foreign_sale_cart_blocked(seller, admin):
    """Begona savdoning aravachasi o'qilmaydi (IDOR)."""
    admin.open_shift()
    sale, _ = _sell(admin)
    assert seller.get(f"/api/sales/{sale['id']}/cart").status_code == 403
    assert admin.get(f"/api/sales/{sale['id']}/cart").status_code == 200


def test_own_sale_cart_ok(seller):
    """O'z savdosi aravachasi ochiladi (qaytarish oqimi buzilmasin)."""
    seller.open_shift()
    sale, _ = _sell(seller)
    cart = seller.api(f"/api/sales/{sale['id']}/cart")
    assert cart["items"][0]["qty"] == 1


def test_manager_can_open_foreign_sale_cart(seller, manager):
    """`reports` ruxsati bor xodim (menejer/admin) begona chekni ochadi."""
    seller.open_shift()
    sale, _ = _sell(seller)
    assert manager.get(f"/api/sales/{sale['id']}/cart").status_code == 200


def test_foreign_sale_refund_blocked(seller, admin):
    """Begona savdoni qaytarib pul olish taqiqlanadi (IDOR)."""
    admin.open_shift()
    cust = admin.api("/api/customers?limit=1")[0]
    sale, p = _sell(admin, customer_id=cust["id"])
    r = _refund(seller, sale, p["id"], customer_id=cust["id"])
    assert r.status_code == 403, r.get_data(as_text=True)


def test_own_sale_refund_ok(seller):
    """O'z savdosini qaytarish ishlaydi (`returns.own` + ega)."""
    seller.open_shift()
    cust = seller.api("/api/customers?limit=1")[0]
    sale, p = _sell(seller, customer_id=cust["id"])
    r = _refund(seller, sale, p["id"], customer_id=cust["id"])
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.get_json()["kind"] == "return"


def test_admin_can_refund_foreign_sale(seller, admin):
    """`reports` ruxsati begona savdoni qaytarishga imkon beradi."""
    seller.open_shift()
    cust = seller.api("/api/customers?limit=1")[0]
    sale, p = _sell(seller, customer_id=cust["id"])
    r = _refund(admin, sale, p["id"], customer_id=cust["id"])
    assert r.status_code == 200, r.get_data(as_text=True)


def test_refund_unknown_sale_404(seller):
    """Mavjud bo'lmagan savdo — 404 (500 yoki 403 emas)."""
    seller.open_shift()
    r = seller.c.post("/api/sales/999999/refund", json={"items": []},
                      headers={"X-CSRF-Token": seller.csrf})
    assert r.status_code == 404


# ------------------------------------------------------------------ 3-4: detal
def test_count_detail_requires_stock_edit(warehouse, seller):
    """Sanoq detalida tannarx bor — faqat `stock.edit` ochsin."""
    loc = warehouse.api("/api/bootstrap")["location_id"]
    cid = warehouse.api("/api/counts", "POST",
                        {"location_id": loc, "note": "audit"})["id"]
    assert seller.get(f"/api/counts/{cid}").status_code == 403
    assert warehouse.get(f"/api/counts/{cid}").status_code == 200


def test_transfer_detail_requires_transfers_perm(warehouse, seller):
    """Ko'chirish detali ro'yxat bilan bir xil ruxsatni talab qilsin."""
    locs = warehouse.api("/api/bootstrap")["locations"]
    p = next(x for x in warehouse.api("/api/stock?limit=200") if x["qty"] >= 1)
    tr = warehouse.api("/api/transfers", "POST", {
        "from_id": locs[0]["id"], "to_id": locs[1]["id"],
        "lines": [{"product_id": p["id"], "qty": 1}]})["id"]
    assert seller.get(f"/api/transfers/{tr}").status_code == 403
    assert warehouse.get(f"/api/transfers/{tr}").status_code == 200


# ------------------------------------------------------------------ 5: o'qish
def test_products_read_requires_products_view(seller, monkeypatch):
    """`products.view` bo'lmasa katalog o'qilmaydi (tannarx ochilmaydi)."""
    from pos import auth
    pid = seller.product("DC001")["id"]          # ruxsat bor paytida
    monkeypatch.setattr(
        auth, "ROLE_PERMS",
        {**auth.ROLE_PERMS, "seller": auth.ROLE_PERMS["seller"] - {"products.view"}})
    assert seller.get("/api/products").status_code == 403
    assert seller.get("/api/products/scan/DC001").status_code == 403
    assert seller.get(f"/api/products/{pid}").status_code == 403
    # `stock.view` joyida — ombor o'qilaveradi (ortiqcha cheklov bo'lmasin)
    assert seller.get("/api/stock").status_code == 200


def test_stock_read_requires_stock_view(seller, monkeypatch):
    """`stock.view` bo'lmasa qoldiq/tannarx ro'yxati o'qilmaydi."""
    from pos import auth
    monkeypatch.setattr(
        auth, "ROLE_PERMS",
        {**auth.ROLE_PERMS, "seller": auth.ROLE_PERMS["seller"] - {"stock.view"}})
    assert seller.get("/api/stock").status_code == 403
    assert seller.get("/api/stock/low").status_code == 403
    # `products.view` joyida — katalog o'qilaveradi
    assert seller.get("/api/products?limit=1").status_code == 200


def test_read_endpoints_still_open_for_normal_roles(admin, seller, cashier,
                                                   warehouse, manager):
    """REGRESSIYA: tuzatishdan keyin mavjud rollarning UI'si buzilmasin."""
    assert admin.get("/api/products?limit=1").status_code == 200
    assert manager.get("/api/products?limit=1").status_code == 200
    assert seller.get("/api/products?limit=1").status_code == 200
    assert cashier.get("/api/stock?limit=1").status_code == 200
    assert warehouse.get("/api/stock?limit=1").status_code == 200
    assert seller.get("/api/stock/low").status_code == 200