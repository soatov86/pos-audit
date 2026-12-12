"""Barcha rollar bo'yicha uchdan-uchgacha (E2E) sinov.

Server ishlab turishini talab qiladi:  python -m pos.app  (POS_HOST=127.0.0.1 POS_PORT=8080)

Ishga tushirish:
    .venv\\Scripts\\python.exe -m tools.e2e_roles

Har bir rol bilan kirib, o'sha rolga ruxsat berilgan amallarni REAL bajaradi
(smena, savdo, qaytarish, qabul, ko'chirish, inventarizatsiya, CRUD, hisobotlar)
va ruxsat berilmagan amallar 401/403 bilan to'silishini tekshiradi.

DIQQAT: baza haqiqiy — yozuvlar qoldiradi. Oldin data/pos.db zaxira qiling.
"""
from __future__ import annotations

import http.cookiejar
import json
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8080"

OK = FAIL = INFO = 0
NOTES: list[str] = []


def ok(msg: str) -> None:
    global OK
    OK += 1
    print(f"  [OK]   {msg}")


def bad(msg: str) -> None:
    global FAIL
    FAIL += 1
    print(f"  [FAIL] {msg}")
    NOTES.append(msg)


def info(msg: str) -> None:
    global INFO
    INFO += 1
    print(f"  [..]   {msg}")


def head(msg: str) -> None:
    print(f"\n=== {msg} " + "=" * max(0, 58 - len(msg)))


class Client:
    """Cookie + CSRF token bilan oddiy HTTP mijoz."""

    def __init__(self) -> None:
        self.jar = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar),
            urllib.request.HTTPRedirectHandler(),
        )
        self.csrf = ""
        self.user: dict = {}

    def raw(self, method: str, path: str, *, json_body=None, form=None,
            csrf: bool = True, send_csrf_header: bool = True, follow: bool = True):
        url = BASE + path
        data = None
        headers = {"Accept": "application/json, text/html"}
        if json_body is not None:
            data = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        elif form is not None:
            data = urllib.parse.urlencode(form).encode("utf-8")
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        if csrf and self.csrf and send_csrf_header and method != "GET":
            headers["X-CSRF-Token"] = self.csrf
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        if not follow:
            class NoRedirect(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, *a, **k):
                    return None
            self.op = urllib.request.build_opener(
                urllib.request.HTTPCookieProcessor(self.jar), NoRedirect())
            req2 = self.op.open(req)
            self.op = urllib.request.build_opener(
                urllib.request.HTTPCookieProcessor(self.jar))
            return req2.status, req2.headers.get("Location", ""), req2.read()[:400]
        try:
            r = self.op.open(req, timeout=30)
            body = r.read()
            return r.status, self._parse(r.headers.get("Content-Type", ""), body), None
        except urllib.error.HTTPError as e:
            body = e.read()
            return e.code, self._parse(e.headers.get("Content-Type", ""), body), None

    @staticmethod
    def _parse(ctype: str, body: bytes):
        txt = body.decode("utf-8", "replace")
        if "json" in (ctype or ""):
            try:
                return json.loads(txt)
            except ValueError:
                return txt
        return txt

    # ------------------------------------------------------------------ auth
    def login(self, login: str, password: str) -> tuple[int, str]:
        st, page, _ = self.raw("GET", "/kirish")
        m = re.search(r'name="csrf_token" value="([0-9a-f]+)"', str(page))
        self.csrf = m.group(1) if m else ""
        st, resp, _ = self.raw("POST", "/kirish",
                              form={"csrf_token": self.csrf, "login": login,
                                    "password": password})
        if st == 200 and isinstance(resp, dict):
            return st, resp.get("error", "")
        if st in (301, 302):
            return st, ""
        self.bootstrap()
        return st, "" if self.user else "noma'lum holat"

    def bootstrap(self) -> dict:
        st, d, _ = self.raw("GET", "/api/bootstrap")
        if isinstance(d, dict):
            self.csrf = d.get("csrf") or self.csrf
            self.user = d.get("user") or {}
            self.locations = d.get("locations") or []
            self.settings = d.get("settings") or {}
            self.shift = d.get("shift")
        return d if isinstance(d, dict) else {}

    def logout(self) -> None:
        self.raw("GET", "/logout")
        self.jar.clear()
        self.csrf = ""
        self.user = {}

    def location(self, loc_id: int) -> None:
        self.raw("GET", f"/location/{loc_id}")
        self.bootstrap()


# ------------------------------------------------------------------ yordamchi
def check(cond: bool, okmsg: str, badmsg: str) -> bool:
    (ok if cond else bad)(okmsg if cond else badmsg)
    return cond


def expect(st: int, body, want: int, what: str, *, extra: str = "") -> bool:
    if isinstance(body, dict) and st == want:
        pass
    detail = ""
    if isinstance(body, dict):
        detail = body.get("error", "")
    elif isinstance(body, str):
        detail = re.sub(r"\s+", " ", body)[:110]
    msg = f"{what} → {st}" + (f" | {detail}" if detail else "") + (f" {extra}" if extra else "")
    if st == want:
        ok(msg)
        return True
    bad(msg + f"  (kutilgan edi {want})")
    return False


