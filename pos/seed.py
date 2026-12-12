"""Demo baza: obyektlar, rollar/xodimlar, katalog, qoldiq, mijozlar, aksiyalar.

Ishga tushirish:
    .venv\\Scripts\\python.exe -m pos.seed            # yangi, toza demo baza
    .venv\\Scripts\\python.exe -m pos.seed --keep     # mavjud bazaga faqat yetishmaydiganini qo'shadi
"""
from __future__ import annotations

import os
import random
import sqlite3
import sys
from datetime import date, datetime, timedelta

from pos.config import Config
from pos.db import connect, hash_password, init_db, money, now, one, q, scalar, set_setting

random.seed(20261209)

LOCATIONS = [
    ("Markaziy do'kon", "Toshkent sh., Navoiy ko'chasi 10", "+998 71 200-10-10", 1),
    ("Ombor (Sergeli)", "Toshkent vil., Sergeli tumani, Savdo bozori 4-blok", "+998 71 200-10-11", 0),
    ("Filial — Chilonzor", "Toshkent sh., Chilonzor tumani, Bunyodkor shoh ko'chasi 12", "+998 71 200-10-12", 0),
]

USERS = [
    # login, ism, parol, pin, rol, qo'shimcha imkoniyatlar
    ("admin", "Alisherov Rustam", "admin123", "1111", "admin", []),
    ("manager", "Karimova Dilnoza", "manager123", "2222", "manager", []),
    ("sotuvchi", "Rahimov Jasur", "seller123", "3333", "seller", ["price.override"]),
    ("kassir", "Tursunova Malika", "cashier123", "4444", "cashier", []),
    ("omborchi", "Xolmatov Sanjar", "wh12345", "5555", "warehouse", []),
]

CATS = [
    "Ichimliklar", "Non va qandolatchilik", "Sut mahsulotlari", "Go'sht va kolbasa",
    "Mevalar va sabzavotlar", "Uy-ro'zg'or buyumlari", "Gigiena va kimyo", "Elektronika",
    "Kiyim-kechak", "Xizmatlar",
]

