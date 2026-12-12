"""JS mantiq auditi (4-bosqich) regressiya testlari.

1-band: `POS.table()` render natijasini STANDART holda escape qiladi —
aks holda mahsulot/mijoz/aksiya nomi kabi foydalanuvchi ma'lumoti XSS qilib
chiqardi. Ishonchli HTML (tugma, yorliq) quradigan ustunlar `raw: true`
bilan belgilanadi.

Testlar 2 qatlamda:
  A) JS mantiqi — `app.js` da `raw` mantig'i mavjudligi va shablonlardagi
     HTML-quradigan ustunlarning `raw: true` olgani (statik tekshiruv,
     chunki brauzer/node muhitda yo'q).
  B) Integratsion — XSS payloadi bilan yaratilgan yozuvlar API va sahifa
     renderida xavfsiz ko'rinishi.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
JS = ROOT / "pos" / "static" / "js"
TEMPLATES = ROOT / "pos" / "templates"

XSS = "<script>alert(1)</script>"


# ============================================================ A) JS mantiqi
def test_table_escapes_render_by_default():
    """`POS.table()` render natijasini `raw` bo'lmasa escape qilishi shart."""
    src = (JS / "app.js").read_text(encoding="utf-8")
    # Asosiy himoya qatori: render natijasi raw bo'lmasa esc() dan o'tadi.
    assert "if (c.render) { v = c.render(r, i, rows); if (!c.raw) v = esc(v); }" in src, (
        "app.js table() render natijasini escape qilmayapti — XSS regressiya")
    # Raw belgilangan ustun o'zgartirilmaydi.
    assert "if (!c.raw) v = esc(v);" in src


def test_table_still_escapes_plain_values():
    """Render'siz ustunlar (xom qiymat) ham escape bo'lishi kerak."""
    src = (JS / "app.js").read_text(encoding="utf-8")
    assert "else { v = esc(r[c.key]); }" in src


def _render_blocks():
    """Barcha shablonlardagi `render:` ustunlarini bloklar qilib qaytaradi.

    Har bir blok: (fayl_nomi, boshlanish_qatori, blok_matni). Blok — ustun
    obyekti `{ key: ..., render: ..., }` ning TO'LIQ matni: `{` dan mos `}`
    gacha (ichidagi `{}`/`()` balansi hisobda). Shu sababli qo'shni ustunlar
    aralashmaydi — HTML markeri faqat O'Z ustunida qidiriladi.
    """
    out = []
    pat = re.compile(r"render:\s*\([^)]*\)\s*=>")
    for f in sorted(TEMPLATES.glob("*.html")):
        text = f.read_text(encoding="utf-8")
        lines = text.splitlines()
        # Har bir `render:` qatorini topamiz va ustun obyekti chegarasini
        # (ochilgandagi `{` dan mos `}` gacha) qayta tiklaymiz.
        for i, line in enumerate(lines):
            if not pat.search(line):
                continue
            # Ustun obyekti qaysi `{` dan boshlanganini topamiz: joriy
            # qatorning boshidan orqaga qarab `{ key:` ni qidiramiz.
            start = i
            # Bir nechta ustun bir qatorda bo'lishi mumkin — eng yaqin
            # `{ key:` ni topamiz.
            seg_start = line.find("{ key:")
            if seg_start == -1:
                seg_start = 0
            # Blok matnini yig'amiz: `{` balansi 0 ga tushguncha.
            depth = 0
            block_lines = []
            j = i
            started = False
            while j < len(lines):
                s = lines[j] if j != i else line[seg_start:]
                block_lines.append(s)
                for ch in s:
                    if ch == "{":
                        depth += 1
                        started = True
                    elif ch == "}":
                        depth -= 1
                if started and depth <= 0:
                    break
                j += 1
            block = "\n".join(block_lines)
            out.append((f.name, i + 1, block))
    return out


_HTML_MARKERS = ("<span", "<button", "Panel.statusTag", "Panel.kindTag",
                 "POS.icon(", "<b>", "<div")


def test_html_render_columns_are_marked_raw():
    """HTML (<span>, <button>, Panel.*Tag, POS.icon) quradigan ustunlar
    `raw: true` bilan belgilangan bo'lishi kerak — aks holda ular escape
    bo'lib, tugma/yorliq buziladi."""
    bad = []
    for name, lineno, block in _render_blocks():
        builds_html = any(m in block for m in _HTML_MARKERS)
        if not builds_html:
            continue
        if "raw: true" not in block:
            bad.append(f"{name}:{lineno}: {block.splitlines()[0].strip()[:90]}")
    assert not bad, "HTML quradigan ustunlar raw:true olmagan:\n" + "\n".join(bad)


def test_plain_render_columns_not_raw():
    """Faqat matn/son qaytaradigan ustunlar (POS.money/num/dt, xom qiymat)
    `raw: true` OL MASLIGI kerak — ular escape bo'lib xavfsizroq."""
    bad = []
    for name, lineno, block in _render_blocks():
        builds_html = any(m in block for m in _HTML_MARKERS)
        if builds_html:
            continue
        if "raw: true" in block:
            bad.append(f"{name}:{lineno}: {block.splitlines()[0].strip()[:90]}")
    assert not bad, "Oddiy matn/son ustunlari ortiqcha raw:true olgan:\n" + "\n".join(bad)


# ====================================================== B) Integratsion XSS
def test_xss_product_name_is_escaped_in_api(admin):
    """XSS payloadi bilan mahsulot yaratilganda API uni xom qaytaradi,
    lekin sahifa JS tomonida escape qilinadi (table() orqali). Bu test
    serverning payloadni butun saqlashini, ya'ni escape mas'uliyati
    client tomonida ekanini tasdiqlaydi."""
    r = admin.post("/api/products", json={
        "name": XSS, "sku": "XSS001", "price": 1000, "unit": "dona"})
    assert r.status_code in (200, 201), r.text
    pid = r.get_json()["id"]
    data = admin.api(f"/api/products/{pid}")
    # Server payloadni butun saqlaydi (escape qilmaydi) — bu to'g'ri,
    # chunki escape UI qatlamida (POS.table) bajariladi.
    assert data["name"] == XSS


def test_xss_product_name_not_injected_into_page(admin):
    """XSS nomli mahsulot sahifada xom <script> sifatida ko'rinmasligi kerak.
    Sahifa HTML'i faqat BOOT/columns konfigini o'z ichiga oladi; ma'lumot
    keyinroq fetch orqali keladi va table() escape qiladi. Shuning uchun
    sahifa renderida payload bo'lmasligini tekshiramiz."""
    admin.post("/api/products", json={
        "name": XSS, "sku": "XSS002", "price": 1000, "unit": "dona"})
    html = admin.get("/admin/products").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html


def test_xss_customer_name_escaped(admin):
    """Mijoz nomi bilan ham xuddi shu: server saqlaydi, UI escape qiladi."""
    r = admin.post("/api/customers", json={"name": XSS, "phone": "+998000000000"})
    assert r.status_code in (200, 201), r.text
    cid = r.get_json()["id"]
    data = admin.api(f"/api/customers/{cid}")
    assert data["name"] == XSS
    html = admin.get("/admin/customers").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html