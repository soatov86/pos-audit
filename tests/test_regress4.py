"""Ruxsat matritsasi va hisob-kitob regressiyalari (4-bosqich tekshiruvi).

Maqsad: API nuqtalari `pos/views/*` PAGES dagi sahifa ruxsatlari bilan mos
qolishini ta'minlash — avval bir qancha o'qish nuqtalari faqat login bilan
chiqar edi (`/api/po`, `/api/permissions`, `/api/customers/<id>`, pauza),
shuningdek `pos` ruxsati bo'lmagan omborchi `/api/sales` yozolardi.
"""
from __future__ import annotations

import pytest

# login, parol
ROLES = [("admin", "admin123"), ("manager", "manager123"), ("sotuvchi", "seller123"),
         ("kassir", "cashier123"), ("omborchi", "wh12345")]


def _client(app, login, password):
    c = app.test_client()
    c.get("/login")
    with c.session_transaction() as s:
        token = s.get("csrf", "")
    r = c.post("/login", data={"login": login, "password": password, "csrf_token": token})
    assert r.status_code in (200, 302), f"{login}: kirmadi ({r.status_code})"
    return c


@pytest.fixture()
def clients(app):
    return {login: _client(app, login, pw) for login, pw in ROLES}


def _csrf(c) -> dict:
    """Sessiya CSRF kaliti (xom test_client POST'lari uchun)."""
    return {"X-CSRF-Token": c.get("/api/bootstrap").get_json()["csrf"]}


# Sahifasi OCHIQ bo'lgan rol uchun API ham ochiq bo'lishi shart (UI buzilmasin).
MUST_BE_OPEN = {
    "admin": ["products", "stock", "categories", "suppliers", "po", "counts", "transfers",
              "promotions", "customers", "shifts", "permissions", "audit", "users",
              "dashboard", "sales", "stock/low", "held"],
    "manager": ["products", "stock", "categories", "suppliers", "po", "counts", "promotions",
                "customers", "shifts", "dashboard", "sales", "permissions", "audit", "users",
                "reports/top-products", "reports/by-payment", "reports/stock"],
    "sotuvchi": ["products", "stock", "categories", "customers", "shifts", "sales",
                 "bootstrap", "stock/low", "held"],
    "omborchi": ["products", "stock", "categories", "suppliers", "po", "counts", "transfers"],
    "kassir": ["products", "stock", "categories", "customers", "shifts", "sales",
               "bootstrap", "held"],
}

# Sahifasi YOPIQ bo'lgan rol uchun API ham yopiq bo'lishi shart.
MUST_BE_CLOSED = {
    "sotuvchi": ["users", "audit", "permissions", "po", "counts", "transfers", "promotions",
                 "settings", "dashboard", "reports/top-products"],
    "kassir": ["users", "audit", "permissions", "po", "counts", "transfers", "promotions",
               "settings", "dashboard"],
    "omborchi": ["users", "audit", "permissions", "promotions", "customers", "settings",
                 "dashboard", "reports/top-products", "held", "sales"],
}


@pytest.mark.parametrize("role", list(MUST_BE_OPEN))
def test_api_open_where_page_open(clients, role):
    c = clients[role]
    bad = [p for p in MUST_BE_OPEN[role]
           if c.get(f"/api/{p}?limit=3").status_code in (401, 403)]
    assert not bad, f"{role} uchun yopiq qolgan (UI buziladi): {bad}"


@pytest.mark.parametrize("role", list(MUST_BE_CLOSED))
def test_api_closed_where_page_closed(clients, role):
    c = clients[role]
    bad = [p for p in MUST_BE_CLOSED[role] if c.get(f"/api/{p}?limit=3").status_code == 200]
    assert not bad, f"{role} sahifasi yo'q bo'lim API'sini oladi: {bad}"


def test_warehouse_cannot_sell(app, clients):
    """`pos` ruxsati yo'q omborchi savdo yaratolmaydi (preview/held ham)."""
    c = clients["omborchi"]
    h = _csrf(c)
    prod = c.get("/api/products?limit=1").get_json()["items"][0]
    items = [{"product_id": prod["id"], "qty": 1}]
    assert c.post("/api/preview", json={"kind": "sale", "items": items},
                  headers=h).status_code == 403
    assert c.post("/api/sales", json={"kind": "sale", "items": items},
                  headers=h).status_code == 403
    assert c.post("/api/held", json={"items": items}, headers=h).status_code == 403


def test_supplier_contacts_hidden_from_products_only_role(clients):
    """Mahsulot ruxsati bor, buyurtma yo'q xodim yetkazib beruvchi telefonini olmaydi."""
    body = clients["sotuvchi"].get("/api/suppliers").get_json()
    assert body, "ro'yxat bo'sh — filtr noto'g'ri"
    for row in body:
        assert set(row) <= {"id", "name", "active", "cnt"}, sorted(row)
    full = clients["manager"].get("/api/suppliers").get_json()
    assert any("phone" in row for row in full), "buyurtma bo'limida telefon bo'lishi kerak"


