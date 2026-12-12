"""Barcha sahifalarni Flask orqali render qilib, brauzerda ko'rish uchun faylga
saqlaydi. Statik resurslar (CSS/JS) ham ko'chiriladi, sahifalarga API javoblari
inline qilib beriladi — shunda JS ma'lumotsiz qolmaydi.

    .venv\\Scripts\\python.exe -m tools.snapshot
"""
import json
import os
import re
import shutil
import tempfile

from pos.app import create_app
from pos.seed import seed

OUT = os.path.join("browser_check")
DB = os.path.join(tempfile.mkdtemp(), "snap.db")
seed(DB, history=True)
app = create_app(db_path=DB, testing=True)

os.makedirs(OUT, exist_ok=True)
static_src = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "pos", "static")
shutil.copytree(static_src, os.path.join(OUT, "static"), dirs_exist_ok=True)


def login(client, user, pw):
    client.post("/login", data={"login": user, "password": pw})


def save(client, path, name):
    r = client.get(path)
    if r.status_code != 200:
        print(f"  {path:38} -> {r.status_code} ATLANDI")
        return None
    html = r.get_data(as_text=True)
    # statik resurslarni nisbiy yo'lga o'tkazamiz (fayl sifatida ochilishi uchun)
    html = html.replace('href="/static/', 'href="static/').replace('src="/static/',
                                                                   'src="static/')
    # API so'rovlari fayl rejimida ishlamasligi uchun javoblarni oldindan yozamiz
    html = inject_mocks(html, client, name)
    fn = os.path.join(OUT, name + ".html")
    with open(fn, "w", encoding="utf-8") as fh:
        fh.write(html)
    print(f"  {path:38} -> {name}.html  ({len(html):,} belgi)")
    return fn


def inject_mocks(html, client, name):
    """Sahifa yuklanganda qilinadigan API so'rovlarini oldindan o'rniga qo'yadi."""
    calls = set(re.findall(r"POS\.api\('([^']+)'", html)) | \
        set(re.findall(r'POS\.api\("([^"]+)"', html))
    mocks = {}
    for url in calls:
        if url.startswith("/api/"):
            r = client.get(url)
            if r.status_code == 200:
                mocks[url] = r.get_json()
    if not mocks:
        return html
    script = ("<script>window.__MOCKS__ = " + json.dumps(mocks, ensure_ascii=False) +
              ";\n(function(){\n"
              "  var real = POS.api;\n"
              "  POS.api = function(u, o){\n"
              "    var key = u.split('?')[0];\n"
              "    if (window.__MOCKS__[key] !== undefined && (!o || !o.method || "
              "o.method === 'GET')) {\n"
              "      return Promise.resolve(JSON.parse(JSON.stringify("
              "window.__MOCKS__[key])));\n"
              "    }\n"
              "    return real(u, o);\n"
              "  };\n"
              "})();</script>\n")
    # Mock skript app.js'dan KEYIN, lekin sahifa inline skriptlaridan OLDIN
    # kelishi kerak: app.js `POS` obyektini yaratadi, sahifa skripti esa darhol
    # POS.api() ni chaqiradi.
    anchor = '<script src="static/js/app.js"></script>'
    if anchor in html:
        return html.replace(anchor, anchor + "\n" + script, 1)
    return html.replace("</body>", script + "</body>")


print("ADMIN (admin/admin123):")
c = app.test_client()
login(c, "admin", "admin123")
for p in ["admin/dashboard", "admin/products", "admin/stock", "admin/orders",
          "admin/counts", "admin/transfers", "admin/customers", "admin/promotions",
          "admin/users", "admin/shifts", "admin/audit", "admin/settings",
          "hisobotlar/sales", "hisobotlar/products", "hisobotlar/stock",
          "hisobotlar/staff", "hisobotlar/shifts"]:
    name = p.replace("/", "_")
    save(c, "/" + p, name)

print("\nSOTUVCHI (sotuvchi/seller123):")
s = app.test_client()
login(s, "sotuvchi", "seller123")
save(s, "/terminal", "pos_terminal")
save(s, "/admin/products", "seller_products")

print("\nOMBORCHI (omborchi/wh12345):")
w = app.test_client()
login(w, "omborchi", "wh12345")
for p in ["ombor/stock", "ombor/orders", "ombor/receive", "ombor/counts",
          "ombor/transfers"]:
    save(w, "/" + p, p.replace("/", "_"))

print("\nKIRISH VARAG'I:")
a = app.test_client()
save(a, "/login", "login")

idx = ["# Savdo terminali — brauzer tekshiruvi", "",
       "Flask render qilgan haqiqiy sahifalar. Ochish uchun havolani bosing.", ""]
for f in sorted(os.listdir(OUT)):
    if f.endswith(".html"):
        idx.append(f"- [{f[:-5]}]({f})")
with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as fh:
    fh.write("<meta charset='utf-8'><h1>POS — sahifalar</h1><ul>" +
             "".join(f"<li><a href='{f[:-5]}.html'>{f[:-5]}</a></li>"
                     for f in sorted(os.listdir(OUT)) if f.endswith(".html")) +
             "</ul>")
print(f"\nTayyor: {OUT}\\index.html")
