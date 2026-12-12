"""So'nggi tuzatilgan xatolarni tekshiruvchi skript (regressiya).

Har bir tuzatish uchun aniq takrorlash: xato qaytib kelsa — FAIL.
Ishga tushirish:  .venv\\Scripts\\python.exe tools\\verify_fixes2.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

from pos.app import create_app          # noqa: E402
from pos.seed import seed               # noqa: E402

FAILS: list[str] = []
OKS: list[str] = []


def ok(msg: str) -> None:
    OKS.append(msg)
    print(f"[OK]   {msg}")


def fail(msg: str) -> None:
    FAILS.append(msg)
    print(f"[FAIL] {msg}")


def check(cond: bool, msg: str) -> bool:
    (ok if cond else fail)(msg)
    return bool(cond)


TMP = Path(tempfile.mkdtemp(prefix="posverify_"))
DB = TMP / "pos.db"
seed(str(DB), history=False)
app = create_app(db_path=str(DB), testing=True)
app.config["TESTING"] = True


def login(user: str, pw: str):
    c = app.test_client()
    c.post("/login", data={"login": user, "password": pw})
    boot = c.get("/api/bootstrap").get_json()
    return c, boot["csrf"]


def hdr(csrf: str) -> dict:
    return {"X-CSRF-Token": csrf}


# ---------------------------------------------------------------- 1. aksiya summasi
c, t = login("admin", "admin123")
pid = c.get("/api/products?search=Olma").get_json()["items"][0]["id"]
r = c.post("/api/promotions", json={
    "name": "Test 2000 sum aksiya", "kind": "amount", "value": 2000,
    "min_amount": 0, "product_id": pid, "active": True, "priority": 1}, headers=hdr(t))
promo_id = r.get_json().get("id")
prev = c.post("/api/preview", json={"items": [{"product_id": pid, "qty": 1}]},
              headers=hdr(t)).get_json()
got = next((p["amount"] for p in prev.get("promotions", [])
            if p.get("id") == promo_id), 0)
# 2 000 so'mlik aksiya 2 000 so'm chegirma berishi kerak (1000 marta emas)
check(abs(got - 2000) <= 1, f"aksiya 'amount' qiymati so'mda hisoblandi (chegirma {got})")
c.delete(f"/api/promotions/{promo_id}")

# ---------------------------------------------------------------- 2. o'zini bloklash
me = [u for u in c.get("/api/users").get_json() if u["login"] == "admin"][0]
r = c.post("/api/users", json={"id": me["id"], "login": "admin", "name": me["name"],
                               "role": "admin", "active": False})
check(r.status_code == 400, f"admin o'zini bloklay olmaydi ({r.status_code})")
still = [u for u in c.get("/api/users").get_json() if u["id"] == me["id"]][0]
check(still["active"] == 1, "blok urinishidan keyin admin akkaunti faol (yozuv qaytarilgan)")

# ---------------------------------------------------------------- 3. dashboard ruxsati
s, ts = login("sotuvchi", "seller123")
check(s.get("/api/dashboard").status_code == 403, "sotuvchi /api/dashboard ko'ra olmaydi")
check(s.get("/admin/dashboard").status_code == 403, "sotuvchi /admin/dashboard kira olmaydi")
check(c.get("/api/dashboard").status_code == 200, "admin /api dashboardi ishlaydi")

# ---------------------------------------------------------------- 4. pauza (held) IDOR
k, tk = login("kassir", "cashier123")
hid = s.post("/api/held", json={"name": "Sotuvchi pauzasi",
                                "payload": {"items": []}}, headers=hdr(ts)).get_json()["id"]
check(k.get(f"/api/held/{hid}").status_code == 403, "kassir begona pauzani o'qiy olmaydi")
check(k.delete(f"/api/held/{hid}", headers=hdr(tk)).status_code == 403,
      "kassir begona pauzani o'chira olmaydi")
check(s.get(f"/api/held/{hid}").status_code == 200, "egasi o'z pauzasini o'qiydi")
# begona held_id bilan savdo qilib uni o'chirish ham bloklanadi
k.post("/api/shift/open", json={"opening_cash": 0}, headers=hdr(tk))
prod = s.get("/api/products?limit=1").get_json()["items"][0]
r = k.post("/api/sales", json={"kind": "sale", "items": [{"product_id": prod["id"], "qty": 1}],
                               "payments": [{"method": "cash", "amount": 10 ** 9}],
                               "held_id": hid}, headers=hdr(tk))
check(r.status_code in (400, 403), f"begona held_id bilan savdo rad etildi ({r.status_code})")
check(s.get(f"/api/held/{hid}").status_code == 200, "begona urinishdan keyin pauza saqlangan")

# ---------------------------------------------------------------- 5. smena farqi (karta)
s2, ts2 = login("sotuvchi", "seller123")
s2.post("/api/shift/open", json={"opening_cash": 100000}, headers=hdr(ts2))
p = s2.get("/api/products?limit=1").get_json()["items"][0]
price = s2.post("/api/preview", json={"items": [{"product_id": p["id"], "qty": 1}]},
                headers=hdr(ts2)).get_json()["total"]
r = s2.post("/api/sales", json={"kind": "sale", "items": [{"product_id": p["id"], "qty": 1}],
                                "payments": [{"method": "card", "amount": price}]},
            headers=hdr(ts2))
check(r.status_code == 200, f"karta savdosi ({r.status_code})")
z = s2.post("/api/shift/close", json={"counts": {"cash": 100000, "card": price}},
            headers=hdr(ts2)).get_json()
check(abs(z["difference"]) < 0.01,
      f"karta sanoq hisobga olindi, farq {z['difference']} (0 bo'lishi kerak)")

# ---------------------------------------------------------------- 6. sozlama tekshiruvi
r = c.post("/api/settings", json={"tax_percent": "abc"}, headers=hdr(t))
check(r.status_code == 400, f"sozlamada noto'g'ri son rad etiladi ({r.status_code})")
r = c.post("/api/settings", json={"tax_percent": "15"}, headers=hdr(t))
check(r.status_code == 200, "to'g'ri sozlama saqlanadi")

# ---------------------------------------------------------------- 7. ortiqcha qabul
w, tw = login("omborchi", "wh12345")
sup = w.get("/api/suppliers").get_json()
sid = sup[0]["id"] if sup else None
locs = w.get("/api/bootstrap").get_json()["locations"]
po = w.post("/api/po", json={"supplier_id": sid, "location_id": locs[0]["id"],
                             "lines": [{"product_id": p["id"], "qty": 10, "unit_cost": 1000}]},
            headers=hdr(tw)).get_json()["id"]
line = w.get(f"/api/po/{po}").get_json()["lines"][0]
w.post(f"/api/po/{po}/receive", json={"received": {str(line["id"]): 10}}, headers=hdr(tw))
r = w.post(f"/api/po/{po}/receive", json={"received": {str(line["id"]): 99}}, headers=hdr(tw))
po2 = w.get(f"/api/po/{po}").get_json()
rec = po2["lines"][0]["received_qty"]
check(rec <= 10 + 1e-9, f"qayta qabulda buyurtmadan ortiq qabul qilinmadi (received={rec})")

# ---------------------------------------------------------------- 8. open redirect
c2 = app.test_client()
r = c2.post("/login?next=//evil.example.com/x", data={"login": "admin", "password": "admin123"})
loc = r.headers.get("Location", "")
check(r.status_code == 302 and "evil.example.com" not in loc,
      f"login dan keyin tashqi manzilga yo'naltirilmaydi ({loc})")

# ---------------------------------------------------------------- 9. pulli chegirma ruxsati
k2, tk2 = login("kassir", "cashier123")
k2.post("/api/shift/open", json={"opening_cash": 0}, headers=hdr(tk2))
r = k2.post("/api/sales", json={"kind": "sale",
                                "items": [{"product_id": p["id"], "qty": 1, "discount": 500}],
                                "payments": [{"method": "cash", "amount": 10 ** 9}]},
            headers=hdr(tk2))
check(r.status_code == 403, f"ruxsatsiz qator chegirmasi rad etildi ({r.status_code})")
r = k2.post("/api/sales", json={"kind": "sale", "items": [{"product_id": p["id"], "qty": 1}],
                                "manual_discount": 500,
                                "payments": [{"method": "cash", "amount": 10 ** 9}]},
            headers=hdr(tk2))
check(r.status_code == 403, f"ruxsatsiz umumiy pulli chegirma rad etildi ({r.status_code})")

# ---------------------------------------------------------------- 10. location_id xatosi
r = c.get("/api/reports/sales-by-day?location_id=abc", headers=hdr(t))
check(r.status_code == 400, f"noto'g'ri location_id 500 emas, 400 beradi ({r.status_code})")

shutil.rmtree(TMP, ignore_errors=True)
print()
print(f"YAKUN: {len(OKS)} OK, {len(FAILS)} FAIL")
if FAILS:
    for f in FAILS:
        print("  FAIL:", f)
    sys.exit(1)
print("BARCHASI OK")
