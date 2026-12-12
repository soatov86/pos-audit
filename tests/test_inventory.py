"""Ombor: qoldiq, xarid buyurtmasi, qabul qilish, inventarizatsiya, ko'chirish."""
from __future__ import annotations

import pytest


def stock_of(client, sku, loc=None):
    url = "/api/stock" + (f"?location_id={loc}" if loc else "")
    return next(x for x in client.api(url) if x["sku"] == sku)


def test_stock_list_has_prices_in_som(warehouse):
    row = stock_of(warehouse, "DC001")
    assert row["price"] == pytest.approx(14000.0)      # so'mda, tiyinda emas
    assert row["cost_price"] == pytest.approx(9500.0)
    assert row["qty"] > 0


def test_stock_adjust(warehouse):
    before = stock_of(warehouse, "DC001")["qty"]
    pid = stock_of(warehouse, "DC001")["id"]
    r = warehouse.api("/api/stock/adjust", "POST",
                      {"product_id": pid, "qty": 10, "kind": "receipt", "note": "test"})
    assert r["qty"] == pytest.approx(before + 10)

    r2 = warehouse.api("/api/stock/adjust", "POST",
                       {"product_id": pid, "set_qty": 5, "note": "sanoq"})
    assert r2["qty"] == pytest.approx(5)


def test_writeoff_kind_validated(warehouse):
    pid = stock_of(warehouse, "DC001")["id"]
    r = warehouse.post("/api/stock/adjust",
                       json={"product_id": pid, "qty": -1, "kind": "o'g'irlandi"})
    assert r.status_code == 400


def test_purchase_order_lifecycle(warehouse):
    p = stock_of(warehouse, "DC001")
    sup = warehouse.api("/api/suppliers")[0]
    loc = warehouse.api("/api/bootstrap")["location_id"]

    po_id = warehouse.api("/api/po", "POST", {
        "supplier_id": sup["id"], "location_id": loc,
        "expected_at": "2026-12-20", "note": "test buyurtma",
        "lines": [{"product_id": p["id"], "qty": 50, "unit_cost": 9000}],
    })["id"]

    po = warehouse.api(f"/api/po/{po_id}")
    assert po["status"] == "draft"
    assert len(po["lines"]) == 1
    assert po["lines"][0]["unit_cost"] == pytest.approx(9000.0)   # so'mda

    # qabul qilishdan oldin qoldiq o'zgarmaydi
    before = stock_of(warehouse, "DC001")["qty"]

    assert warehouse.api(f"/api/po/{po_id}/status", "POST", {"status": "sent"})["ok"]

    line_id = po["lines"][0]["id"]
    res = warehouse.api(f"/api/po/{po_id}/receive", "POST", {"received": {str(line_id): 50}})
    assert res["status"] == "received"
    assert res["positions"] == 1

    assert stock_of(warehouse, "DC001")["qty"] == pytest.approx(before + 50)
    # tannarx qabul qilishdan keyin yangilanadi
    assert stock_of(warehouse, "DC001")["cost_price"] == pytest.approx(9000.0)

    # qabul qilingan buyurtmani o'zgartirib bo'lmaydi
    r = warehouse.post("/api/po", json={"id": po_id, "lines": []})
    assert r.status_code == 400


def test_partial_receive_keeps_po_open(warehouse):
    p = stock_of(warehouse, "DC002")
    sup = warehouse.api("/api/suppliers")[0]
    loc = warehouse.api("/api/bootstrap")["location_id"]
    po_id = warehouse.api("/api/po", "POST", {
        "supplier_id": sup["id"], "location_id": loc,
        "lines": [{"product_id": p["id"], "qty": 20, "unit_cost": 7000}],
    })["id"]
    line_id = warehouse.api(f"/api/po/{po_id}")["lines"][0]["id"]
    res = warehouse.api(f"/api/po/{po_id}/receive", "POST", {"received": {str(line_id): 5}})
    assert res["status"] == "partial"
    po = warehouse.api(f"/api/po/{po_id}")
    assert po["lines"][0]["received_qty"] == 5


