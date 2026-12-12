"""Savdo, to'lov, qaytarish, loyalka va smena oqimi testlari."""
from __future__ import annotations

import pytest


def _cola(seller):
    return seller.product("DC001")          # Coca-Cola 1.5L — 14 000 so'm


def test_scan_product(seller):
    p = _cola(seller)
    assert p["sku"] == "DC001"
    assert p["price"] == 14000.0            # so'mda qaytadi


def test_scan_unknown_code_404(seller):
    assert seller.get("/api/products/scan/000-yoq").status_code == 404


def test_preview_math_with_promotion(seller):
    """2 dona Coca-Cola: 28 000 so'm, ichimliklarga 10% aksiya ishlaydi."""
    seller.open_shift()
    prev = seller.api("/api/preview", "POST",
                      {"items": [{"product_id": _cola(seller)["id"], "qty": 2}]})
    assert prev["subtotal"] == pytest.approx(28000.0)
    assert prev["discount_total"] == pytest.approx(2800.0, abs=1)
    assert prev["total"] == pytest.approx(25200.0, abs=1)
    assert prev["promotions"], "aksiya qo'llanilmadi"


def test_sale_requires_shift(seller):
    """Smena ochilmagan holda savdo yopib bo'lmaydi."""
    r = seller.sell([{"product_id": _cola(seller)["id"], "qty": 1}])
    assert r.status_code == 400
    assert "Smena" in r.get_json()["error"]


def test_sale_full_flow_and_stock(seller, admin):
    p = _cola(seller)
    seller.open_shift()
    stock_before = next(x["qty"] for x in admin.api("/api/stock") if x["sku"] == "DC001")

    r = seller.sell([{"product_id": p["id"], "qty": 2}])
    assert r.status_code == 200, r.text
    rec = r.get_json()
    assert rec["number"].startswith("SO-")
    assert rec["total"] == pytest.approx(25200.0, abs=1)
    assert rec["paid"] == pytest.approx(rec["total"])
    assert rec["change"] == 0

    stock_after = next(x["qty"] for x in admin.api("/api/stock") if x["sku"] == "DC001")
    assert stock_after == pytest.approx(stock_before - 2)


def test_sale_insufficient_payment_rejected(seller):
    p = _cola(seller)
    seller.open_shift()
    r = seller.sell([{"product_id": p["id"], "qty": 2}],
                    payments=[{"method": "cash", "amount": 1000}])
    assert r.status_code == 400
    assert "To'lov yetarli emas" in r.get_json()["error"]


def test_split_payment(seller):
    """Bir chekda naqd + karta bilan to'lash."""
    p = _cola(seller)
    seller.open_shift()
    prev = seller.api("/api/preview", "POST", {"items": [{"product_id": p["id"], "qty": 2}]})
    total = prev["total"]
    r = seller.sell([{"product_id": p["id"], "qty": 2}],
                    payments=[{"method": "cash", "amount": round(total / 2, 3)},
                              {"method": "card", "amount": round(total - round(total / 2, 3), 3)}])
    assert r.status_code == 200, r.text
    rec = r.get_json()
    assert len(rec["payments"]) == 2
    assert sum(p["amount"] for p in rec["payments"]) == pytest.approx(total, abs=0.01)


def test_cash_change(seller):
    p = _cola(seller)
    seller.open_shift()
    r = seller.sell([{"product_id": p["id"], "qty": 1}],
                    payments=[{"method": "cash", "amount": 50000}])
    rec = r.get_json()
    assert rec["total"] == pytest.approx(14000.0)
    assert rec["change"] == pytest.approx(36000.0, abs=1)


def test_no_negative_stock(seller):
    p = _cola(seller)
    seller.open_shift()
    r = seller.sell([{"product_id": p["id"], "qty": 999999}])
    assert r.status_code == 400
    assert "qoldig'i yetarli emas" in r.get_json()["error"]


