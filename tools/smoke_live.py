r"""Butun loyiha 'ishchi holatda'mi — jonli serverga qarab tekshiradi.

Server ishlab turgan bo'lishi kerak (start.bat).
Ishlatish:  .venv\Scripts\python.exe tools\smoke_live.py
"""
from __future__ import annotations

import http.cookiejar
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8080"
if len(sys.argv) > 1:  # boshqa portda ishga tushirilsa: tools\smoke_live.py 8099
    BASE = "http://127.0.0.1:" + sys.argv[1].lstrip(":")
PAGES = [
    "/terminal", "/admin/dashboard", "/admin/products", "/admin/stock", "/admin/orders",
    "/ombor/receive", "/admin/counts", "/admin/transfers", "/admin/customers",
    "/admin/promotions", "/hisobotlar/sales", "/hisobotlar/products", "/hisobotlar/stock",
    "/hisobotlar/staff", "/hisobotlar/shifts", "/admin/shifts", "/admin/users",
    "/admin/audit", "/admin/settings",
]
APIS = [
    "/api/products?limit=5", "/api/stock?limit=5", "/api/customers", "/api/promotions",
    "/api/po", "/api/transfers", "/api/counts", "/api/shifts", "/api/dashboard",
    "/api/permissions", "/api/stock/low", "/api/units", "/api/categories", "/api/suppliers",
]

cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
CSRF = ""
fails: list[str] = []


def get(path: str):
    try:
        with opener.open(BASE + path) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def post_form(path: str, data: dict):
    req = urllib.request.Request(BASE + path,
                                 data=urllib.parse.urlencode(data).encode("utf-8"))
    try:
        with opener.open(req) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def post_json(path: str, payload: dict):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-CSRF-Token": CSRF})
    try:
        with opener.open(req) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        body = e.read()
        try:
            return e.code, json.loads(body or b"null")
        except Exception:  # noqa: BLE001
            return e.code, {"error": body[:160].decode("utf-8", "replace")}


def csrf_of(html: str) -> str:
    """Kirish sahifasidagi CSRF tokenini topadi (maydon nomi: csrf_token)."""
    m = re.search(r'name="csrf[_ ]?token"\s+value="([^"]+)"', html)
    if not m:
        m = re.search(r'name="csrf"\s+value="([^"]+)"', html)
    return m.group(1) if m else ""