# kategoriya: [(nom, artikul, tannarx, narx, birlik, min_qoldiq, kodi)]
CATALOG: dict[str, list[tuple]] = {
    "Ichimliklar": [
        ("Coca-Cola 1.5L", "DC001", 9500, 14000, "dona", 24, "4870001001"),
        ("Pepsi 1L", "DC002", 7000, 11000, "dona", 24, "4870001002"),
        ("Fanta 1L", "DC003", 6800, 10500, "dona", 20, "4870001003"),
        ("Suv «Aqua» 1.5L", "DC004", 1800, 3000, "dona", 48, "4870001004"),
        ("Suv «Zomin» 5L", "DC005", 5500, 8000, "dona", 12, "4870001005"),
        ("Choy «Kokcha» 250g", "DC006", 14000, 21000, "dona", 10, "4870001006"),
        ("Qahva «Nescafe» 95g", "DC007", 32000, 46000, "dona", 8, "4870001007"),
        ("Sharbat «Rich» 1L", "DC008", 15000, 22000, "dona", 12, "4870001008"),
        ("Energy «Tiger» 0.45L", "DC009", 12000, 18000, "dona", 15, "4870001009"),
        ("Limonad «Chippie» 0.5L", "DC010", 4500, 7500, "dona", 20, "4870001010"),
    ],
    "Non va qandolatchilik": [
        ("Non «Bugday» donа", "NB001", 2500, 4000, "dona", 30, "4870002001"),
        ("Non «Bukanka»", "NB002", 3000, 4500, "dona", 20, "4870002002"),
        ("Patir katta", "NB003", 4000, 6000, "dona", 15, "4870002003"),
        ("Keks «Praga»", "NB004", 28000, 42000, "kg", 5, "4870002004"),
        ("Pechenye «Yubileynoye» 200g", "NB005", 9000, 13500, "dona", 15, "4870002005"),
        ("Shokolad «Alpina» 90g", "NB006", 11000, 17000, "dona", 20, "4870002006"),
        ("Konfet «Korovka» 1kg", "NB007", 48000, 68000, "kg", 6, "4870002007"),
        ("Tort «Napoleon»", "NB008", 65000, 95000, "kg", 3, "4870002008"),
    ],
    "Sut mahsulotlari": [
        ("Sut «Musaffo» 1L", "SM001", 11000, 15500, "dona", 20, "4870003001"),
        ("Kefir «Musaffo» 1L", "SM002", 10000, 14500, "dona", 15, "4870003002"),
        ("Qatiq 350g", "SM003", 5500, 8500, "dona", 20, "4870003003"),
        ("Smetana 20% 400g", "SM004", 14000, 20000, "dona", 10, "4870003004"),
        ("Pishloq «Rossiyskiy»", "SM005", 52000, 74000, "kg", 5, "4870003005"),
        ("Moy «Kormor» 200g", "SM006", 17000, 24500, "dona", 12, "4870003006"),
        ("Tuxum (10 dona)", "SM007", 13000, 19000, "dona", 20, "4870003007"),
        ("Pishloq suyuqligi 200g", "SM008", 19000, 27000, "dona", 8, "4870003008"),
    ],
    "Go'sht va kolbasa": [
        ("Kolbasa «Doktorskaya»", "GS001", 45000, 65000, "kg", 6, "4870004001"),
        ("Sosiska «Molodjnaya»", "GS002", 32000, 47000, "kg", 8, "4870004002"),
        ("Mol go'shti", "GS003", 78000, 98000, "kg", 10, "4870004003"),
        ("Tovuq ko'kragi", "GS004", 42000, 58000, "kg", 12, "4870004004"),
        ("Tovuq butun", "GS005", 30000, 43000, "kg", 10, "4870004005"),
        ("Qovurqochoq", "GS006", 55000, 76000, "kg", 5, "4870004006"),
    ],
    "Mevalar va sabzavotlar": [
        ("Olma «Qizil»", "FV001", 12000, 19000, "kg", 20, "4870005001"),
        ("Banan", "FV002", 17000, 26000, "kg", 15, "4870005002"),
        ("Portaqal", "FV003", 16000, 25000, "kg", 12, "4870005003"),
        ("Uzum «Qora»", "FV004", 14000, 22000, "kg", 10, "4870005004"),
        ("Xurmo", "FV005", 45000, 68000, "kg", 5, "4870005005"),
        ("Kartoshka", "FV006", 4500, 8000, "kg", 40, "4870005006"),
        ("Piyoz", "FV007", 3500, 6500, "kg", 25, "4870005007"),
        ("Sabzi", "FV008", 4000, 7000, "kg", 25, "4870005008"),
        ("Pomidor", "FV009", 12000, 19000, "kg", 15, "4870005009"),
        ("Bodring", "FV010", 9000, 15000, "kg", 12, "4870005010"),
    ],
    "Uy-ro'zg'or buyumlari": [
        ("Idish yuvish vositasi «Fairy» 500ml", "HR001", 15000, 23000, "dona", 12, "4870006001"),
        ("Kir yuvish kukuni «Ariel» 3kg", "HR002", 52000, 74000, "dona", 6, "4870006002"),
        ("Qog'oz sochiq (4 rollon)", "HR003", 14000, 21000, "dona", 15, "4870006003"),
        ("Salfetka (100 dona)", "HR004", 5000, 8500, "dona", 20, "4870006004"),
        ("Chiqib ketadigan qop 30x40", "HR005", 9000, 15000, "dona", 10, "4870006005"),
        ("Stakan plastik (50 dona)", "HR006", 12000, 19000, "dona", 8, "4870006006"),
    ],
    "Gigiena va kimyo": [
        ("Sovun «Dove»", "GH001", 11000, 17000, "dona", 15, "4870007001"),
        ("Shampun «Head&Shoulders» 400ml", "GH002", 26000, 38000, "dona", 10, "4870007002"),
        ("Tish pastasi «Colgate»", "GH003", 14000, 21000, "dona", 15, "4870007003"),
        ("Dezodorant «Rexona»", "GH004", 21000, 31000, "dona", 10, "4870007004"),
        ("Yuvish vositasi «Domestos»", "GH005", 17000, 25000, "dona", 10, "4870007005"),
    ],
    "Elektronika": [
        ("Quloqchin TWS", "EL001", 85000, 149000, "dona", 6, "4870008001"),
        ("USB kabel Type-C 1m", "EL002", 12000, 25000, "dona", 15, "4870008002"),
        ("Zaryadlagich 20W", "EL003", 35000, 65000, "dona", 10, "4870008003"),
        ("Powerbank 10000mAh", "EL004", 95000, 159000, "dona", 5, "4870008004"),
        ("Element AA (4 dona)", "EL005", 9000, 16000, "dona", 20, "4870008005"),
        ("LED lampa 12W", "EL006", 18000, 32000, "dona", 12, "4870008006"),
    ],
    "Kiyim-kechak": [
        ("Koylak oddiy (M/L/XL)", "KL001", 32000, 59000, "dona", 10, "4870009001"),
        ("Paypoq (juft)", "KL002", 12000, 22000, "dona", 15, "4870009002"),
        ("Qo'lqop", "KL003", 15000, 28000, "dona", 8, "4870009003"),
        ("Do'ppi", "KL004", 14000, 26000, "dona", 10, "4870009004"),
    ],
    "Xizmatlar": [
        ("Qadoq qoplash", "XS001", 0, 5000, "xizmat", 0, ""),
        ("Mahsulot yetkazib berish", "XS002", 0, 20000, "xizmat", 0, ""),
        ("Nusxa xizmati", "XS003", 0, 3000, "xizmat", 0, ""),
    ],
}

