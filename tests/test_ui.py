"""Sahifalar (UI) renderi va navigatsiya testlari.

Brauzer lokal manzilni ocholmagani uchun sahifalar Flask test_client orqali
tekshiriladi: HTML renderi, muhim elementlar va rol asosidagi menyu.
"""
from __future__ import annotations

import json

import pytest

ADMIN_PAGES = ["dashboard", "products", "stock", "orders", "counts", "transfers",
               "customers", "promotions", "users", "shifts", "audit", "settings"]
REPORT_PAGES = ["sales", "products", "stock", "staff", "shifts"]
WH_PAGES = ["stock", "orders", "receive", "counts", "transfers"]


@pytest.mark.parametrize("page", ADMIN_PAGES)
def test_admin_pages_render(admin, page):
    r = admin.get(f"/admin/{page}")
    assert r.status_code == 200, f"/admin/{page} -> {r.status_code}"
    html = r.get_data(as_text=True)
    assert "<!DOCTYPE html>" in html
    assert "window.BOOT" in html               # JS uchun boshlang'ich ma'lumot


@pytest.mark.parametrize("page", REPORT_PAGES)
def test_report_pages_render(admin, page):
    r = admin.get(f"/hisobotlar/{page}")
    assert r.status_code == 200, f"/hisobotlar/{page} -> {r.status_code}"


@pytest.mark.parametrize("page", WH_PAGES)
def test_warehouse_pages_render(warehouse, page):
    r = warehouse.get(f"/ombor/{page}")
    assert r.status_code == 200, f"/ombor/{page} -> {r.status_code}"


def test_pos_terminal_renders_for_seller(seller):
    r = seller.get("/terminal")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    for elem in ['id="grid"', 'id="cart"', 'id="btn-pay"', 'id="tender"',
                 'id="s-total"', 'id="q"']:
        assert elem in html, f"terminalda {elem} yo'q"
    assert "js/pos.js" in html


def test_pos_terminal_forbidden_for_warehouse(warehouse):
    assert warehouse.get("/terminal").status_code == 403


def test_home_redirects_by_role(admin, seller, warehouse):
    assert "/admin/dashboard" in admin.get("/").headers["Location"]
    assert "/terminal" in seller.get("/").headers["Location"]
    assert "/ombor" in warehouse.get("/").headers["Location"]


def test_menu_is_role_scoped(seller, admin):
    """Sotuvchi menyusida admin bo'limlariga havola bo'lmasligi kerak."""
    s_menu = seller.get("/admin/products").get_data(as_text=True)
    assert "/admin/users" not in s_menu, "sotuvchiga xodimlar bo'limi ko'rsatildi"
    assert "/admin/audit" not in s_menu, "sotuvchiga audit bo'limi ko'rsatildi"
    assert "/admin/settings" not in s_menu, "sotuvchiga sozlamalar ko'rsatildi"

    a_menu = admin.get("/admin/dashboard").get_data(as_text=True)
    assert "/admin/users" in a_menu
    assert "/admin/audit" in a_menu
    assert "/admin/settings" in a_menu


def test_404_page(admin):
    r = admin.get("/admin/yoq-bo-lim")
    assert r.status_code == 404
    assert "topilmadi" in r.get_data(as_text=True)


def test_location_switch(admin):
    locs = admin.api("/api/bootstrap")["locations"]
    assert len(locs) == 3
    target = locs[2]["id"]
    r = admin.get(f"/location/{target}")
    assert r.status_code == 302
    assert admin.api("/api/bootstrap")["location_id"] == target
    assert admin.get("/location/9999").status_code == 404


def test_static_assets_served(admin):
    for path in ["/static/css/pos.css", "/static/js/app.js", "/static/js/pos.js",
                 "/static/js/panels.js"]:
        assert admin.get(path).status_code == 200, path


def test_bootstrap_payload(admin):
    b = admin.api("/api/bootstrap")
    assert b["settings"]["company_name"]
    assert b["categories"]
    assert b["csrf"]
    assert b["shift"] is None or b["shift"]["status"] == "open"


# ------------------------------------------------------------------ ikonkalar
def test_nav_icons_are_svg(admin):
    """Yon panel ikonkalari emoji emas, yagona chiziqli SVG bo'lishi kerak."""
    html = admin.get("/admin/dashboard").get_data(as_text=True)
    assert 'class="ico' in html, "SVG ikonka chiqmadi"
    assert "<nav" in html and "</nav>" in html
    nav = html.split("<nav", 1)[1].split("</nav>", 1)[0]
    assert nav.count("<svg") >= 15, f"navda {nav.count('<svg')} ta ikonka"
    # eski emoji varianti qolmasligi kerak
    for emo in ("🛒", "📊", "📦", "⚙️", "🔐", "📜", "🕐", "💵", "👥", "🎯", "📈", "🏆",
                "🗃", "👤", "🔄", "🔢", "📥", "🧾", "🏷"):
        assert emo not in nav, f"navda hali emoji bor: {emo}"


def test_theme_toggle_has_both_svg_variants(admin):
    """Mavzu tugmasi ikkala variantni JSON blokda saqlaydi (JS almashtiradi).

    Ehtiyot: SVG matnida `"` belgisi bor — atributga to'g'ridan-to'g'ri
    qo'ysak HTML buzilib, ikonka matn sifatida ko'rinib qolardi.
    """
    html = admin.get("/admin/dashboard").get_data(as_text=True)
    assert 'data-theme-icons=' in html
    assert "🌙" not in html and "☀️" not in html
    assert '" data-moon="' not in html, "SVG ikonka HTML atributiga chiqib qolgan"