def test_po_requires_line(warehouse):
    sup = warehouse.api("/api/suppliers")[0]
    r = warehouse.post("/api/po", json={"supplier_id": sup["id"], "location_id": 1, "lines": []})
    assert r.status_code == 400


def test_stock_count_roundtrip(warehouse):
    loc = warehouse.api("/api/bootstrap")["location_id"]
    cid = warehouse.api("/api/counts", "POST",
                        {"location_id": loc, "note": "test sanoq"})["id"]
    cnt = warehouse.api(f"/api/counts/{cid}")
    assert cnt["status"] == "draft"
    assert cnt["lines"], "katalogdan sanoq qatorlari yaratilmadi"

    ln = next(l for l in cnt["lines"] if l["sku"] == "DC001")
    counted = ln["system_qty"] + 7
    warehouse.api("/api/counts", "POST", {"id": cid, "lines": [{"id": ln["id"],
                                                                "counted_qty": counted}]})
    res = warehouse.api(f"/api/counts/{cid}/post", "POST", {})
    assert res["changed"] == 1
    assert res["diff"] == pytest.approx(7)
    assert stock_of(warehouse, "DC001")["qty"] == pytest.approx(counted)

    # yopilgan sanoqni qayta yozib bo'lmaydi
    assert warehouse.post(f"/api/counts/{cid}/post", json={}).status_code == 400


def test_transfer_between_locations(warehouse):
    locs = warehouse.api("/api/bootstrap")["locations"]
    main, branch = locs[0]["id"], locs[2]["id"]
    p = stock_of(warehouse, "DC001", loc=main)

    before_from = p["qty"]
    before_to = stock_of(warehouse, "DC001", loc=branch)["qty"]

    tr = warehouse.api("/api/transfers", "POST", {
        "from_id": main, "to_id": branch,
        "lines": [{"product_id": p["id"], "qty": 5}],
    })["id"]

    assert warehouse.api(f"/api/transfers/{tr}/send", "POST", {})["ok"]
    assert stock_of(warehouse, "DC001", loc=main)["qty"] == pytest.approx(before_from - 5)
    # qabul qilinmagunicha qabul qiluvchiga tushmaydi
    assert stock_of(warehouse, "DC001", loc=branch)["qty"] == pytest.approx(before_to)

    assert warehouse.api(f"/api/transfers/{tr}/receive", "POST", {})["ok"]
    assert stock_of(warehouse, "DC001", loc=branch)["qty"] == pytest.approx(before_to + 5)

    # takror yuborib bo'lmaydi
    assert warehouse.post(f"/api/transfers/{tr}/send", json={}).status_code == 400


def test_transfer_same_location_rejected(warehouse):
    p = stock_of(warehouse, "DC001")
    r = warehouse.post("/api/transfers", json={
        "from_id": 1, "to_id": 1, "lines": [{"product_id": p["id"], "qty": 1}]})
    assert r.status_code == 400


def test_low_stock_report(warehouse):
    rows = warehouse.api("/api/stock/low")
    assert isinstance(rows, list)
    for r in rows:
        assert r["qty"] <= r["min_stock"]


def test_movements_recorded(admin):
    p = stock_of(admin, "DC001")
    mv = admin.api("/api/reports/movements?from=2000-01-01&to=2099-01-01&limit=500")
    assert mv["data"], "harakatlar hisoboti bo'sh"
    # hisobot mahsulot NOMINI qaytaradi (product_id emas)
    assert any(m["name"] == p["name"] for m in mv["data"])


def test_movements_report_needs_permission(warehouse):
    """Ombor hisobot ko'ra olmaydi — ruxsat tekshiruvi ishlashi kerak."""
    assert warehouse.get("/api/reports/movements").status_code == 403