# variantli mahsulot: asosiy nom -> variantlar
VARIANTS = {
    "Koylak oddiy (M/L/XL)": ["M", "L", "XL"],
}

SUPPLIERS = [
    ("«Alfa Distributsiya» MChJ", "+998 71 244-11-22", "sales@alfa.uz", "Toshkent, Sergeli"),
    ("«Sut Zavodi» AK", "+998 71 277-33-44", "info@sutzavod.uz", "Toshkent vil., Yangiyo'l"),
    ("«Fruit Export» MChJ", "+998 90 123-45-67", "of@fruitexport.uz", "Farg'ona vil."),
    ("«TexnoServis»", "+998 71 205-90-90", "shop@technoservis.uz", "Toshkent, Chilonzor"),
    ("«Nonvoyi» IP", "+998 93 555-66-77", "", "Toshkent, Olmazor"),
]

CUSTOMERS = [
    ("Aliyeva Nigora", "+998 90 111-22-33", "NIG0001", 2, "Uy bekasi"),
    ("Ismoilov Sardor", "+998 91 222-33-44", "NIG0002", 5, "Ofis menejeri"),
    ("Yusupova Kamola", "+998 93 333-44-55", "NIG0003", 0, "Ustoz"),
    ("Toshpo'latov Anvar", "+998 97 444-55-66", "NIG0004", 10, "Ulgurji mijoz"),
    ("Qodirova Zilola", "+998 99 555-66-77", "NIG0005", 3, "Talaba"),
    ("Mirzayev Otabek", "+998 94 666-77-88", "NIG0006", 7, "Kafe egasi"),
    ("Abdullayeva Gulnora", "+998 88 777-88-99", "NIG0007", 0, "Shifokor"),
    ("Sultonov Bahodir", "+998 90 888-99-00", "NIG0008", 1, "Haydovchi"),
]


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return one(conn, "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,)) is not None


def seed(db_path: str | None = None, keep: bool = False, history: bool = True) -> int:
    """Bazani yaratadi va demo ma'lumot bilan to'ldiradi.

    history=False — tarixiy savdolar/smenalar yaratilmaydi (testlar uchun tez).
    """
    db_path = db_path or Config.DB_PATH
    if not keep and os.path.exists(db_path):
        for suffix in ("", "-wal", "-shm"):
            p = db_path + suffix
            if os.path.exists(p):
                os.remove(p)
    init_db(db_path)
    conn = connect(db_path)
    try:
        return _seed(conn, history=history)
    finally:
        conn.close()


def _seed_loyalty_opening(conn: sqlite3.Connection, customer_id: int, points: int,
                          created_at: str) -> None:
    """Mijozning boshlang'ich balini ballar jurnaliga yozadi.

    MUHIM: `customers.points` — bu mijoz balining YIG'INDISI. U har doim
    `loyalty_transactions` yozuvlari bilan mos kelishi kerak (tekshiruv:
    `tools/check_integrity.py`). Avval demo mijozlarga ball bevosita
    `points` ustuniga yozilar, jurnalga hech narsa tushmas edi — shuning
    uchun hisobotda «ball 823 != 0» kabi farq chiqar edi.
    """
    if not points:
        return
    conn.execute(
        "INSERT INTO loyalty_transactions(customer_id, points, kind, note, created_at) "
        "VALUES(?,?,?,?,?)",
        (customer_id, int(points), "opening", "Boshlang'ich ball (demonstratsiya)",
         created_at))


def _seed(conn: sqlite3.Connection, history: bool = True) -> int:
    ts = now()

    # ---------------------------------------------------------------- sozlamalar
    for k, v in {
        "company_name": "«Namuna Savdo» MMM",
        "company_address": "Toshkent sh., Navoiy ko'chasi 10",
        "company_phone": "+998 71 200-10-10",
        "company_tax_id": "308 612 457",
        "receipt_footer": "Xaridingiz uchun rahmat! Ishonch bilan qayting.",
        "tax_percent": "15", "tax_included": "1",
        "loyalty_rate": "1", "loyalty_step": "10000", "loyalty_value": "100",
        "cash_round": "100", "allow_negative_stock": "0",
        "require_customer_refund": "1", "pin_length_min": "4",
    }.items():
        set_setting(conn, k, v)

    # ---------------------------------------------------------------- obyektlar
    loc_ids: list[int] = []
    for name, addr, phone, main in LOCATIONS:
        row = one(conn, "SELECT id FROM locations WHERE name = ?", (name,))
        if row:
            loc_ids.append(row["id"])
        else:
            cur = conn.execute("INSERT INTO locations(name, address, phone, is_main) VALUES(?,?,?,?)",
                               (name, addr, phone, main))
            loc_ids.append(cur.lastrowid)
    main_loc, wh_loc, branch_loc = loc_ids[0], loc_ids[1], loc_ids[2]

    # ---------------------------------------------------------------- xodimlar
    for login, name, pw, pin, role, perms in USERS:
        if one(conn, "SELECT id FROM users WHERE login = ?", (login,)):
            continue
        import json
        conn.execute(
            "INSERT INTO users(login, name, password_hash, pin, role, perms, active, commission, "
            "created_at) VALUES(?,?,?,?,?,?,1,?,?)",
            (login, name, hash_password(pw), hash_password(pin) if pin else None,
             role, json.dumps(perms),
             5.0 if role in ("seller", "cashier") else 0, ts),
        )

    # ---------------------------------------------------------------- kategoriyalar
    cat_ids: dict[str, int] = {}
    for cname in CATS:
        row = one(conn, "SELECT id FROM categories WHERE name = ?", (cname,))
        if row:
            cat_ids[cname] = row["id"]
        else:
            cur = conn.execute("INSERT INTO categories(name, color) VALUES(?,?)",
                               (cname, CAT_COLORS.get(cname, "#2f6df6")))
            cat_ids[cname] = cur.lastrowid

    # ---------------------------------------------------------------- yetkazib beruvchilar
    sup_ids: list[int] = []
    for name, phone, email, addr in SUPPLIERS:
        row = one(conn, "SELECT id FROM suppliers WHERE name = ?", (name,))
        if row:
            sup_ids.append(row["id"])
        else:
            cur = conn.execute("INSERT INTO suppliers(name, phone, email, address) VALUES(?,?,?,?)",
                               (name, phone, email, addr))
            sup_ids.append(cur.lastrowid)

    # ---------------------------------------------------------------- mahsulotlar
    existing = scalar(conn, "SELECT COUNT(*) FROM products", (), 0)
    prod_count = 0
    prod_ids: list[tuple[int, float]] = []   # (id, narx) — savdolar uchun
    for cname, items in CATALOG.items():
        for (pname, sku, cost, price, unit, minq, bar) in items:
            if one(conn, "SELECT id FROM products WHERE sku = ?", (sku,)):
                continue
            is_service = unit == "xizmat"
            variants = VARIANTS.get(pname)
            if variants:
                cur = conn.execute(
                    "INSERT INTO products(sku, barcode, name, category_id, supplier_id, unit, "
                    "cost_price, price, tax_percent, track_stock, min_stock, is_service, "
                    "created_at) VALUES(?,?,?,?,?,?,?,?,?,0,0,0,?)",
                    (sku, bar, pname.replace(" (M/L/XL)", ""), cat_ids[cname],
                     random.choice(sup_ids), unit, money(cost), money(price), 15, ts))
                parent = cur.lastrowid
                prod_count += 1
                for vi, vlabel in enumerate(variants):
                    vprice = price + vi * 2000
                    cur = conn.execute(
                        "INSERT INTO products(sku, barcode, parent_id, variant_label, name, "
                        "category_id, supplier_id, unit, cost_price, price, tax_percent, "
                        "track_stock, min_stock, created_at) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,?,1,?,?)",
                        (f"{sku}-{vlabel}", f"{bar}{vi + 1}", parent, vlabel,
                         f"{pname.replace(' (M/L/XL)', '')} ({vlabel})", cat_ids[cname],
                         random.choice(sup_ids), unit, money(cost + vi * 1000), money(vprice),
                         15, minq, ts))
                    prod_ids.append((cur.lastrowid, vprice))
                    prod_count += 1
                continue
            cur = conn.execute(
                "INSERT INTO products(sku, barcode, name, category_id, supplier_id, unit, "
                "cost_price, price, tax_percent, track_stock, min_stock, is_service, created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (sku, bar, pname, cat_ids[cname], random.choice(sup_ids), unit,
                 money(cost), money(price), 0 if is_service else 15,
                 0 if is_service else 1, 0 if is_service else minq, 1 if is_service else 0, ts))
            prod_ids.append((cur.lastrowid, price))
            prod_count += 1

    # ---------------------------------------------------------------- qoldiq
    if scalar(conn, "SELECT COUNT(*) FROM stock_levels", (), 0) == 0:
        for pid, price in prod_ids:
            row = one(conn, "SELECT track_stock, min_stock, cost_price FROM products WHERE id = ?",
                      (pid,))
            if not row or not row["track_stock"]:
                continue
            base = max(4, int(row["min_stock"] * 1.6))
            qty_main = round(random.uniform(base * 0.15, base * 2.2), 0)
            qty_wh = round(random.uniform(base * 1.5, base * 6), 0)
            qty_br = round(random.uniform(0, base * 0.9), 0)
            for loc, qty in ((main_loc, qty_main), (wh_loc, qty_wh), (branch_loc, qty_br)):
                if qty <= 0:
                    continue
                conn.execute("INSERT OR REPLACE INTO stock_levels(product_id, location_id, qty) "
                             "VALUES(?,?,?)", (pid, loc, qty))
                conn.execute("INSERT INTO stock_movements(product_id, location_id, qty, kind, ref, "
                             "user_id, created_at) VALUES(?,?,?,?,?,?,?)",
                             (pid, loc, qty, "initial", "DEMO-BOSHLASH", 1, ts))

    # ---------------------------------------------------------------- mijozlar
    cust_ids: list[int] = []
    for name, phone, card, disc, tag in CUSTOMERS:
        row = one(conn, "SELECT id FROM customers WHERE card_number = ?", (card,))
        if row:
            cust_ids.append(row["id"])
            continue
        start_points = random.randint(0, 900)
        cur = conn.execute(
            "INSERT INTO customers(name, phone, card_number, points, discount_percent, tags, "
            "marketing_ok, created_at) VALUES(?,?,?,?,?,?,?,?)",
            (name, phone, card, start_points, disc, tag,
             1 if random.random() > 0.4 else 0, ts))
        cid = cur.lastrowid
        cust_ids.append(cid)
        _seed_loyalty_opening(conn, cid, start_points, ts)

    # Mavjud bazalar (keep=True) uchun: demo mijozlar oldin yaratilgan, lekin
    # boshlang'ich ballari jurnalga yozilmagan edi — shu yozuvlarni qo'shamiz.
    # FAQAT demo mijozlar (karta raqami CUSTOMERS ro'yxatidagilar): haqiqiy
    # mijozda ballar farqi chiqsa, bu haqiqiy izchillik xatosi — uni
    # «boshlang'ich ball» deb yozib yashirish noto'g'ri bo'lardi.
    demo_cards = {c[2] for c in CUSTOMERS}
    for row in q(conn, "SELECT id, points, created_at FROM customers"):
        cust = one(conn, "SELECT card_number FROM customers WHERE id = ?", (row["id"],))
        if not cust or cust["card_number"] not in demo_cards:
            continue
        used = scalar(conn, "SELECT COALESCE(SUM(points), 0) FROM loyalty_transactions "
                            "WHERE customer_id = ?", (row["id"],), 0)
        diff = int(row["points"] or 0) - int(used or 0)
        if diff:
            _seed_loyalty_opening(conn, row["id"], diff, row["created_at"] or ts)

    # ---------------------------------------------------------------- aksiyalar
    if scalar(conn, "SELECT COUNT(*) FROM promotions", (), 0) == 0:
        conn.execute("INSERT INTO promotions(name, kind, value, min_amount, category_id, priority, "
                     "stackable, active) VALUES(?,?,?,?,?,?,?,1)",
                     ("Ichimliklarga 10% chegirma", "percent", 10, money(20000),
                      cat_ids["Ichimliklar"], 10, 0))
        conn.execute("INSERT INTO promotions(name, kind, value, min_amount, category_id, priority, "
                     "stackable, active) VALUES(?,?,?,?,?,?,?,1)",
                     ("30 000 so'mdan ortiq savdoga 2 000 so'm chegirma", "amount", money(2000),
                      money(30000), None, 20, 1))
        conn.execute("INSERT INTO promotions(name, kind, value, min_qty, free_qty, category_id, "
                     "priority, stackable, active) VALUES(?,?,?,?,?,?,?,?,1)",
                     ("Mevalar: 3 dona olsangiz, 1 dona bepul", "bogo", 0, 3, 1,
                      cat_ids["Mevalar va sabzavotlar"], 5, 0))

    # ---------------------------------------------------------------- xarid buyurtmalari
    if scalar(conn, "SELECT COUNT(*) FROM purchase_orders", (), 0) == 0:
        _make_pos(conn, prod_ids, sup_ids, [main_loc, wh_loc], ts)

    # ---------------------------------------------------------------- tarixiy savdolar
    if history and scalar(conn, "SELECT COUNT(*) FROM sales", (), 0) == 0:
        _make_history(conn, prod_ids, cust_ids, loc_ids, ts)

    conn.commit()
    return prod_count or scalar(conn, "SELECT COUNT(*) FROM products", (), 0)