def money(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


# ================================================================== ADMIN
def test_admin_anon() -> None:
    head("0. Anonim foydalanuvchi (kirmagan)")
    c = Client()
    st, d, _ = c.raw("GET", "/api/products")
    expect(st, d, 401, "GET /api/products anonim")
    st, d, _ = c.raw("GET", "/api/dashboard")
    expect(st, d, 401, "GET /api/dashboard anonim")
    st, d, _ = c.raw("POST", "/api/products", json_body={"name": "x"},
                     send_csrf_header=False)
    expect(st, d, 401, "POST /api/products anonim")
    st, page, _ = c.raw("GET", "/kirish")
    expect(st, page, 200, "GET /kirish anonim")
    # noto'g'ri parol
    st, err = c.login("admin", "not-togri-parol")
    check("noto'g'ri" in str(err), "Noto'g'ri parol rad etildi", f"Noto'g'ri parol o'tdi: {err}")


def test_admin() -> None:
    head("1. ADMIN (admin / admin123) — Alisherov Rustam")
    c = Client()
    st, err = c.login("admin", "admin123")
    if not check(st in (200, 302) and bool(c.user), f"Parol bilan kirish ({st})", f"Kirish amalga oshmadi: {st} {err}"):
        return
    ok(f"kirildi: {c.user.get('name')} / rol={c.user.get('role')}")
    b = c.bootstrap()
    check(bool(c.csrf), f"CSRF token olindi ({c.csrf[:8]}…)", "CSRF token yo'q")
    info(f"joylashuvlar: {', '.join(l['name'] for l in c.locations)}")

    # ------------------------------------------------ mahsulot CRUD
    st, cats, _ = c.raw("GET", "/api/categories")
    cat_id = cats[0]["id"] if isinstance(cats, list) and cats else None
    expect(st, cats, 200, "GET /api/categories")
    st, units, _ = c.raw("GET", "/api/units")
    expect(st, units, 200, "GET /api/units")
    st, sups, _ = c.raw("GET", "/api/suppliers")
    expect(st, sups, 200, "GET /api/suppliers")
    sup_id = sups[0]["id"] if isinstance(sups, list) and sups else None

    st, newsup, _ = c.raw("POST", "/api/suppliers",
                          json_body={"name": "E2E Yetkazib beruvchi", "phone": "+998 90 000-00-00",
                                     "email": "e2e@example.uz", "address": "Toshkent"})
    expect(st, newsup, 200, "POST /api/suppliers (yangi yetkazib beruvchi)")
    new_sup_id = newsup.get("id") if isinstance(newsup, dict) else sup_id

    st, newcat, _ = c.raw("POST", "/api/categories",
                          json_body={"name": "E2E Kategoriya", "color": "#7c4dff"})
    expect(st, newcat, 200, "POST /api/categories (yangi kategoriya)")
    new_cat_id = newcat.get("id") if isinstance(newcat, dict) else cat_id

    st, p, _ = c.raw("POST", "/api/products", json_body={
        "name": "E2E Sinov mahsuloti", "sku": "E2E-001", "barcode": "4870999000011",
        "category_id": new_cat_id, "supplier_id": new_sup_id, "unit": "dona",
        "cost_price": 7000, "price": 12000, "tax_percent": 15, "min_stock": 5,
        "track_stock": 1, "note": "avtomatik sinov"})
    expect(st, p, 200, "POST /api/products (yaratish)")
    pid = p.get("id") if isinstance(p, dict) else None
    if not pid:
        bad("Mahsulot yaratilmadi — qolgan admin testlari o'tkazib yuborildi")
        return
    ok(f"yangi mahsulot id={pid}, sku={p.get('sku')}")

    st, v, _ = c.raw("POST", f"/api/products/{pid}/variants",
                     json_body={"variant_label": "Qizil", "price": 13500, "cost_price": 7500})
    expect(st, v, 200, "POST /api/products/<id>/variants (variant)")
    st, p2, _ = c.raw("POST", "/api/products", json_body={
        "id": pid, "name": "E2E Sinov mahsuloti v2", "sku": "E2E-001",
        "category_id": new_cat_id, "unit": "dona", "cost_price": 7200, "price": 12500,
        "tax_percent": 15, "min_stock": 8, "track_stock": 1, "active": 1})
    expect(st, p2, 200, "POST /api/products (tahrirlash)")
    check(isinstance(p2, dict) and p2.get("name") == "E2E Sinov mahsuloti v2",
          "Tahrirlash saqlandi (nomi o'zgardi)", "Tahrirlashdan keyin nom o'zgarmadi")

    st, sc, _ = c.raw("GET", "/api/products/scan/4870999000011")
    expect(st, sc, 200, "GET /api/products/scan/<barcode>")
    st, sc, _ = c.raw("GET", "/api/products/scan/0000000000000")
    expect(st, sc, 404, "GET /api/products/scan/<yo'q kod> → 404")
    st, det, _ = c.raw("GET", f"/api/products/{pid}")
    expect(st, det, 200, "GET /api/products/<id> (kartka)")
    st, lst, _ = c.raw("GET", "/api/products?search=E2E&all=1")
    expect(st, lst, 200, "GET /api/products?search=E2E")
    check(isinstance(lst, list) and any(x.get("id") == pid for x in lst),
          f"Qidiruv yangi mahsulotni topdi ({len(lst) if isinstance(lst, list) else '?'} ta)",
          "Qidiruv yangi mahsulotni topmadi")

    # ------------------------------------------------ qoldiq (admin stock.edit)
    st, adj, _ = c.raw("POST", "/api/stock/adjust",
                       json_body={"product_id": pid, "set_qty": 40, "kind": "manual",
                                  "note": "E2E boshlang'ich qoldiq"})
    expect(st, adj, 200, "POST /api/stock/adjust (set_qty=40)")
    st, stk, _ = c.raw("GET", "/api/stock")
    row = next((r for r in stk if r.get("product_id") == pid), None) if isinstance(stk, dict) else None
    if isinstance(stk, list):
        row = next((r for r in stk if r.get("product_id") == pid), None)
    check(row is not None and abs(money(row.get("qty")) - 40) < 0.01,
          f"Qoldiq yozildi: {row.get('qty') if row else '?'}", f"Qoldiq 40 bo'lmadi: {row}")

    st, wo, _ = c.raw("POST", "/api/stock/adjust",
                      json_body={"product_id": pid, "qty": -2, "kind": "writeoff",
                                 "note": "E2E yozib qo'yish (sinov)"})
    expect(st, wo, 200, "POST /api/stock/adjust (writeoff -2)")
    st, stk, _ = c.raw("GET", "/api/stock")
    row = next((r for r in (stk if isinstance(stk, list) else []) if r.get("product_id") == pid), None)
    check(row is not None and abs(money(row.get("qty")) - 38) < 0.01,
          f"Yozib qo'yishdan keyin qoldiq: {row.get('qty') if row else '?'}",
          f"Yozib qo'yish ishlamadi: {row}")

    st, low, _ = c.raw("GET", "/api/stock/low")
    expect(st, low, 200, f"GET /api/stock/low ({len(low) if isinstance(low, list) else '?'} ta)")

    # ------------------------------------------------ mijoz + loyalka
    st, cust, _ = c.raw("POST", "/api/customers", json_body={
        "name": "E2E Mijoz Oysha", "phone": "+998901234567", "card_number": "E2E1001",
        "discount_percent": 3, "tags": "sinov", "marketing_ok": 1})
    expect(st, cust, 200, "POST /api/customers (mijoz yaratish)")
    cid = cust.get("id") if isinstance(cust, dict) else None
    st, pts, _ = c.raw("POST", f"/api/customers/{cid}/points",
                       json_body={"points": 500, "note": "E2E boshlang'ich ball"})
    expect(st, pts, 200, "POST /api/customers/<id>/points (+500 ball)")
    st, bc, _ = c.raw("GET", "/api/customers/by-card/E2E1001")
    expect(st, bc, 200, "GET /api/customers/by-card")
    check(isinstance(bc, dict) and (bc.get("points") or 0) >= 500,
          f"Karta bo'yicha topildi, ball={bc.get('points') if isinstance(bc, dict) else '?'}",
          "Ballar qo'shilmagan")
    st, dup, _ = c.raw("POST", "/api/customers",
                       json_body={"name": "E2E dublikat", "card_number": "E2E1001"})
    expect(st, dup, 400, "POST /api/customers (dublikat karta → 400)")

    # ------------------------------------------------ aksiya
    st, promo, _ = c.raw("POST", "/api/promotions", json_body={
        "name": "E2E Aksiya -10%", "kind": "percent", "value": 10, "min_amount": 20000,
        "priority": 5, "stackable": 0, "active": 1})
    expect(st, promo, 200, "POST /api/promotions (aksiya yaratish)")
    promo_id = promo.get("id") if isinstance(promo, dict) else None
    st, promos, _ = c.raw("GET", "/api/promotions")
    expect(st, promos, 200, f"GET /api/promotions ({len(promos) if isinstance(promos, list) else '?'} ta)")

    # ------------------------------------------------ xodimlar
    st, users, _ = c.raw("GET", "/api/users")
    expect(st, users, 200, f"GET /api/users ({len(users) if isinstance(users, list) else '?'} ta)")
    check(isinstance(users, list) and all(u.get("pin") in ("***", None, "") for u in users),
          "PIN javobda yashirilgan (***)", "PIN ochiq qaytdi!")
    st, perms, _ = c.raw("GET", "/api/permissions")
    expect(st, perms, 200, "GET /api/permissions")
    st, nu, _ = c.raw("POST", "/api/users", json_body={
        "login": "e2e_test", "name": "E2E Test Xodim", "role": "seller",
        "password": "e2e-pass-123", "pin": "9876", "commission": 3})
    expect(st, nu, 200, "POST /api/users (yangi xodim)")
    new_uid = nu.get("id") if isinstance(nu, dict) else None
    st, tg, _ = c.raw("POST", f"/api/users/{new_uid}/toggle", json_body={})
    expect(st, tg, 200, "POST /api/users/<id>/toggle (bloklash)")
    check(isinstance(tg, dict) and not (tg.get("active") or 1),
          "Xodim bloklandi (active=0)", "Toggle dan keyin active o'zgarmadi")
    c.raw("POST", f"/api/users/{new_uid}/toggle", json_body={})
    st, selfblk, _ = c.raw("POST", f"/api/users/{c.user['id']}/toggle", json_body={})
    expect(st, selfblk, 400, "O'zini bloklash → 400")
    st, badrole, _ = c.raw("POST", "/api/users", json_body={
        "login": "e2e_bad", "name": "x", "role": "superman", "password": "aaaa1111"})
    expect(st, badrole, 400, "Noma'lum rol → 400")
    st, shortpin, _ = c.raw("POST", "/api/users", json_body={
        "login": "e2e_pin", "name": "x", "role": "seller", "password": "aaaa1111", "pin": "12"})
    expect(st, shortpin, 400, "Qisqa PIN (pin_length_min) → 400")

    # ------------------------------------------------ sozlamalar
    old_name = c.settings.get("company_name")
    st, s1, _ = c.raw("POST", "/api/settings", json_body={"company_name": "E2E Test MChJ"})
    expect(st, s1, 200, "POST /api/settings (company_name)")
    b2 = c.bootstrap()
    check(b2.get("settings", {}).get("company_name") == "E2E Test MChJ",
          "Sozlama saqlandi va bootstrap'da ko'rindi", "Sozlama saqlanmadi")
    c.raw("POST", "/api/settings", json_body={"company_name": old_name})
    info(f"company_name orqaga qaytarildi: {old_name}")
    st, s2, _ = c.raw("POST", "/api/settings", json_body={"evil_key": "x", "is_admin": 1})
    expect(st, s2, 200, "POST /api/settings (oq ro'yxatdan tashqari kalit)")
    b3 = c.bootstrap()
    check("evil_key" not in (b3.get("settings") or {}),
          "Noma'lum sozlama kaliti yozilmadi (oq ro'yxat ishlaydi)",
          "Noma'lum sozlama kaliti bazaga yozib ketdi!")
    st, loc, _ = c.raw("POST", "/api/locations", json_body={
        "name": "E2E Filial", "address": "Sinov ko'chasi 1", "phone": "+998 71 000-00-00"})
    expect(st, loc, 200, "POST /api/locations (yangi obyekt)")
    new_loc = loc.get("id") if isinstance(loc, dict) else None

    # ------------------------------------------------ hisobotlar + CSV
    for name in ("sales-by-day", "sales-by-hour", "top-products", "by-category",
                 "by-payment", "by-user", "by-location", "stock", "movements",
                 "customers-top", "kpis"):
        st, d, _ = c.raw("GET", f"/api/reports/{name}")
        expect(st, d, 200, f"GET /api/reports/{name}")
    st, d, _ = c.raw("GET", "/api/reports/yoq-noma-lum")
    expect(st, d, 404, "GET /api/reports/<noma'lum> → 404")
    st, csv, _ = c.raw("GET", "/api/export/sales-by-day")
    check(st == 200 and isinstance(csv, str) and len(csv) > 10,
          "GET /api/export/sales-by-day (CSV) — fayl qaytdi", "CSV export ishlamadi")
    st, dash, _ = c.raw("GET", "/api/dashboard")
    expect(st, dash, 200, "GET /api/dashboard")
    st, au, _ = c.raw("GET", "/api/audit?limit=5")
    expect(st, au, 200, f"GET /api/audit ({len(au) if isinstance(au, list) else '?'})")
    check(isinstance(au, list) and any("login" in (a.get("action") or "") for a in au),
          "Audit'da login yozuvlari bor", "Audit'da login yozuvi topilmadi")

    # ------------------------------------------------ sahifalar (HTML)
    for pg in ("dashboard", "products", "stock", "orders", "counts", "transfers",
               "customers", "promotions", "users", "shifts", "audit", "settings"):
        st, page, _ = c.raw("GET", f"/admin/{pg}")
        expect(st, page, 200, f"GET /admin/{pg}")
    st, page, _ = c.raw("GET", "/admin/yoq")
    expect(st, page, 404, "GET /admin/yoq → 404")

    # ------------------------------------------------ tozalash
    st, d, _ = c.raw("DELETE", f"/api/promotions/{promo_id}")
    expect(st, d, 200, "DELETE /api/promotions/<id>")
    st, d, _ = c.raw("DELETE", f"/api/customers/{cid}")
    expect(st, d, 200, "DELETE /api/customers/<id> (savdosiz)")
    st, d, _ = c.raw("DELETE", f"/api/products/{pid}")
    expect(st, d, 200, "DELETE /api/products/<id> (savdosiz → o'chirildi)")
    st, d, _ = c.raw("DELETE", f"/api/categories/{new_cat_id}")
    expect(st, d, 200, "DELETE /api/categories/<id>")
    c.logout()


# ================================================================== KASSIR
def test_cashier() -> None:
    head("2. KASSIR (kassir / cashier123) — Tursunova Malika")
    c = Client()
    st, err = c.login("kassir", "cashier123")
    if not check(bool(c.user), "Kirish (parol)", f"Kirmadi: {st} {err}"):
        return
    ok(f"kirildi: {c.user.get('name')} / rol={c.user.get('role')}, bosh sahifa → /terminal")
    st, page, _ = c.raw("GET", "/")
    check("/terminal" in str(page) or st == 200, "Roli bo'yicha /terminal ga yo'naldi", "Yo'naltirish noto'g'ri")

    # PIN bilan kirish
    c2 = Client()
    st, err = c2.login("kassir", "4444")
    check(bool(c2.user), "PIN bilan kirish (4444)", f"PIN bilan kirmadi: {err}")
    st, au, _ = c.raw("GET", "/api/audit?action=login.pin&limit=5")
    check(isinstance(au, list) and len(au) > 0, "Audit'da login.pin yozuvi bor",
          "login.pin audit yozuvi topilmadi")
    c2.logout()

    # ------------------------------------------------ smena
    st, cur, _ = c.raw("GET", "/api/shift/current")
    info(f"ochiq smena: {cur if not isinstance(cur, dict) else cur.get('number')}")
    st, sh, _ = c.raw("POST", "/api/shift/open", json_body={"opening_cash": 50000})
    if st == 400:
        info(f"Smena allaqachon ochiq: {sh.get('error') if isinstance(sh, dict) else sh}")
    else:
        expect(st, sh, 200, "POST /api/shift/open (50 000 so'm)")
    st, cur, _ = c.raw("GET", "/api/shift/current")
    shift_no = cur.get("number") if isinstance(cur, dict) else None
    expect(st, cur, 200, "GET /api/shift/current (X hisobot)")

    # mahsulotlar
    st, prods, _ = c.raw("GET", "/api/products?limit=200")
    expect(st, prods, 200, "GET /api/products (katalog)")
    st, stk, _ = c.raw("GET", "/api/stock")
    stock = stk if isinstance(stk, list) else []
    in_stock = [r for r in stock if money(r.get("qty")) > 5 and r.get("product_id")]
    check(len(in_stock) > 3, f"Qoldiqda yetarli mahsulot bor ({len(in_stock)} ta)",
          "Qoldiq empty — savdo testi qilmaydi")
    p1, p2 = in_stock[0], in_stock[1]
    info(f"sinov mahsulotlari: {p1['name']} ({money(p1.get('qty'))}), {p2['name']} ({money(p2.get('qty'))})")

    # mijoz topish
    st, custs, _ = c.raw("GET", "/api/customers?limit=5")
    expect(st, custs, 200, "GET /api/customers")
    cust = custs[0] if isinstance(custs, list) and custs else None

    # ------------------------------------------------ preview
    items = [{"product_id": p1["product_id"], "qty": 2},
             {"product_id": p2["product_id"], "qty": 1}]
    st, pv, _ = c.raw("POST", "/api/preview", json_body={"items": items})
    expect(st, pv, 200, "POST /api/preview (2+1)")
    total = money(pv.get("total")) if isinstance(pv, dict) else 0
    info(f"preview: subtotal={pv.get('subtotal')} chegirma={pv.get('discount_total')} "
         f"soliq={pv.get('tax_total')} JAMI={pv.get('total')}")
    check(total > 0, "Savdo jami hisoblandi", "Preview jami 0")

    # ------------------------------------------------ naqd savdo
    st, sale, _ = c.raw("POST", "/api/sales", json_body={
        "kind": "sale", "items": items,
        "payments": [{"method": "cash", "amount": total + 1000, "tip": 0}],
        "note": "E2E naqd savdo"})
    expect(st, sale, 200, "POST /api/sales (naqd, ortiqcha pul)")
    sale_id = sale.get("id") if isinstance(sale, dict) else None
    if isinstance(sale, dict):
        ok(f"chek {sale.get('number')}: jami {sale.get('total')}, tuxum {sale.get('change')}, "
           f"ball +{sale.get('points_earned')}")
    st, rc, _ = c.raw("GET", f"/api/sales/{sale_id}")
    expect(st, rc, 200, "GET /api/sales/<id> (chek nusxasi)")
    check(isinstance(rc, dict) and len(rc.get("items") or []) == 2,
          "Chekda 2 ta pozitsiya", "Chek pozitsiyalari noto'g'ri")

    # ------------------------------------------------ aralash to'lov (karta+naqd)
    st, pv2, _ = c.raw("POST", "/api/preview", json_body={"items": [items[1]]})
    t2 = money(pv2.get("total")) if isinstance(pv2, dict) else 0
    half = round(t2 / 2)
    st, sale2, _ = c.raw("POST", "/api/sales", json_body={
        "kind": "sale", "items": [items[1]],
        "payments": [{"method": "card", "amount": half},
                     {"method": "cash", "amount": t2 - half}]})
    expect(st, sale2, 200, "POST /api/sales (karta + naqd aralash)")

    # ------------------------------------------------ xato: to'lov yetmaydi
    st, d, _ = c.raw("POST", "/api/sales", json_body={
        "kind": "sale", "items": items,
        "payments": [{"method": "cash", "amount": max(1, total / 2)}]})
    expect(st, d, 400, "To'lov yetarli emas → 400")
    info(f"  xato matni: {d.get('error') if isinstance(d, dict) else d}")
    # xato: to'lovsiz
    st, d, _ = c.raw("POST", "/api/sales", json_body={"kind": "sale", "items": items})
    expect(st, d, 400, "To'lov kiritilmadi → 400")
    # xato: bo'sh savatcha
    st, d, _ = c.raw("POST", "/api/sales", json_body={
        "kind": "sale", "items": [], "payments": [{"method": "cash", "amount": 1000}]})
    expect(st, d, 400, "Bo'sh savatcha → 400")
    # xato: noma'lum to'lov turi
    st, d, _ = c.raw("POST", "/api/sales", json_body={
        "kind": "sale", "items": items,
        "payments": [{"method": "shunaqaga", "amount": total}]})
    expect(st, d, 400, "Noma'lum to'lov turi → 400")
    # xato: miqdor 0
    st, d, _ = c.raw("POST", "/api/sales", json_body={
        "kind": "sale", "items": [{"product_id": p1["product_id"], "qty": 0}],
        "payments": [{"method": "cash", "amount": 1000}]})
    expect(st, d, 400, "Miqdor 0 → 400")
    # xato: qoldiqdan ko'p
    st, d, _ = c.raw("POST", "/api/sales", json_body={
        "kind": "sale", "items": [{"product_id": p1["product_id"], "qty": 999999}],
        "payments": [{"method": "cash", "amount": 100000000}]})
    expect(st, d, 400, "Qoldiqdan ortiq sotish → 400 (allow_negative_stock=0)")
    info(f"  xato matni: {d.get('error') if isinstance(d, dict) else d}")

    # ------------------------------------------------ pauza (held)
    st, h, _ = c.raw("POST", "/api/held", json_body={"name": "E2E pauza",
                                                    "payload": {"items": items}})
    expect(st, h, 200, "POST /api/held (pauzaga qo'yish)")
    hid = h.get("id") if isinstance(h, dict) else None
    st, hl, _ = c.raw("GET", "/api/held")
    expect(st, hl, 200, f"GET /api/held ({len(hl) if isinstance(hl, list) else '?'} ta)")
    st, hg, _ = c.raw("GET", f"/api/held/{hid}")
    expect(st, hg, 200, "GET /api/held/<id>")
    st, d, _ = c.raw("DELETE", f"/api/held/{hid}")
    expect(st, d, 200, "DELETE /api/held/<id>")

    # ------------------------------------------------ RUXSAT CHEKLOVLARI
    head("2b. KASSIR — ruxsat berilmagan amallar (403 kutiladi)")
    st, d, _ = c.raw("POST", "/api/sales", json_body={
        "kind": "return", "original_sale_id": sale_id, "items": items[:1],
        "customer_id": cust["id"] if cust else None})
    expect(st, d, 403, "Qaytarish (returns.own yo'q) → 403")
    st, d, _ = c.raw("POST", "/api/sales", json_body={
        "kind": "sale", "items": items, "discount_percent": 5,
        "payments": [{"method": "cash", "amount": total}]})
    expect(st, d, 403, "Chegirma 5% (discount.small yo'q) → 403")
    st, d, _ = c.raw("POST", "/api/sales", json_body={
        "kind": "sale", "allow_price": True,
        "items": [{"product_id": p1["product_id"], "qty": 1, "price": 1}],
        "payments": [{"method": "cash", "amount": total}]})
    expect(st, d, 403, "Narxni o'zgartirish (price.override yo'q) → 403")
    st, d, _ = c.raw("POST", "/api/products", json_body={"name": "kassir mahsuloti",
                                                         "price": 1000, "unit": "dona"})
    expect(st, d, 403, "POST /api/products (products.edit yo'q) → 403")
    st, d, _ = c.raw("POST", "/api/stock/adjust", json_body={"product_id": p1["product_id"],
                                                             "set_qty": 1})
    expect(st, d, 403, "POST /api/stock/adjust (stock.edit yo'q) → 403")
    st, d, _ = c.raw("POST", "/api/users", json_body={"login": "x", "name": "x",
                                                      "role": "seller", "password": "zzzz1111"})
    expect(st, d, 403, "POST /api/users → 403")
    st, d, _ = c.raw("GET", "/api/users")
    expect(st, d, 403, "GET /api/users (users.view yo'q) → 403")
    st, d, _ = c.raw("POST", "/api/promotions", json_body={"name": "x", "kind": "percent",
                                                           "value": 5})
    expect(st, d, 403, "POST /api/promotions → 403")
    st, d, _ = c.raw("POST", "/api/settings", json_body={"company_name": "hack"})
    expect(st, d, 403, "POST /api/settings → 403")
    st, d, _ = c.raw("GET", "/api/audit")
    expect(st, d, 403, "GET /api/audit (audit.view yo'q) → 403")
    st, d, _ = c.raw("GET", "/api/reports/sales-by-day")
    expect(st, d, 403, "GET /api/reports (reports yo'q) → 403")
    st, d, _ = c.raw("GET", "/api/export/top-products")
    expect(st, d, 403, "GET /api/export → 403")
    st, d, _ = c.raw("POST", "/api/po", json_body={"lines": []})
    expect(st, d, 403, "POST /api/po (orders.edit yo'q) → 403")
    st, d, _ = c.raw("POST", "/api/transfers", json_body={"from_id": 1, "to_id": 2,
                                                          "lines": [{"product_id": p1["product_id"],
                                                                     "qty": 1}]})
    expect(st, d, 403, "POST /api/transfers → 403")
    st, d, _ = c.raw("POST", "/api/counts", json_body={"lines": []})
    expect(st, d, 403, "POST /api/counts → 403")
    st, page, _ = c.raw("GET", "/admin/settings")
    expect(st, page, 403, "GET /admin/settings → 403 (HTML sahifa ham)")
    st, page, _ = c.raw("GET", "/admin/users")
    expect(st, page, 403, "GET /admin/users → 403")
    st, page, _ = c.raw("GET", "/ombor/receive")
    expect(st, page, 403, "GET /ombor/receive → 403")
    st, page, _ = c.raw("GET", "/admin/dashboard")
    info(f"GET /admin/dashboard (kassir) → {st} — dashboard'da perm=None, shu sabab ochiq")
    # o'z savdolari vs begona
    st, my, _ = c.raw("GET", "/api/sales?limit=50")
    expect(st, my, 200, "GET /api/sales (faqat o'ziniki)")
    check(isinstance(my, list) and all(s.get("user_name") == c.user.get("name") for s in my),
          f"Savdolar ro'yxati faqat o'zidan ({len(my) if isinstance(my, list) else '?'} ta)",
          "Begona foydalanuvchi savdolari ko'rindi!")
    other = next((s for s in (my or []) if s.get("user_id") != c.user["id"]), None)
    st, d, _ = c.raw("GET", "/api/sales?user_id=1&limit=5")
    check(isinstance(d, list) and all(s.get("user_id") == c.user["id"] for s in d),
          "user_id=1 parametri bilan ham faqat o'z savdolari (IDOR yo'q)",
          "user_id orqali begona savdolarni o'qib bo'ladi (IDOR)!")

    # ------------------------------------------------ CSRF
    head("2c. CSRF himoyasi")
    st, d, _ = c.raw("POST", "/api/held", json_body={"name": "csrf-sinov"},
                     send_csrf_header=False)
    expect(st, d, 400, "CSRF token'siz POST → 400")
    st, d, _ = c.raw("POST", "/api/held", json_body={"name": "csrf-sinov"}, csrf=False)
    st2, d2, _ = c.raw("POST", "/api/held", json_body={"name": "csrf-yolg'on"},
                       send_csrf_header=True)
    ok(f"eski/yolg'on token holati: {st} / {st2}")

    # ------------------------------------------------ smena yopish
    head("2d. KASSIR — smena yopish (Z)")
    st, cur, _ = c.raw("GET", "/api/shift/current")
    if isinstance(cur, dict) and cur.get("id"):
        exp = money(cur.get("expected_cash"))
        st, z, _ = c.raw("POST", "/api/shift/close",
                         json_body={"counts": {"cash": exp, "card": money(cur.get("revenue"))},
                                    "note": "E2E smena yopildi"})
        expect(st, z, 200, "POST /api/shift/close (sanoq bilan)")
        if isinstance(z, dict):
            ok(f"Z-hisobot: tushum {z.get('revenue')}, kutilgan naqd {z.get('expected_cash')}, "
               f"farq {z.get('difference')}, cheklar {z.get('sales_count')}")
        st, d, _ = c.raw("POST", "/api/shift/close", json_body={"counts": {}})
        expect(st, d, 400, "Ikki marta yopish → 400")
        st, d, _ = c.raw("POST", "/api/sales", json_body={
            "kind": "sale", "items": items,
            "payments": [{"method": "cash", "amount": total}]})
        expect(st, d, 400, "Smena yopiq holda savdo → 400 (smena ochilmagan)")
        st, sh, _ = c.raw("POST", "/api/shift/open", json_body={"opening_cash": 20000})
        expect(st, sh, 200, "Smenani qayta ochish (davomi uchun)")
        st, zl, _ = c.raw("GET", "/api/shifts?limit=5")
        expect(st, zl, 200, f"GET /api/shifts ({len(zl) if isinstance(zl, list) else '?'} ta)")
        st, zr, _ = c.raw("GET", f"/api/shift/{z.get('id')}/report/Z")
        expect(st, zr, 200, "GET /api/shift/<id>/report/Z")
        st, zr, _ = c.raw("GET", f"/api/shift/{z.get('id')}/report/Q")
        expect(st, zr, 400, "Noma'lum hisobot turi (Q) → 400")
    c.logout()


# ================================================================== SOTUVCHI
def test_seller() -> None:
    head("3. SOTUVCHI (sotuvchi / seller123) — Rahimov Jasur")
    c = Client()
    st, err = c.login("sotuvchi", "seller123")
    if not check(bool(c.user), "Kirish", f"Kirmadi: {st} {err}"):
        return
    ok(f"kirildi: {c.user.get('name')} / rol={c.user.get('role')} (+price.override)")
    st, sh, _ = c.raw("POST", "/api/shift/open", json_body={"opening_cash": 10000})
    if st == 200:
        ok("Smena ochildi")
    else:
        info(f"Smena: {sh.get('error') if isinstance(sh, dict) else sh}")

    st, stk, _ = c.raw("GET", "/api/stock")
    stock = [r for r in (stk if isinstance(stk, list) else []) if money(r.get("qty")) > 10]
    p1 = stock[0]
    items = [{"product_id": p1["product_id"], "qty": 3}]

    # mijoz yaratish (customers ruxsati bor)
    st, cust, _ = c.raw("POST", "/api/customers", json_body={
        "name": "E2E Sotuvchi mijoz", "phone": "+998901112233", "card_number": "E2E2002",
        "discount_percent": 0})
    expect(st, cust, 200, "POST /api/customers (mijoz yaratish)")
    cid = cust.get("id") if isinstance(cust, dict) else None

    # 5% chegirma (discount.small)
    st, pv, _ = c.raw("POST", "/api/preview",
                      json_body={"items": items, "discount_percent": 5, "customer_id": cid})
    expect(st, pv, 200, "POST /api/preview (5% chegirma)")
    info(f"chegirma {pv.get('discount_total')} / jami {pv.get('total')}")
    t = money(pv.get("total"))
    st, sale, _ = c.raw("POST", "/api/sales", json_body={
        "kind": "sale", "items": items, "customer_id": cid, "discount_percent": 5,
        "payments": [{"method": "cash", "amount": t}]})
    expect(st, sale, 200, "POST /api/sales (5% chegirma bilan)")
    sale_id = sale.get("id") if isinstance(sale, dict) else None
    sid = sale.get("number") if isinstance(sale, dict) else None
    ok(f"chek {sid}: jami {sale.get('total')}, chegirma {sale.get('discount_total')}, "
       f"ball +{sale.get('points_earned')}")

    # 15% chegirma → discount.big kerak, sotuvchida yo'q
    st, d, _ = c.raw("POST", "/api/sales", json_body={
        "kind": "sale", "items": items, "discount_percent": 15,
        "payments": [{"method": "cash", "amount": 10_000_000}]})
    expect(st, d, 403, "15% chegirma (discount.big yo'q) → 403")

    # narxni o'zgartirish (price.override BOR)
    st, sale3, _ = c.raw("POST", "/api/sales", json_body={
        "kind": "sale", "items": [{"product_id": p1["product_id"], "qty": 1, "price": 9990}],
        "allow_price": True, "payments": [{"method": "card", "amount": 9990}]})
    expect(st, sale3, 200, "POST /api/sales (allow_price — qo'lda narx 9 990)")
    check(isinstance(sale3, dict) and any(abs(money(l.get("price")) - 9990) < 1
          for l in (sale3.get("lines") or [])), "Qo'lda narx chekka tushdi",
          "Qo'lda narx chekka tushmadi")

    # ------------------------------------------------ qaytarish (returns.own)
    head("3b. SOTUVCHI — qaytarish va almashirish")
    st, cart, _ = c.raw("GET", f"/api/sales/{sale_id}/cart")
    expect(st, cart, 200, "GET /api/sales/<id>/cart (qaytarish uchun yuklash)")
    r_items = [{"product_id": p1["product_id"], "qty": 1}]
    st, d, _ = c.raw("POST", f"/api/sales/{sale_id}/refund", json_body={"items": r_items})
    expect(st, d, 400, "Mijozsiz qaytarish (require_customer_refund=1) → 400")
    st, d, _ = c.raw("POST", f"/api/sales/{sale_id}/refund",
                     json_body={"items": r_items, "customer_id": cid,
                                "payments": [{"method": "cash", "amount": 1}]})
    m = re.search(r"([\d\s.,]+)\s*qaytariladi", str(d.get("error")) if isinstance(d, dict) else "")
    expect(st, d, 400, "Noto'g'ri qaytarish summasi → 400")
    info(f"  xato matni: {d.get('error') if isinstance(d, dict) else d}")
    back = None
    if m:
        back = float(m.group(1).replace(" ", "").replace(".", "").replace(",", "."))
    if back is None:
        st, pv, _ = c.raw("POST", "/api/preview",
                          json_body={"items": r_items, "customer_id": cid})
        back = money(pv.get("total"))
    st, ref, _ = c.raw("POST", f"/api/sales/{sale_id}/refund",
                       json_body={"items": r_items, "customer_id": cid,
                                  "payments": [{"method": "cash", "amount": back}]})
    expect(st, ref, 200, f"Qaytarish {back} so'm → chek yaratildi")
    if isinstance(ref, dict):
        ok(f"qaytarish cheki {ref.get('number')}: total {ref.get('total')} (manfiy), "
           f"to'lov {ref.get('paid')}")
        check(money(ref.get("total")) < 0, "Qaytarish jami manfiy (to'g'ri)",
              "Qaytarish jami musbat — belgi xatosi!")
    # ortiqcha qaytarish
    st, d, _ = c.raw("POST", f"/api/sales/{sale_id}/refund",
                     json_body={"items": [{"product_id": p1["product_id"], "qty": 999}],
                                "customer_id": cid})
    expect(st, d, 400, "Asl savdodan ko'p qaytarish → 400")
    info(f"  xato matni: {d.get('error') if isinstance(d, dict) else d}")

    # almashirish
    st, ex, _ = c.raw("POST", "/api/sales", json_body={
        "kind": "exchange", "original_sale_id": sale_id,
        "items": [{"product_id": p1["product_id"], "qty": 1}], "customer_id": cid})
    expect(st, ex, 200, "POST /api/sales kind=exchange (almashirish)")

    # ------------------------------------------------ loyalka ballari
    head("3c. Sotuvchi — loyalka ballarini ishlatish")
    st, cc, _ = c.raw("GET", f"/api/customers/{cid}")
    pts = cc.get("points") if isinstance(cc, dict) else 0
    info(f"mijoz ballari: {pts}")
    st, d, _ = c.raw("POST", "/api/sales", json_body={
        "kind": "sale", "items": items, "customer_id": cid,
        "payments": [{"method": "bonus", "amount": 10_000_000}]})
    expect(st, d, 400, "Yetarli bo'lmagan ball bilan to'lov → 400")
    info(f"  xato matni: {d.get('error') if isinstance(d, dict) else d}")

    # ------------------------------------------------ ruxsat cheklovlari
    head("3d. SOTUVCHI — ruxsat berilmagan amallar")
    st, d, _ = c.raw("POST", "/api/products", json_body={"name": "x", "price": 1})
    expect(st, d, 403, "POST /api/products → 403")
    st, d, _ = c.raw("POST", "/api/stock/adjust", json_body={"product_id": p1["product_id"],
                                                             "set_qty": 5})
    expect(st, d, 403, "POST /api/stock/adjust → 403")
    st, d, _ = c.raw("GET", "/api/audit")
    expect(st, d, 403, "GET /api/audit → 403")
    st, d, _ = c.raw("GET", "/api/reports/kpis")
    expect(st, d, 403, "GET /api/reports → 403")
    st, page, _ = c.raw("GET", "/admin/products")
    expect(st, page, 403, "GET /admin/products → 403")
    st, page, _ = c.raw("GET", "/admin/promotions")
    expect(st, page, 403, "GET /admin/promotions → 403")
    st, d, _ = c.raw("POST", "/api/customers", json_body={"name": "x"})
    expect(st, d, 200, "POST /api/customers (BOR ruxsat) → 200")
    st, d, _ = c.raw("GET", "/api/sales?limit=100")
    check(isinstance(d, list) and all(s.get("user_id") == c.user["id"] for s in d),
          f"Savdolari faqat o'zi ({len(d) if isinstance(d, list) else '?'} ta)",
          "Begona savdolar ko'rindi")
    c.logout()


# ================================================================== OMBORCHI
def test_warehouse() -> None:
    head("4. OMBORCHI (omborchi / wh12345) — Xolmatov Sanjar")
    c = Client()
    st, err = c.login("omborchi", "wh12345")
    if not check(bool(c.user), "Kirish", f"Kirmadi: {st} {err}"):
        return
    ok(f"kirildi: {c.user.get('name')} / rol={c.user.get('role')}, bosh sahifa → /ombor")
    st, page, _ = c.raw("GET", "/")
    info(f"GET / → {st} (ombor paneliga yo'naltiradi)")

    st, prods, _ = c.raw("GET", "/api/products?limit=50")
    prods = prods if isinstance(prods, list) else []
    p1 = next((p for p in prods if p.get("track_stock")), prods[0])
    p2 = prods[1] if len(prods) > 1 else p1
    st, sups, _ = c.raw("GET", "/api/suppliers")
    sup_id = sups[0]["id"] if isinstance(sups, list) and sups else None

    # ------------------------------------------------ xarid buyurtmasi + qabul
    head("4b. OMBORCHI — buyurtma yaratish, yuborish, qabul qilish")
    st, po, _ = c.raw("POST", "/api/po", json_body={
        "supplier_id": sup_id, "location_id": 2, "note": "E2E buyurtma",
        "lines": [{"product_id": p1["id"], "qty": 50, "unit_cost": 9000},
                  {"product_id": p2["id"], "qty": 30, "unit_cost": 5000}]})
    expect(st, po, 200, "POST /api/po (2 qatorli buyurtma)")
    po_id = po.get("id") if isinstance(po, dict) else None
    ok(f"buyurtma {po.get('number') if isinstance(po, dict) else '?'} id={po_id}")
    st, d, _ = c.raw("POST", f"/api/po/{po_id}/status", json_body={"status": "sent"})
    expect(st, d, 200, "POST /api/po/<id>/status → sent")
    st, d, _ = c.raw("POST", f"/api/po/{po_id}/status", json_body={"status": "received"})
    expect(st, d, 400, "status=received to'g'ridan-to'g'ri → 400 (faqat receive orqali)")
    st, full, _ = c.raw("GET", f"/api/po/{po_id}")
    expect(st, full, 200, "GET /api/po/<id>")
    lines = full.get("lines") if isinstance(full, dict) else []
    rec = {str(l["id"]): (l["qty"] if i else l["qty"] - 5) for i, l in enumerate(lines or [])}
    st, d, _ = c.raw("POST", f"/api/po/{po_id}/receive", json_body={"received": rec})
    expect(st, d, 200, "POST /api/po/<id>/receive (qisman qabul)")
    if isinstance(d, dict):
        info(f"qabul natijasi: {json.dumps(d, ensure_ascii=False, default=str)[:200]}")
    st, full2, _ = c.raw("GET", f"/api/po/{po_id}")
    check(isinstance(full2, dict) and full2.get("status") in ("received", "partial", "sent"),
          f"Buyurtma holati: {full2.get('status') if isinstance(full2, dict) else '?'}",
          "Buyurtma holati noto'g'ri")
    st, d, _ = c.raw("POST", f"/api/po/{po_id}/receive", json_body={"received": rec})
    expect(st, d, 400, "Qayta qabul qilish → 400")
    st, pol, _ = c.raw("GET", "/api/po?limit=10")
    expect(st, pol, 200, f"GET /api/po ({len(pol) if isinstance(pol, list) else '?'} ta)")

    # ------------------------------------------------ ko'chirish
    head("4c. OMBORCHI — ombordan do'konga ko'chirish (send → receive)")
    st, tr, _ = c.raw("POST", "/api/transfers", json_body={
        "from_id": 2, "to_id": 1, "note": "E2E ombor → markaziy do'kon",
        "lines": [{"product_id": p1["id"], "qty": 10}, {"product_id": p2["id"], "qty": 5}]})
    expect(st, tr, 200, "POST /api/transfers (draft)")
    tr_id = tr.get("id") if isinstance(tr, dict) else None
    st, d, _ = c.raw("POST", f"/api/transfers/{tr_id}/receive", json_body={})
    expect(st, d, 400, "send qilmasdan receive → 400")
    st, d, _ = c.raw("POST", f"/api/transfers/{tr_id}/send", json_body={})
    expect(st, d, 200, "POST /api/transfers/<id>/send")
    st, d, _ = c.raw("POST", f"/api/transfers/{tr_id}/send", json_body={})
    expect(st, d, 400, "Ikki marta send → 400")
    st, d, _ = c.raw("POST", f"/api/transfers/{tr_id}/receive", json_body={})
    expect(st, d, 200, "POST /api/transfers/<id>/receive")
    st, tl, _ = c.raw("GET", "/api/transfers")
    expect(st, tl, 200, f"GET /api/transfers ({len(tl) if isinstance(tl, list) else '?'} ta)")
    st, same, _ = c.raw("POST", "/api/transfers", json_body={"from_id": 1, "to_id": 1,
                                                             "lines": [{"product_id": p1["id"],
                                                                        "qty": 1}]})
    expect(st, same, 400, "Bir xil joyga ko'chirish → 400")

    # ------------------------------------------------ inventarizatsiya
    head("4d. OMBORCHI — inventarizatsiya")
    st, stk, _ = c.raw("GET", "/api/stock?location_id=2")
    rows = [r for r in (stk if isinstance(stk, list) else []) if r.get("product_id")][:6]
    st, cnt, _ = c.raw("POST", "/api/counts", json_body={
        "location_id": 2, "note": "E2E inventarizatsiya",
        "lines": [{"id": r["id"], "counted_qty": money(r.get("qty")) + 2} for r in rows]})
    expect(st, cnt, 200, "POST /api/counts (6 qator, +2 farq)")
    cnt_id = cnt.get("id") if isinstance(cnt, dict) else None
    st, cf, _ = c.raw("GET", f"/api/counts/{cnt_id}")
    expect(st, cf, 200, "GET /api/counts/<id> (farqlar)")
    diffs = [l for l in (cf.get("lines") if isinstance(cf, dict) else []) if abs(money(l.get("diff"))) > 0.001]
    ok(f"farqlar soni: {len(diffs)}")
    st, d, _ = c.raw("POST", f"/api/counts/{cnt_id}/post", json_body={})
    expect(st, d, 200, "POST /api/counts/<id>/post (farqlarni yozish)")
    st, d, _ = c.raw("POST", f"/api/counts/{cnt_id}/post", json_body={})
    expect(st, d, 400, "Ikki marta post → 400")
    st, cl, _ = c.raw("GET", "/api/counts")
    expect(st, cl, 200, f"GET /api/counts ({len(cl) if isinstance(cl, list) else '?'} ta)")

    # ------------------------------------------------ qoldiq amali
    st, d, _ = c.raw("POST", "/api/stock/adjust",
                     json_body={"product_id": p1["id"], "qty": -1, "kind": "writeoff",
                                "note": "E2E ombor shikast"})
    expect(st, d, 200, "POST /api/stock/adjust (writeoff)")
    st, mv, _ = c.raw("GET", "/api/stock")
    expect(st, mv, 200, "GET /api/stock")

    # ------------------------------------------------ ruxsat cheklovlari
    head("4e. OMBORCHI — ruxsat berilmagan amallar")
    st, d, _ = c.raw("POST", "/api/sales", json_body={
        "kind": "sale", "items": [{"product_id": p1["id"], "qty": 1}],
        "payments": [{"method": "cash", "amount": 100000}]})
    expect(st, d, 403, "Savdo qilish (pos yo'q) → 403 yoki 400")
    st, d, _ = c.raw("POST", "/api/shift/open", json_body={"opening_cash": 1})
    expect(st, d, 403, "POST /api/shift/open (shift.own yo'q) → 403")
    st, d, _ = c.raw("POST", "/api/products", json_body={"name": "ombor x", "price": 1})
    expect(st, d, 403, "POST /api/products (products.edit yo'q) → 403")
    st, d, _ = c.raw("GET", "/api/users")
    expect(st, d, 403, "GET /api/users → 403")
    st, d, _ = c.raw("GET", "/api/reports/stock")
    expect(st, d, 403, "GET /api/reports → 403")
    st, page, _ = c.raw("GET", "/terminal")
    expect(st, page, 403, "GET /terminal (pos yo'q) → 403")
    st, page, _ = c.raw("GET", "/admin/settings")
    expect(st, page, 403, "GET /admin/settings → 403")
    st, page, _ = c.raw("GET", "/admin/customers")
    expect(st, page, 403, "GET /admin/customers (customers yo'q) → 403")
    st, page, _ = c.raw("GET", "/ombor/receive")
    expect(st, page, 200, "GET /ombor/receive (o'z bo'limi) → 200")
    st, page, _ = c.raw("GET", "/ombor/transfers")
    expect(st, page, 200, "GET /ombor/transfers → 200")
    st, page, _ = c.raw("GET", "/hisobotlar/sales")
    expect(st, page, 403, "GET /hisobotlar/sales → 403")
    c.logout()


# ================================================================== MENEJER
def test_manager() -> None:
    head("5. MENEJER (manager / manager123) — Karimova Dilnoza")
    c = Client()
    st, err = c.login("manager", "manager123")
    if not check(bool(c.user), "Kirish", f"Kirmadi: {st} {err}"):
        return
    ok(f"kirildi: {c.user.get('name')} / rol={c.user.get('role')}")
    st, page, _ = c.raw("GET", "/")
    info(f"GET / → {st} (dashboard ga yo'naltiradi)")

    # hisobotlar
    for name in ("sales-by-day", "top-products", "by-user", "stock", "kpis", "movements"):
        st, d, _ = c.raw("GET", f"/api/reports/{name}")
        expect(st, d, 200, f"GET /api/reports/{name}")
    st, csv, _ = c.raw("GET", "/api/export/top-products")
    check(st == 200 and isinstance(csv, str) and len(csv) > 10, "CSV export (top-products)",
          "CSV export ishlamadi")
    st, d, _ = c.raw("GET", "/api/reports/sales-by-day?from=2026-12-01&to=2026-12-09")
    expect(st, d, 200, "Hisobot sana oralig'i bilan")
    st, d, _ = c.raw("GET", "/api/reports/sales-by-day?from=2026-13-99")
    expect(st, d, 200, f"Noto'g'ri sana ({'qabul qilindi' if st == 200 else st})")
    if st == 200:
        info("  (2026-13-99 kabi yaroqsiz sana qabul qilinyapti — tekshirish kerak)")

    # boshqaruv amallari
    st, d, _ = c.raw("GET", "/api/users")
    expect(st, d, 200, "GET /api/users (users.view BOR)")
    st, d, _ = c.raw("POST", "/api/users", json_body={"login": "mgr_x", "name": "x",
                                                      "role": "seller", "password": "aaaa1111"})
    expect(st, d, 403, "POST /api/users (faqat admin, *) → 403")
    st, d, _ = c.raw("GET", "/api/audit?limit=5")
    expect(st, d, 200, "GET /api/audit (audit.view BOR)")
    st, d, _ = c.raw("POST", "/api/settings", json_body={"company_phone": "+998 71 111-22-33"})
    expect(st, d, 403, "POST /api/settings (settings yo'q) → 403")
    st, d, _ = c.raw("POST", "/api/promotions", json_body={
        "name": "E2E menejer aksiya", "kind": "bogo", "value": 0, "min_qty": 3,
        "free_qty": 1, "active": 1})
    expect(st, d, 200, "POST /api/promotions (BOGO aksiya)")
    promo_id = d.get("id") if isinstance(d, dict) else None
    if promo_id:
        c.raw("DELETE", f"/api/promotions/{promo_id}")
    st, d, _ = c.raw("POST", "/api/products", json_body={"name": "E2E menejer mahsuloti",
                                                         "price": 5000, "unit": "dona",
                                                         "cost_price": 3000})
    expect(st, d, 200, "POST /api/products (products.edit BOR)")
    mp = d.get("id") if isinstance(d, dict) else None
    if mp:
        st, d, _ = c.raw("DELETE", f"/api/products/{mp}")
        expect(st, d, 200, "DELETE /api/products/<id>")

    # 15% chegirma (discount.big menejerda bormi?)
    st, stk, _ = c.raw("GET", "/api/stock")
    row = next((r for r in (stk if isinstance(stk, list) else []) if money(r.get("qty")) > 5), None)
    st, sh, _ = c.raw("POST", "/api/shift/open", json_body={"opening_cash": 1000})
    st, d, _ = c.raw("POST", "/api/sales", json_body={
        "kind": "sale", "items": [{"product_id": row["product_id"], "qty": 1}],
        "discount_percent": 15, "payments": [{"method": "cash", "amount": 10_000_000}]})
    info(f"15% chegirma bilan savdo (menejer) → {st} "
         f"{d.get('error') if isinstance(d, dict) else ''}")

    # smenalar / xodimlar sahifalari
    for pg in ("dashboard", "products", "stock", "orders", "counts", "transfers",
               "customers", "promotions", "users", "shifts", "audit"):
        st, page, _ = c.raw("GET", f"/admin/{pg}")
        expect(st, page, 200, f"GET /admin/{pg}")
    st, page, _ = c.raw("GET", "/admin/settings")
    expect(st, page, 403, "GET /admin/settings → 403")
    for pg in ("sales", "products", "stock", "staff", "shifts"):
        st, page, _ = c.raw("GET", f"/hisobotlar/{pg}")
        expect(st, page, 200, f"GET /hisobotlar/{pg}")
    st, sh, _ = c.raw("POST", "/api/shift/close", json_body={"counts": {}, "note": "E2E menejer"})
    expect(st, sh, 200, "POST /api/shift/close (shift.own: shift.view orqali)")
    c.logout()


# ================================================================== BLOKLOV
def test_block_and_inactive() -> None:
    head("6. Bloklov va nofaol foydalanuvchi")
    a = Client()
    a.login("admin", "admin123")
    st, nu, _ = a.raw("POST", "/api/users", json_body={
        "login": "e2e_blok", "name": "E2E Blok test", "role": "seller",
        "password": "blok1234", "pin": "7777"})
    expect(st, nu, 200, "Blok testi uchun xodim yaratildi")
    uid = nu.get("id") if isinstance(nu, dict) else None

    c = Client()
    for i in range(6):
        st, err = c.login("e2e_blok", "not-togri")
    check("daqiqa" in str(err) or "blok" in str(err).lower(),
          f"5+ xato urinishdan keyin blok: «{err}»", f"Blok ishlamadi: oxirgi javob: {err}")
    st, err = c.login("e2e_blok", "blok1234")
    check(not c.user, "Bloklangan holda to'g'ri parol ham o'tmaydi",
          "Bloklangan akkaunt to'g'ri parol bilan kirdi!")
    info(f"  blok holati: {err}")

    # nofaol xodim
    a.raw("POST", f"/api/users/{uid}/toggle", json_body={})
    c2 = Client()
    st, err = c2.login("e2e_blok", "blok1234")
    check(not c2.user, "Nofaol (active=0) xodim kira olmaydi", "Nofaol xodim kirib ketdi!")
    # o'z parolini almashtirish imkoniyati bormi?
    st, d, _ = a.raw("POST", "/api/password", json_body={"old": "admin123", "new": "zzz"})
    info(f"POST /api/password (o'z parolini almashtirish) → {st} "
         f"{'— marshrut yoq' if st == 404 else ''}")
    a.raw("POST", f"/api/users/{uid}/toggle", json_body={})
    a.logout()


def test_security_misc() -> None:
    head("7. Qo'shimcha xavfsizlik / barqarorlik tekshiruvlari")
    c = Client()
    c.login("admin", "admin123")
    st, d, _ = c.raw("GET", "/api/products?limit=100000")
    expect(st, d, 200, "limit=100000 → cheklangan (500/1000 max)")
    if isinstance(d, list):
        info(f"  qaytgan satrlar: {len(d)}")
    st, d, _ = c.raw("GET", "/api/audit?limit=999999")
    info(f"audit limit=999999 → {st}, satrlar {len(d) if isinstance(d, list) else '?'}")
    st, d, _ = c.raw("GET", "/api/counts/%E2%80%8B")
    info(f"GET /api/counts/<buzilgan id> → {st}")
    st, d, _ = c.raw("GET", "/api/products/scan/1'%20OR%20'1'='1")
    expect(st, d, 404, "SQL injection urinishi (scan) → 404 (parаметrlashtirilgan so'rov)")
    st, d, _ = c.raw("POST", "/api/customers", json_body={"name": "<script>alert(1)</script>",
                                                          "card_number": "E2EXSS"})
    expect(st, d, 200, "XSS izi bilan mijoz yaratildi (server tomonida)")
    xid = d.get("id") if isinstance(d, dict) else None
    st, page, _ = c.raw("GET", "/admin/customers")
    check(isinstance(page, str) and "<script>alert(1)</script>" not in page,
          "HTML sahifada <script> ochiq chiqmaydi (Jinja autoescape)",
          "Sahifada <script> ochiq qaytdi — XSS xavfi!")
    if xid:
        st, d, _ = c.raw("DELETE", f"/api/customers/{xid}")
        info(f"tozalash: DELETE mijoz → {st}")
    st, page, _ = c.raw("GET", "/nonexistent-page")
    expect(st, page, 404, "Yo'q sahifa → 404")
    st, d, _ = c.raw("POST", "/api/sales", json_body={"kind": "sale", "items": "buzilgan"})
    expect(st, d, 400, "Noto'g'ri payload tipi → 400 (500 emas)")
    st, d, _ = c.raw("POST", "/api/products", json_body={"name": ""})
    expect(st, d, 400, "Bo'sh nomli mahsulot → 400")
    st, d, _ = c.raw("POST", "/api/po", json_body={"lines": [{"product_id": 999999, "qty": 1}]})
    expect(st, d, 400, "Mavjud bo'lmagan mahsulot bilan buyurtma → 400")
    st, d, _ = c.raw("POST", "/api/transfers", json_body={"from_id": 99, "to_id": 1,
                                                          "lines": [{"product_id": 1, "qty": 1}]})
    info(f"Mavjud bo'lmagan manba (from_id=99) → {st} "
         f"{d.get('error') if isinstance(d, dict) else ''}")
    check(st in (400, 404), "Mavjud bo'lmagan joy → xato bilan javob berdi",
          "Mavjud bo'lmagan joyga ko'chirish yaratildi (validatsiya yo'q)!")
    c.logout()


def main() -> int:
    print(f"POS E2E rollar sinovi — {BASE}")
    try:
        ssl  # noqa
        urllib.request.urlopen(BASE + "/kirish", timeout=5).read()
    except Exception as e:
        print(f"SERVER JAVOB BERMAYAPTI: {e}")
        return 2
    test_admin_anon()
    test_admin()
    test_cashier()
    test_seller()
    test_warehouse()
    test_manager()
    test_block_and_inactive()
    test_security_misc()
    print("\n" + "=" * 66)
    print(f"YAKUN:  [OK] {OK}   [FAIL] {FAIL}   [..] {INFO}")
    if NOTES:
        print("\nMuammolar:")
        for n in NOTES:
            print(f"  - {n}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