def test_login_page_icons(app):
    """Kirish sahifasi ham SVG mavzu tugmasi bilan chiqadi (anonim sessiya)."""
    r = app.test_client().get("/kirish")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert 'data-theme-icons=' in html
    assert '" data-moon="' not in html


def test_pos_terminal_icons_are_svg(seller):
    """Terminal tugmalari ham emoji emas, yagona SVG to'plamdan olinadi."""
    html = seller.get("/terminal").get_data(as_text=True)
    assert 'window.POS_ICONS' in html, "JS uchun ikonka bloki yo'q"
    for elem in ('id="btn-shift"', 'id="btn-custom"', 'id="btn-held"',
                 'id="btn-sales"', 'id="btn-customer"', 'id="btn-return"',
                 'id="btn-clear"'):
        assert elem in html
    # tugmalar ichida SVG bor, emoji yo'q
    for emo in ("💵", "💳", "🏦", "⭐", "🧾", "⚙️", "👤", "↩", "✕", "🔧", "➕", "⏸", "🎯"):
        assert emo not in html, f"terminalda hali emoji bor: {emo}"
    assert html.count("<svg") >= 10, "terminalda SVG ikonka yetarli emas"


def test_pos_js_uses_icon_helper(seller):
    """pos.js dinamik joylarda ham SVG ishlatadi (emoji qolmagan)."""
    js = seller.get("/static/js/pos.js").get_data(as_text=True)
    assert "window.POS_ICONS" in js
    for emo in ("💵", "💳", "🏦", "⭐", "🧾", "⚙️", "👤", "↩", "✕", "🔧", "➕", "⏸", "🎯"):
        assert emo not in js, f"pos.js da hali emoji bor: {emo}"


# Barcha sahifalarda emoji qolmasligi kerak (terminaldan tashqari ham).
ALL_PAGES = [("/admin/dashboard", "admin"), ("/admin/products", "admin"),
             ("/admin/stock", "admin"), ("/admin/orders", "admin"),
             ("/admin/counts", "admin"), ("/admin/transfers", "admin"),
             ("/admin/customers", "admin"), ("/admin/promotions", "admin"),
             ("/admin/users", "admin"), ("/admin/shifts", "admin"),
             ("/admin/settings", "admin"), ("/hisobotlar/sales", "admin"),
             ("/ombor/receive", "warehouse"), ("/terminal", "seller")]
EMOJIS = ("💵", "💳", "🏦", "⭐", "🧾", "⚙️", "👤", "↩", "✕", "🔧", "➕", "⏸", "🎯",
          "🗑", "✏️", "💾", "✅", "📦", "📥", "📤", "🖨", "⬇", "⚠️", "👍", "📍", "⏹")


@pytest.mark.parametrize("url,who", ALL_PAGES)
def test_no_emoji_in_any_page(admin, warehouse, seller, url, who):
    """Hech bir sahifada emoji qolmagan — barchasi yagona SVG to'plamdan."""
    client = {"admin": admin, "warehouse": warehouse, "seller": seller}[who]
    r = client.get(url)
    assert r.status_code == 200, f"{url} -> {r.status_code}"
    html = r.get_data(as_text=True)
    for emo in EMOJIS:
        assert emo not in html, f"{url} da hali emoji bor: {emo}"


def test_pos_icons_block_has_all_names(admin):
    """JS dinamik joylar ishlatadigan barcha ikonka nomlari blokda bor."""
    html = admin.get("/admin/dashboard").get_data(as_text=True)
    # `|tojson` SVG dagi `"` va `<` belgilarini escape qiladi — shuning uchun
    # JSON ni parse qilib tekshiramiz (matn bo'yicha qidirish ishonchsiz).
    raw = html.split("window.POS_ICONS = ", 1)[1].split(";\n</script>", 1)[0]
    icons = json.loads(raw)
    for name in ("cash", "card", "bank", "star", "plus", "pause", "wrench",
                 "target", "receipt", "settings", "user", "undo", "x",
                 "user-check", "tag", "trash", "printer", "pencil", "save",
                 "check", "download", "upload", "send", "warn", "arrow-right",
                 "thumb", "stop", "percent", "move", "box", "inbox", "users",
                 "scroll"):
        assert name in icons, f"POS_ICONS da '{name}' yo'q"
        assert "<svg" in icons[name], f"'{name}' bo'sh SVG"


def test_icon_macros_render_valid_svg(admin):
    """Har bir ikonka makrosi to'g'ri va yopiq SVG qaytaradi."""
    html = admin.get("/admin/dashboard").get_data(as_text=True)
    raw = html.split("window.POS_ICONS = ", 1)[1].split(";\n</script>", 1)[0]
    icons = json.loads(raw)
    assert len(icons) >= 30, f"blokda {len(icons)} ta ikonka"
    for name, svg in icons.items():
        assert svg.count("<svg") == 1, f"'{name}': <svg soni {svg.count('<svg')}"
        assert svg.count("</svg>") == 1, f"'{name}': </svg> soni {svg.count('</svg>')}"
        assert 'stroke="currentColor"' in svg, f"'{name}': currentColor yo'q"
        assert 'viewBox="0 0 24 24"' in svg, f"'{name}': viewBox yo'q"