CAT_COLORS = {
    "Ichimliklar": "#2f6df6", "Non va qandolatchilik": "#c98a2b",
    "Sut mahsulotlari": "#4aa3df", "Go'sht va kolbasa": "#d1495b",
    "Mevalar va sabzavotlar": "#2e9e5b", "Uy-ro'zg'or buyumlari": "#7b61ff",
    "Gigiena va kimyo": "#00a6a6", "Elektronika": "#555f77",
    "Kiyim-kechak": "#e0679a", "Xizmatlar": "#8a8f98",
}


def _make_pos(conn, prod_ids, sup_ids, locs, ts):
    from pos.db import next_number
    picks = random.sample(prod_ids, k=min(18, len(prod_ids)))
    specs = [("draft", picks[:4]), ("sent", picks[4:9]), ("partial", picks[9:14])]
    for status, lines in specs:
        num = next_number(conn, "purchase_orders", "number", "XARID")
        cur = conn.execute(
            "INSERT INTO purchase_orders(number, supplier_id, location_id, status, expected_at, "
            "note, created_by, created_at) VALUES(?,?,?,?,?,?,1,?)",
            (num, random.choice(sup_ids), random.choice(locs), status,
             (date.today() + timedelta(days=random.randint(1, 10))).isoformat(),
             "Demo buyurtma", ts))
        po = cur.lastrowid
        for pid, price in lines:
            row = one(conn, "SELECT cost_price FROM products WHERE id = ?", (pid,))
            qty = round(random.uniform(5, 60))
            rec = round(qty * random.uniform(0.2, 0.7)) if status == "partial" else 0
            conn.execute("INSERT INTO po_lines(po_id, product_id, qty, received_qty, unit_cost) "
                         "VALUES(?,?,?,?,?)", (po, pid, qty, rec, int(row["cost_price"])))