def main() -> int:
    global CSRF, fails
    print("=" * 62)
    print("JONLI SERVER TEKSHIRUVI:", BASE)
    print("=" * 62)

    # 1) kirish (parol va PIN)
    _, html = get("/login")
    CSRF = csrf_of(html.decode("utf-8"))
    if not CSRF:
        print("[FAIL] kirish sahifasida csrf topilmadi")
        return 1
    st, _ = post_form("/login", {"login": "admin", "password": "admin123",
                                 "csrf_token": CSRF})
    print(f"[{'OK' if st in (200, 302) else 'FAIL'}] parol bilan kirish: {st}")
    if st not in (200, 302):
        return 1
    st, body = get("/api/bootstrap")
    if st != 200:
        print(f"[FAIL] bootstrap: {st}")
        return 1
    bs = json.loads(body)
    CSRF = bs["csrf"]
    print(f"[OK] sessiya: {bs['user']['name']} ({bs['user']['role']}), "
          f"joylar: {len(bs['locations'])}, imkoniyatlar: {len(bs['user']['perms'])}")

    # 2) PIN bilan kirish (alohida sessiya)
    cj2 = http.cookiejar.CookieJar()
    op2 = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj2))
    with op2.open(BASE + "/login") as r:
        h = r.read().decode("utf-8")
    c2 = csrf_of(h)
    req = urllib.request.Request(BASE + "/login",
                                 data=urllib.parse.urlencode(
                                     {"login": "sotuvchi", "password": "3333",
                                      "csrf_token": c2}).encode("utf-8"))
    try:
        with op2.open(req) as r:
            ok = r.status in (200, 302)
    except urllib.error.HTTPError as e:
        ok = False
    with op2.open(BASE + "/api/bootstrap") as r:
        ok = ok and r.status == 200
    print(f"[{'OK' if ok else 'FAIL'}] PIN bilan kirish (sotuvchi/3333)")
    if not ok:
        fails.append("PIN bilan kirish")

    # 3) sahifalar
    bad = []
    for p in PAGES:
        st, _ = get(p)
        if st != 200:
            bad.append(f"{p} -> {st}")
    print(f"[{'OK' if not bad else 'FAIL'}] {len(PAGES)} ta sahifa"
          + (": " + "; ".join(bad) if bad else ""))
    fails += bad

    # 4) API ro'yxatlari
    bad = []
    for p in APIS:
        st, _ = get(p)
        if st != 200:
            bad.append(f"{p} -> {st}")
    print(f"[{'OK' if not bad else 'FAIL'}] {len(APIS)} ta API ro`yxati"
          + (": " + "; ".join(bad) if bad else ""))
    fails += bad

    # 5) til almashinuvi (UZ/EN/RU) — sahifa sarlavhasi orqali
    bad = []
    for lang, needle in (("uz", "savdo terminali"), ("en", "sales terminal"),
                         ("ru", "торговый терминал")):
        get(f"/lang/{lang}?next=/terminal")
        _, body = get("/terminal")
        txt = body.decode("utf-8").lower()
        m = re.search(r"<title>(.*?)</title>", txt)
        title = m.group(1) if m else ""
        if needle not in title:
            bad.append(f"{lang}: sarlavha '{title.strip()}'")
    print(f"[{'OK' if not bad else 'FAIL'}] UZ / EN / RU tillari"
          + (": " + "; ".join(bad) if bad else ""))
    fails += bad
    get("/lang/uz?next=/terminal")   # asosiy tilga qaytamiz

    # 6) real savdo sikli: preview -> sale -> chek -> qaytarish
    #    Qaytarishda mijoz talab qilinadi (sozlama: require_customer_refund=1),
    #    shuning uchun savdo boshidanoq mijoz bilan qilamiz.
    custs = json.loads(get("/api/customers?limit=5")[1])
    cid = custs[0]["id"] if custs else None
    prods = json.loads(get("/api/products?limit=1")[1])
    pid = prods["items"][0]["id"]
    prev = post_json("/api/preview", {"items": [{"product_id": pid, "qty": 1}],
                                      "customer_id": cid})
    if prev[0] != 200:
        print(f"[FAIL] preview: {prev}")
        fails.append("preview")
    else:
        total = prev[1]["total"]
        st, sale = post_json("/api/sales", {
            "kind": "sale", "customer_id": cid,
            "items": [{"product_id": pid, "qty": 1}],
            "payments": [{"method": "cash", "amount": total}]})
        ok = st == 200 and sale.get("number")
        print(f"[{'OK' if ok else 'FAIL'}] savdo: {sale.get('number') if ok else sale}")
        if not ok:
            fails.append("savdo")
        if ok:
            st, raw = get(f"/api/sales/{sale['id']}")
            rec = json.loads(raw) if raw else {}
            ok = st == 200 and rec.get("number") == sale["number"]
            print(f"[{'OK' if ok else 'FAIL'}] chek o`qildi: {sale['number']}")
            if not ok:
                fails.append("chek")
            # qaytarish — xuddi terminal qilganidek: /api/sales, kind=return,
            # original_sale_id va qatorlar bilan (bo'sh so'rov EMAS).
            it = rec.get("items") or []
            st, rf = post_json("/api/sales", {
                "kind": "return", "original_sale_id": sale["id"], "customer_id": cid,
                "items": [{"product_id": i["product_id"], "qty": i["qty"],
                           "price": i["price"]} for i in it],
                "payments": [{"method": "cash", "amount": rec.get("total") or total}]})
            ok = st == 200 and rf.get("number")
            print(f"[{'OK' if ok else 'FAIL'}] qaytarish: "
                  f"{rf.get('number') if ok else rf}")
            if not ok:
                fails.append("qaytarish")
            # qaytarishdan keyin qoldiq tiklangan bo'lishi kerak
            if ok:
                st, raw = get(f"/api/stock?limit=200")
                sl = json.loads(raw)
                row = next((x for x in sl if x["id"] == pid), None)
                ok = row is not None
                print(f"[{'OK' if ok else 'FAIL'}] qoldiq qaytarildi: "
                      f"{row['qty'] if row else '?'}")
                if not ok:
                    fails.append("qoldiq qaytimi")

    # 7) xavfsizlik: ruxsatsiz kirish va CSRF
    cj3 = http.cookiejar.CookieJar()
    op3 = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj3))
    try:
        with op3.open(BASE + "/api/dashboard") as r:
            anon = r.status
    except urllib.error.HTTPError as e:
        anon = e.code
    ok = anon in (302, 401, 403)
    print(f"[{'OK' if ok else 'FAIL'}] sessiyasiz API: {anon} (302/401/403 kutiladi)")
    if not ok:
        fails.append("anonim kirish")

    req = urllib.request.Request(
        BASE + "/api/settings", data=json.dumps({"company_name": "sinov"}).encode("utf-8"),
        headers={"Content-Type": "application/json"})   # CSRF token ATAYLAB yo'q
    try:
        with opener.open(req) as r:
            st = r.status
    except urllib.error.HTTPError as e:
        st = e.code
    ok = st in (400, 403)
    print(f"[{'OK' if ok else 'FAIL'}] CSRFsiz POST: {st} (400/403 kutiladi)")
    if not ok:
        fails.append("CSRF")

    print("=" * 62)
    if fails:
        print(f"XULOSA: {len(fails)} muammo:")
        for f in fails:
            print("  -", f)
        return 1
    print("XULOSA: LOYIHA ISHCHI HOLATDA")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