def test_other_users_shift_report_hidden(login):
    """Kassir birovning smena X/Z hisobini (kassa yig'indisi) ko'ra olmaydi."""
    kassir = login("kassir", "cashier123")
    admin = login("admin", "admin123")
    admin.post("/api/shift/open", json={"opening_cash": 50000})
    rows = admin.api("/api/shifts?limit=50")
    foreign = next(r for r in rows if r.get("user_name") != "Tursunova Malika")
    r = kassir.get(f"/api/shift/{foreign['id']}/report/X")
    assert r.status_code == 403, r.get_data(as_text=True)
    # o'z smenasi esa ochiq
    kassir.post("/api/shift/open", json={"opening_cash": 10000})
    mine = kassir.api("/api/shifts?limit=50")
    assert mine and all(r["user_name"] == "Tursunova Malika" for r in mine), mine[:2]
    assert kassir.get(f"/api/shift/{mine[0]['id']}/report/X").status_code == 200


# ------------------------------------------------------------------ hisob-kitob
def _refund(admin, sale_id, items, customer_id=None):
    """Qaytarish (loyiha qoidasi: mijoz ko'rsatilishi shart)."""
    if customer_id is None:
        customer_id = admin.api("/api/customers?limit=1")[0]["id"]
    body = {"items": items, "customer_id": customer_id}
    r = admin.c.post(f"/api/sales/{sale_id}/refund", json=body,
                     headers={"X-CSRF-Token": admin.csrf})
    assert r.status_code == 200, r.get_data(as_text=True)
    return r.get_json()


def test_return_does_not_double_discount_and_tax(admin):
    """Qaytarishda chegirma/soliq hisobotda ikki barobar bo'lmasligi kerak.

    `sales`da return `total` manfiy, lekin `discount_total`/`tax_total` musbat
    yoziladi — hisobot ularni ayirib hisoblashi shart.
    """
    admin.open_shift()
    prod = admin.api("/api/products?limit=1")["items"][0]
    items = [{"product_id": prod["id"], "qty": 2, "discount": 1000}]
    sale = admin.j(admin.sell(items, discount_percent=0, manual_discount=500))
    assert sale["discount_total"] > 0 and sale["tax_total"] > 0
    today = __import__("datetime").date.today().isoformat()
    before = admin.api(f"/api/reports/kpis?from={today}&to={today}")["data"]
    assert before["discounts"] == pytest.approx(sale["discount_total"], abs=1)
    ret = _refund(admin, sale["id"], [{"product_id": prod["id"], "qty": 1}])
    assert ret["kind"] == "return"
    k = admin.api(f"/api/reports/kpis?from={today}&to={today}")["data"]
    # DB'da return `total` manfiy — darhol tekshiramiz: daromad kamayishi kerak.
    assert k["revenue"] < before["revenue"], (k["revenue"], before["revenue"])
    k = admin.api(f"/api/reports/kpis?from={today}&to={today}")["data"]
    # Qaytarish qo'shilgach chegirma/soliq OSHMASLIGI kerak (eski xato: 2 barobar).
    assert k["discounts"] < before["discounts"] + 1, (k["discounts"], before)
    assert k["taxes"] < before["taxes"] + 1, (k["taxes"], before)
    assert k["orders"] == 2 and k["returns"] == 1
    # O'rtacha chek ham return soniga bo'linmasligi kerak (faqat savdolar).
    assert k["avg_check"] == pytest.approx(before["avg_check"], abs=1), (
        k["avg_check"], before["avg_check"])


def test_top_products_qty_subtracts_returns(admin):
    """`abs(qty)` emas: qaytarilgan miqdor ayiriladi."""
    admin.open_shift()
    prod = admin.api("/api/products?limit=1")["items"][0]
    sale = admin.j(admin.sell([{"product_id": prod["id"], "qty": 4}]))
    _refund(admin, sale["id"], [{"product_id": prod["id"], "qty": 1}])
    today = __import__("datetime").date.today().isoformat()
    top = admin.api(f"/api/reports/top-products?from={today}&to={today}&limit=50")["data"]
    row = next((r for r in top if r["name"] == prod["name"]), None)
    assert row, f"top-products'da {prod['name']} yo'q"
    assert row["qty"] == pytest.approx(3.0), row


def test_kpi_stock_value_follows_location(admin):
    """Ombor qiymati tanlangan joy bo'yicha (bitta do'konga butun tarmoq emas)."""
    locs = admin.api("/api/bootstrap")["locations"]
    if len(locs) < 2:
        pytest.skip("ikkikinchi joy yo'q")
    today = __import__("datetime").date.today().isoformat()
    all_v = admin.api(f"/api/reports/kpis?from={today}&to={today}")["data"]["stock_value"]
    one_v = admin.api(f"/api/reports/kpis?from={today}&to={today}"
                      f"&location_id={locs[0]['id']}")["data"]["stock_value"]
    assert one_v < all_v, (one_v, all_v)


def test_tax_percent_minus_100_does_not_crash(admin):
    """Soliq foizi chegaradan chiqsa ham 500 (ZeroDivisionError) bo'lmasligi kerak."""
    admin.api("/api/settings", "POST", {"tax_percent": "-100"})
    admin.open_shift()
    prod = admin.api("/api/products?limit=1")["items"][0]
    r = admin.post("/api/preview", json={"kind": "sale",
                                         "items": [{"product_id": prod["id"], "qty": 1}]})
    assert r.status_code == 200, r.get_data(as_text=True)