def test_loyalty_points_earned(seller):
    """Har 10 000 so'm savdoga 1 ball (loyalty_rate=1, step=10 000)."""
    cust = seller.api("/api/customers/by-card/NIG0003")
    p = _cola(seller)
    seller.open_shift()
    before = cust["points"]
    r = seller.sell([{"product_id": p["id"], "qty": 2}], customer_id=cust["id"])
    rec = r.get_json()
    assert rec["points_earned"] == int(rec["total"] // 10000)
    after = seller.api(f"/api/customers/{cust['id']}")["points"]
    assert after == before + rec["points_earned"]


def test_loyalty_points_spent(seller):
    """Ballarni to'lov sifatida ishlatish (1 ball = 100 so'm)."""
    cust = seller.api("/api/customers/by-card/NIG0001")
    assert cust["points"] > 50
    p = _cola(seller)
    seller.open_shift()
    prev = seller.api("/api/preview", "POST",
                      {"items": [{"product_id": p["id"], "qty": 1}], "customer_id": cust["id"]})
    bonus = 1000.0                       # 10 ball
    r = seller.sell([{"product_id": p["id"], "qty": 1}],
                    payments=[{"method": "bonus", "amount": bonus},
                              {"method": "cash", "amount": round(prev["total"] - bonus, 3)}],
                    customer_id=cust["id"])
    assert r.status_code == 200, r.text
    rec = r.get_json()
    assert rec["points_redeemed"] == 10
    after = seller.api(f"/api/customers/{cust['id']}")["points"]
    assert after == cust["points"] - 10 + rec["points_earned"]


def test_too_many_points_rejected(seller):
    cust = seller.api("/api/customers/by-card/NIG0003")
    p = _cola(seller)
    seller.open_shift()
    r = seller.sell([{"product_id": p["id"], "qty": 1}],
                    payments=[{"method": "bonus", "amount": 10_000_000}],
                    customer_id=cust["id"])
    assert r.status_code == 400
    assert "ball" in r.get_json()["error"].lower() or "ball" in r.get_json()["error"]


def test_return_flow(seller):
    """Sotuv → qaytarish: hujjat manfiy, summa asl savdoga teng."""
    p = _cola(seller)
    cust = seller.api("/api/customers/by-card/NIG0002")
    seller.open_shift()
    sale = seller.sell([{"product_id": p["id"], "qty": 2}], customer_id=cust["id"]).get_json()

    cart = seller.api(f"/api/sales/{sale['id']}/cart")
    assert cart["items"][0]["qty"] == 2

    r = seller.c.post(f"/api/sales/{sale['id']}/refund",
                      json={"items": [{"product_id": p["id"], "qty": 2}],
                            "customer_id": cust["id"],
                            "payments": [{"method": "cash", "amount": sale["total"]}]},
                      headers={"X-CSRF-Token": seller.csrf})
    assert r.status_code == 200, r.text
    ret = r.get_json()
    assert ret["kind"] == "return"
    assert ret["number"].startswith("QAY")
    assert ret["total"] == pytest.approx(sale["total"], abs=1)


def test_return_more_than_bought_rejected(seller):
    p = _cola(seller)
    cust = seller.api("/api/customers/by-card/NIG0002")
    seller.open_shift()
    sale = seller.sell([{"product_id": p["id"], "qty": 2}], customer_id=cust["id"]).get_json()
    r = seller.c.post(f"/api/sales/{sale['id']}/refund",
                      json={"items": [{"product_id": p["id"], "qty": 5}],
                            "customer_id": cust["id"],
                            "payments": [{"method": "cash", "amount": sale["total"] * 2}]},
                      headers=admin_hdr(seller))
    assert r.status_code == 400
    assert "qaytarish mumkin" in r.get_json()["error"]


def test_refund_never_exceeds_original_sale(seller):
    """REGRESSIYA: chegirma bilan sotilgan mahsulot uchun ko'p pul qaytarilmasligi kerak.

    Coca-Cola 14 000 so'm, lekin mijozning 5% doimiy chegirmasi bilan u 13 300
    so'm to'laydi. Qaytarishda mijoz chegirmasi qayta qo'llanilmagani uchun
    avval 14 000 so'm qaytarilayotgan edi — korxona zarariga.
    """
    p = _cola(seller)
    cust = seller.api("/api/customers/by-card/NIG0002")     # 5% doimiy chegirma
    assert cust["discount_percent"] == 5
    seller.open_shift()

    prev = seller.api("/api/preview", "POST",
                      {"items": [{"product_id": p["id"], "qty": 1}], "customer_id": cust["id"]})
    paid = prev["total"]
    assert paid < p["price"], "mijoz chegirmasi hisobga olinmadi"

    sale = seller.sell([{"product_id": p["id"], "qty": 1}], customer_id=cust["id"]).get_json()
    assert sale["total"] == pytest.approx(paid)

    ret = seller.c.post(
        f"/api/sales/{sale['id']}/refund",
        json={"items": [{"product_id": p["id"], "qty": 1}], "customer_id": cust["id"],
              "payments": [{"method": "cash", "amount": paid}]},
        headers={"X-CSRF-Token": seller.csrf}).get_json()
    assert ret["total"] == pytest.approx(paid), \
        f"qaytarish {ret['total']} asl to'lov {paid} dan farq qiladi"
    assert ret["total"] < p["price"], "chegirma mijozga qaytarib berildi"


def test_return_requires_customer(admin):
    """require_customer_refund=1 — mijozsiz qaytarish taqiqlanadi."""
    admin.open_shift()
    p = admin.product("DC001")
    sale = admin.sell([{"product_id": p["id"], "qty": 1}]).get_json()
    r = admin.c.post(f"/api/sales/{sale['id']}/refund",
                     json={"items": [{"product_id": p["id"], "qty": 1}],
                           "payments": [{"method": "cash", "amount": sale["total"]}]},
                     headers=admin_hdr(admin))
    assert r.status_code == 400
    assert "mijoz" in r.get_json()["error"].lower()


def test_hold_and_resume(seller):
    """Pauza'dagi savdo: saqlanadi, ro'yxatdan topiladi, qayta tiklanadi."""
    p = _cola(seller)
    payload = {"items": [{"product_id": p["id"], "qty": 3}]}
    hid = seller.api("/api/held", "POST", {"name": "Test mijoz", "payload": payload})["id"]
    lst = seller.api("/api/held")
    assert any(h["id"] == hid and h["items_count"] == 1 for h in lst)

    got = seller.api(f"/api/held/{hid}")
    assert got["payload"]["items"][0]["qty"] == 3

    seller.open_shift()
    r = seller.sell([{"product_id": p["id"], "qty": 3}], held_id=hid)
    assert r.status_code == 200, r.text
    assert not any(h["id"] == hid for h in seller.api("/api/held"))


def test_discount_permissions(seller, cashier):
    """Chegirma foizi ruxsatga qarab tekshiriladi."""
    p = seller.product("DC001")
    seller.open_shift()
    r = seller.sell([{"product_id": p["id"], "qty": 1}], discount_percent=50)
    assert r.status_code == 403          # 10% dan ko'p — menejer ruxsati kerak

    pc = cashier.product("DC001")
    cashier.open_shift()
    r2 = cashier.sell([{"product_id": pc["id"], "qty": 1}], discount_percent=2)
    assert r2.status_code == 403          # kassirda discount.small yo'q


def test_price_override_permission(seller, cashier):
    p = seller.product("DC001")
    seller.open_shift()
    r = seller.sell([{"product_id": p["id"], "qty": 1, "price": 9000}], allow_price=True)
    assert r.status_code == 200, r.text
    assert r.get_json()["items"][0]["price"] == 9000

    pc = cashier.product("DC001")
    cashier.open_shift()
    r2 = cashier.sell([{"product_id": pc["id"], "qty": 1, "price": 100}], allow_price=True)
    assert r2.status_code == 403


def test_shift_open_close_and_x_report(seller):
    seller.open_shift(200000)
    cur = seller.api("/api/shift/current")
    assert cur and cur["status"] == "open"
    assert cur["opening_cash"] == 200000

    p = seller.product("DC001")
    seller.sell([{"product_id": p["id"], "qty": 1}],
                payments=[{"method": "cash", "amount": 14000}])

    cur = seller.api("/api/shift/current")
    assert cur["sales_count"] == 1
    assert cur["revenue"] == pytest.approx(14000)
    # kutilgan naqd = boshlang'ich + naqd tushum
    assert cur["expected_cash"] == pytest.approx(214000)

    closed = seller.api("/api/shift/close", "POST", {"counts": {"cash": 213500}})
    assert closed["status"] == "closed"
    assert closed["difference"] == pytest.approx(-500)

    assert seller.api("/api/shift/current") is None
    # ikkinchi marta yopib bo'lmaydi
    assert seller.post("/api/shift/close", json={"counts": {}}).status_code == 400


def test_double_shift_open_rejected(seller):
    seller.open_shift()
    r = seller.post("/api/shift/open", json={"opening_cash": 0})
    assert r.status_code == 400
    assert "ochiq smena" in r.get_json()["error"]


def admin_hdr(client):
    return {"X-CSRF-Token": client.csrf}