def _make_history(conn, prod_ids, cust_ids, loc_ids, ts):
    """Oxirgi 45 kunlik real savdo tarixi — hisobotlar jonli ko'rinishi uchun."""
    from pos.services.sales import create_sale, preview
    from pos.db import settings_map

    settings = settings_map(conn)
    sellers = [dict(r) for r in conn.execute(
        "SELECT * FROM users WHERE role IN ('seller','cashier','manager') AND active = 1").fetchall()]
    if not sellers:
        return
    avail = [(pid, price) for pid, price in prod_ids
             if one(conn, "SELECT 1 FROM products WHERE id = ? AND track_stock = 0", (pid,))
             or scalar(conn, "SELECT COALESCE(SUM(qty),0) FROM stock_levels WHERE product_id = ?",
                       (pid,), 0) > 0]
    day = date.today() - timedelta(days=44)
    shift_seq = 0
    while day <= date.today():
        wd = day.weekday()
        base = 9 if wd >= 4 else 6
        n_sales = random.randint(max(2, base - 3), base + 6)
        for loc in (loc_ids[0], loc_ids[2]):
            seller = random.choice(sellers)
            shift_seq += 1
            opened = datetime.combine(day, datetime.min.time()).replace(hour=9, minute=0)
            cur = conn.execute(
                "INSERT INTO shifts(number, user_id, location_id, opening_cash, status, "
                "opened_at) VALUES(?,?,?,?,?,?)",
                (f"SM-{day.strftime('%Y%m%d')}-{shift_seq:02d}", seller["id"], loc,
                 money(200000), "open", opened.strftime("%Y-%m-%d %H:%M:%S")))
            shift_id = cur.lastrowid
            for _ in range(random.randint(2, max(3, n_sales))):
                picks = random.sample(avail, k=random.randint(1, 5))
                items = [{"product_id": pid, "qty": round(random.uniform(1, 3), 2)}
                         for pid, _ in picks]
                cust = random.choice(cust_ids) if random.random() < 0.35 else None
                hour = random.randint(9, 19)
                payload = {
                    "kind": "sale", "items": items, "customer_id": cust,
                    "payments": [{"method": random.choices(
                        ["cash", "card", "transfer"], weights=[45, 45, 10])[0],
                        "amount": None}],
                }
                try:
                    # summani oldindan hisoblab, to'lovni to'liq qilib beramiz
                    # (preview qiymatlari SO'M da — create_sale ichida money() tiyinga o'tkazadi)
                    p = preview(conn, {"items": items, "customer_id": cust}, settings,
                                seller, loc)
                    payload["payments"] = [{"method": payload["payments"][0]["method"],
                                            "amount": p["total"]}]
                    payload["tip"] = 500 if random.random() < 0.08 else 0
                    create_sale(conn, payload, seller, loc, settings, shift_id=shift_id)
                except Exception:
                    continue
            # smenani yopamiz (bugungisidan tashqari)
            if day < date.today():
                exp = scalar(conn, "SELECT COALESCE(SUM(CASE WHEN p.method='cash' THEN p.amount + "
                                   "p.tip ELSE 0 END),0) FROM payments p JOIN sales s ON s.id = "
                                   "p.sale_id WHERE s.shift_id = ?", (shift_id,), 0) + money(200000)
                diff = money(random.choice([0, 0, 0, 0, 200, -200, 1000, -1000]))
                conn.execute(
                    "UPDATE shifts SET status='closed', closed_at = ?, expected_cash = ?, "
                    "counted_cash = ?, difference = ? WHERE id = ?",
                    (datetime.combine(day, datetime.min.time()).replace(hour=20).strftime(
                        "%Y-%m-%d %H:%M:%S"), exp, exp + diff, diff, shift_id))
        day += timedelta(days=1)


if __name__ == "__main__":
    keep = "--keep" in sys.argv
    path = Config.DB_PATH
    n = seed(path, keep=keep)
    print(f"Baza tayyor: {path}")
    print(f"Mahsulotlar soni: {n}")
    print("Kirish: admin / admin123  (yoki PIN 1111)")
