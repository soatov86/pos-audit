"""Parallel so'rov (race condition) va tranzaksiya butunligi testlari.

Eski holatda: ulanish autocommit rejimida edi va hujjat raqami
`SELECT MAX(...)` + INSERT orqali olinar edi — ikki parallel so'rov bir xil
raqamni olib, UNIQUE columni buzilardi yoki ballar bir-birining ustiga
yozilib qolardi.
"""
from __future__ import annotations

import threading

import pytest


def _sell(client, sku, customer_id=None):
    """Bir savdo qiladi. Muvaffaqiyatsiz bo'lsa (qoldiq tugashi) status qaytaradi."""
    p = client.product(sku)
    prev = client.api("/api/preview", "POST", {"items": [{"product_id": p["id"], "qty": 1}]})
    payload = {"kind": "sale", "items": [{"product_id": p["id"], "qty": 1}],
               "payments": [{"method": "cash", "amount": prev["total"]}]}
    if customer_id:
        payload["customer_id"] = customer_id
    return client.c.post("/api/sales", json=payload,
                         headers={"X-CSRF-Token": client.csrf})


def test_concurrent_sales_get_unique_numbers(seller):
    """Parallel savdolar bir xil chek raqamini olmasligi kerak."""
    seller.open_shift()
    results: list = []
    lock = threading.Lock()

    def worker():
        r = _sell(seller, "DC001")
        body = r.get_json() if r.is_json else {}
        with lock:
            results.append((r.status_code, body.get("number")))

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    ok = [(code, num) for code, num in results if code == 200]
    assert ok, f"hech bir savdo yozilmadi: {results}"
    numbers = [num for _, num in ok]
    assert len(numbers) == len(set(numbers)), f"takrorlangan chek raqami: {numbers}"


def test_concurrent_points_do_not_get_lost(admin, seller):
    """Ballarni parallel o'zgartirishda qo'shilgan ballar yo'qolmasligi kerak."""
    cid = admin.api("/api/customers", "POST", {"name": "Poyga mijoz",
                                               "card_number": "POYG0001"})["id"]
    start = admin.api(f"/api/customers/{cid}")["points"]

    def worker():
        admin.api(f"/api/customers/{cid}/points", "POST", {"points": 10, "note": "p"})

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    end = admin.api(f"/api/customers/{cid}")["points"]
    assert end == start + 80, f"ballar yo'qoldi: {start} -> {end} (kutilgan {start + 80})"


def test_concurrent_documents_get_unique_numbers(warehouse):
    """Parallel hujjat yaratishda raqam takrorlanmasligi kerak.

    Eski holat: raqam `SELECT ... ORDER BY ... LIMIT 1` + INSERT orqali
    olinar, tranzaksiya yo'q edi — parallel so'rovlar bir xil raqamni olib
    `UNIQUE constraint failed: purchase_orders.number` berar edi.
    """
    loc = warehouse.api("/api/bootstrap")["locations"][0]["id"]
    pid = warehouse.api("/api/products?limit=1")["items"][0]["id"]
    results: list = []
    lock = threading.Lock()

    def worker():
        r = warehouse.post("/api/po", json={
            "supplier_id": None, "location_id": loc,
            "lines": [{"product_id": pid, "qty": 5, "unit_cost": 100}]})
        with lock:
            results.append((r.status_code, r.get_data(as_text=True)[:120]))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    bad = [x for x in results if x[0] != 200]
    assert not bad, f"parallel hujjat yaratishda xatolar: {bad}"
    # barcha hujjatlar saqlangan: soni urinishlar soniga teng
    assert len(warehouse.api("/api/po")) >= 8


def test_failed_transfer_leaves_no_partial_document(warehouse):
    """Ko'chirish yuborishda qoldiq yetmasa — YARIM hujjat qolmasligi kerak.

    Ikki qatorli ko'chirish: BIRINCHI qator qoldig'i yetarli, IKKINCHISI
    yetarli emas. Tranzaksiya bo'lmasa birinchi qator qoldig'i ayirib
    qo'yilgan holda qolardi (bug'lonmagan yozuvlar).
    """
    locs = warehouse.api("/api/bootstrap")["locations"]
    src, dst = locs[0]["id"], locs[1]["id"]
    prods = warehouse.api("/api/stock?limit=200")
    good = next(x for x in prods if x["qty"] >= 1)
    bad = next(x for x in prods if x is not good)
    before_good = good["qty"]

    tr_id = warehouse.api("/api/transfers", "POST", {
        "from_id": src, "to_id": dst,
        "lines": [{"product_id": good["id"], "qty": 1},
                  {"product_id": bad["id"], "qty": bad["qty"] + 500}]})["id"]
    r = warehouse.post(f"/api/transfers/{tr_id}/send", json={})
    assert r.status_code == 400, r.text

    # hujjat "draft" holatida qolgan bo'lishi kerak (yuborilmagan)
    row = next((t for t in warehouse.api("/api/transfers") if t["id"] == tr_id), None)
    assert row is not None and row["status"] == "draft", f"holat: {row and row['status']}"
    # birinchi qator qoldig'i ham TEGILMAGAN bo'lishi shart (ROLLBACK bo'lgan)
    after = next(x for x in warehouse.api("/api/stock?limit=200") if x["id"] == good["id"])
    assert after["qty"] == pytest.approx(before_good), (
        f"yarim hujjat: qoldiq {before_good} -> {after['qty']}")


def test_pin_is_stored_hashed(admin, post_login):
    """PIN bazada oddiy matn bo'lib qolmasligi kerak."""
    uid = admin.api("/api/users", "POST", {
        "login": "pinhash", "name": "Pin Hash", "password": "parol123",
        "role": "seller", "pin": "4321"})["id"]
    from pos.db import connect, is_hashed
    conn = connect(admin.c.application.config["DB_PATH"])
    try:
        stored = conn.execute("SELECT pin FROM users WHERE id = ?", (uid,)).fetchone()[0]
    finally:
        conn.close()
    assert is_hashed(stored), f"PIN hashlanmagan: {str(stored)[:20]}..."
    # hashlangan PIN bilan terminalga kirish ishlaydi
    c = admin.c.application.test_client()
    r = post_login(c, "pinhash", "4321")
    assert r.status_code in (200, 302)
    assert c.get("/api/bootstrap").status_code == 200
