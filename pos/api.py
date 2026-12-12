"""REST API qatlami (barcha panelchalar shu API orqali ishlaydi)."""
from __future__ import annotations

import functools
import json
import sqlite3
from datetime import date, datetime, timedelta

from flask import Blueprint, Response, current_app, g, jsonify, request

from pos import auth
from pos.db import (audit, fmt_money, get_setting, get_settings, hash_password, money, next_number, now, one,
                    q, scalar, set_setting, settings_for_client, settings_map, tx)
from pos.services import inventory as inv
from pos.services import reports as rep
from pos.services import sales as svc
from pos.services import shifts as shv
from pos.services.common import BizError, add_stock, find_product, product_payload, set_stock
from pos.services.pricing import active_promotions

api_bp = Blueprint("api", __name__, url_prefix="/api")


# ------------------------------------------------------------------ yordamchilar
def api(view):
    """Xatolarni JSONga aylantiradi."""
    @functools.wraps(view)
    def wrapper(*a, **kw):
        try:
            return view(*a, **kw)
        except BizError as e:
            return jsonify({"error": str(e)}), 400
        except sqlite3.OperationalError as e:
            # "database is locked" — ikki yozuv bir vaqtda. Klientga tushuntirish
            # bilan qaytamiz (500 o'rniga 409), brauzer amalni qayta urinadi.
            if "locked" in str(e).lower() or "busy" in str(e).lower():
                return jsonify({"error": "Baza band — birozdan so'ng qayta urinib ko'ring"}), 409
            raise
        except sqlite3.IntegrityError as e:
            # UNIQUE/FK buzilishi — foydalanuvchiga 500 ko'rsatmaymiz, lekin
            # ichki sxema tafsilotini (`UNIQUE constraint failed: users.login`)
            # ham chiqarmaymiz: u hujjat tuzilishini ochib beradi.
            current_app.logger.warning("IntegrityError: %s", e)
            return jsonify({"error": "Bunday yozuv allaqachon mavjud yoki "
                                     "bog'liq ma'lumot yetishmaydi"}), 409
    return wrapper


def transactional(view):
    """Handler'dagi barcha yozuvlarni BITTA tranzaksiyada bajaradi.

    `@api` dan ICHKORI bo'lishi kerak: xato bo'lsa avval ROLLBACK bo'ladi,
    keyin xato JSON'ga aylanadi. Ikki foyda: «yarim hujjat» qolmaydi va
    parallel so'rovlar (bir xil hujjat raqami, ballarni bir-birining ustiga
    yozish) bloklanadi.
    """
    @functools.wraps(view)
    def wrapper(*a, **kw):
        with tx(g.db):
            return view(*a, **kw)
    return wrapper


def body() -> dict:
    data = request.get_json(silent=True)
    if data is None and request.form:
        data = request.form.to_dict()
    return data or {}


def arg(name: str, default=None):
    v = request.args.get(name)
    return default if v in (None, "") else v


def int_arg(name: str, default: int = 0) -> int:
    try:
        return int(request.args.get(name, default))
    except (TypeError, ValueError):
        return default


def daterange(default_days: int = 29) -> tuple[str, str]:
    d2 = str(arg("to") or date.today().isoformat())
    d1 = str(arg("from") or (date.today() - timedelta(days=default_days)).isoformat())
    return d1, d2


def scope_location() -> int | None:
    if auth.has_perm(g.user, "*") or auth.has_perm(g.user, "reports"):
        v = request.args.get("location_id")
        if v in (None, "", "0", "all"):
            return None
        try:
            return int(v)
        except (TypeError, ValueError):
            raise BizError("location_id son bo'lishi kerak")
    return g.location_id


# ------------------------------------------------------------------ bootstrap
@api_bp.route("/bootstrap")
@api
def bootstrap():
    shift = shv.current_shift(g.db, g.user["id"]) if g.user else None
    cats = [dict(r) for r in q(g.db, "SELECT * FROM categories ORDER BY name")]
    return jsonify({
        "user": {"id": g.user["id"], "name": g.user["name"], "login": g.user["login"],
                 "role": g.user["role"], "perms": sorted(
                     auth.ROLE_PERMS.get(g.user["role"], set()) | set(auth.user_perms(g.user)))},
        "roles": auth.ROLES,
        # BRAUZERGA so'm birlikda: panelcha loyalty_value / cash_round ni so'm
        # deb hisoblaydi (settings_map tiyin beradi — servislar uchun).
        "settings": settings_for_client(g.settings),
        "locations": g.locations,
        "location_id": g.location_id,
        "location": g.location,
        "categories": cats,
        "shift": shv.shift_report(g.db, shift["id"]) if shift else None,
        "csrf": g.csrf,
        "server_time": now(),
    })


# ------------------------------------------------------------------ mahsulotlar
@api_bp.route("/products")
@auth.perm_required("products.view", api=True)
@api
def products_list():
    search = str(arg("search") or "").strip()
    cat = int_arg("category_id", 0)
    limit = min(int_arg("limit", 200), 1000)
    offset = int_arg("offset", 0)
    sql = "SELECT * FROM products WHERE 1=1"
    args: list = []
    if not request.args.get("all"):
        sql += " AND active = 1"
    if search:
        like = f"%{search}%"
        sql += (" AND (name LIKE ? OR sku LIKE ? OR barcode LIKE ? OR note LIKE ?)")
        args += [like, like, like, like]
    if cat:
        sql += (" AND (category_id = ? OR category_id IN "
                "(SELECT id FROM categories WHERE parent_id = ?))")
        args += [cat, cat]
    if arg("supplier_id"):
        sql += " AND supplier_id = ?"
        args.append(int_arg("supplier_id"))
    if arg("only_variants") == "1":
        sql += " AND parent_id IS NOT NULL"
    else:
        sql += " AND parent_id IS NULL"
    sql += " ORDER BY name LIMIT ? OFFSET ?"
    args += [limit, offset]
    rows = q(g.db, sql, args)
    total = scalar(g.db, sql.replace("SELECT *", "SELECT COUNT(*)").split(" ORDER BY")[0],
                   args[:-2], 0)
    return jsonify({"items": product_payload(g.db, rows, g.location_id), "total": total})


@api_bp.route("/products/scan/<code>")
@auth.perm_required("products.view", api=True)
@api
def product_scan(code):
    prod = find_product(g.db, code)
    if prod is None:
        return jsonify({"error": f"«{code}» bo'yicha mahsulot topilmadi"}), 404
    data = product_payload(g.db, [prod], g.location_id)[0]
    if prod["parent_id"]:
        par = one(g.db, "SELECT * FROM products WHERE id = ?", (prod["parent_id"],))
        if par:
            data["parent"] = product_payload(g.db, [par], g.location_id)[0]
    return jsonify(data)


@api_bp.route("/products/<int:pid>")
@auth.perm_required("products.view", api=True)
@api
def product_get(pid):
    row = one(g.db, "SELECT * FROM products WHERE id = ?", (pid,))
    if row is None:
        return jsonify({"error": "Mahsulot topilmadi"}), 404
    data = product_payload(g.db, [row], g.location_id)[0]
    data["variants"] = product_payload(
        g.db, list(q(g.db, "SELECT * FROM products WHERE parent_id = ? ORDER BY variant_label",
                     (pid,))), g.location_id)
    data["movements"] = [dict(r) for r in q(
        g.db, "SELECT m.*, l.name AS loc_name FROM stock_movements m "
              "LEFT JOIN locations l ON l.id = m.location_id "
              "WHERE m.product_id = ? ORDER BY m.id DESC LIMIT 40", (pid,))]
    data["history"] = [dict(r) for r in q(
        g.db, "SELECT s.number, s.created_at, si.qty, si.price, si.line_total FROM sale_items si "
              "JOIN sales s ON s.id = si.sale_id WHERE si.product_id = ? "
              "ORDER BY si.id DESC LIMIT 20", (pid,))]
    return jsonify(data)


@api_bp.route("/products", methods=["POST"])
@auth.perm_required("products.edit", api=True)
@api
@transactional
def product_save():
    pid = inv.save_product(g.db, body(), g.user, request.remote_addr or "")
    return jsonify({"id": pid})


@api_bp.route("/products/<int:pid>", methods=["DELETE"])
@auth.perm_required("products.edit", api=True)
@api
@transactional
def product_delete(pid):
    inv.delete_product(g.db, pid, g.user, request.remote_addr or "")
    return jsonify({"ok": True})


@api_bp.route("/products/<int:pid>/variants", methods=["POST"])
@auth.perm_required("products.edit", api=True)
@api
def variant_add(pid):
    par = one(g.db, "SELECT * FROM products WHERE id = ?", (pid,))
    if par is None:
        return jsonify({"error": "Asosiy mahsulot topilmadi"}), 404
    label = str(body().get("variant_label") or "").strip()
    if not label:
        raise BizError("Variant nomi bo'sh")
    data = body()
    data["id"] = None
    data["name"] = data.get("name") or f"{par['name']} {label}"
    data["sku"] = data.get("sku") or f"{par['sku']}-{label}"
    data["barcode"] = data.get("barcode") or ""
    data["category_id"] = par["category_id"]
    data["supplier_id"] = par["supplier_id"]
    data["unit"] = par["unit"]
    data["tax_percent"] = par["tax_percent"]
    data.setdefault("price", par["price"])
    data.setdefault("cost_price", par["cost_price"])
    new_id = inv.save_product(g.db, data, g.user, request.remote_addr or "")
    with tx(g.db):
        g.db.execute("UPDATE products SET parent_id = ?, variant_label = ? WHERE id = ?",
                     (pid, label, new_id))
    return jsonify({"id": new_id})


# ------------------------------------------------------------------ katalog/referens
@api_bp.route("/categories")
@api
def categories_list():
    return jsonify([dict(r) for r in q(
        g.db, "SELECT c.*, (SELECT COUNT(*) FROM products p WHERE p.category_id = c.id) AS cnt "
              "FROM categories c ORDER BY c.name")])


@api_bp.route("/categories", methods=["POST"])
@auth.perm_required("products.edit", api=True)
@api
@transactional
def category_save():
    data = body()
    name = str(data.get("name") or "").strip()
    if not name:
        raise BizError("Kategoriya nomi bo'sh")
    if data.get("id"):
        g.db.execute("UPDATE categories SET name = ?, parent_id = ?, color = ? WHERE id = ?",
                     (name, data.get("parent_id") or None, data.get("color") or "#2f6df6",
                      int(data["id"])))
        return jsonify({"id": int(data["id"])})
    cur = g.db.execute("INSERT INTO categories(name, parent_id, color) VALUES(?,?,?)",
                       (name, data.get("parent_id") or None, data.get("color") or "#2f6df6"))
    return jsonify({"id": cur.lastrowid})


@api_bp.route("/categories/<int:cid>", methods=["DELETE"])
@auth.perm_required("products.edit", api=True)
@api
@transactional
def category_delete(cid):
    g.db.execute("UPDATE products SET category_id = NULL WHERE category_id = ?", (cid,))
    g.db.execute("DELETE FROM categories WHERE id = ?", (cid,))
    return jsonify({"ok": True})


@api_bp.route("/suppliers")
@auth.perm_any_required("orders.view", "products.view")
@api
def suppliers_list():
    # Mahsulot sahifasidagi ro'yxat uchun faqat nomi yetarli; yetkazib
    # beruvchi telefon/ Manzili esa faqat buyurtma bo'limiga beriladi.
    cols = ("s.*" if auth.has_perm(g.user, "orders.view")
            else "s.id, s.name, s.active")
    return jsonify([dict(r) for r in q(
        g.db, f"SELECT {cols}, (SELECT COUNT(*) FROM products p WHERE p.supplier_id = s.id) AS cnt "
              "FROM suppliers s WHERE s.active = 1 ORDER BY s.name")])


@api_bp.route("/suppliers", methods=["POST"])
@auth.perm_required("orders.edit", api=True)
@api
@transactional
def supplier_save():
    d = body()
    if not str(d.get("name") or "").strip():
        raise BizError("Yetkazib beruvchi nomi bo'sh")
    if d.get("id"):
        g.db.execute("UPDATE suppliers SET name=?, phone=?, email=?, address=?, note=? WHERE id=?",
                     (d["name"], d.get("phone", ""), d.get("email", ""), d.get("address", ""),
                      d.get("note", ""), int(d["id"])))
        return jsonify({"id": int(d["id"])})
    cur = g.db.execute(
        "INSERT INTO suppliers(name, phone, email, address, note) VALUES(?,?,?,?,?)",
        (d["name"], d.get("phone", ""), d.get("email", ""), d.get("address", ""),
         d.get("note", "")))
    return jsonify({"id": cur.lastrowid})


@api_bp.route("/units")
@api
def units():
    return jsonify(["dona", "kg", "l", "m", "m²", "m³", "quti", "paket", "smena", "soat"])


# ------------------------------------------------------------------ mijozlar
# O'QISH: mijozlar bo'limi (`customers`) yoki terminal (`pos`) — sotuvchi va
# kassir ham chekda mijozni aniqlashi kerak. Yozish/o'chirish faqat `customers`.
@api_bp.route("/customers")
@auth.perm_any_required("customers", "pos")
@api
def customers_list():
    search = str(arg("search") or "").strip()
    sql = "SELECT * FROM customers WHERE 1=1"
    args: list = []
    if search:
        like = f"%{search}%"
        sql += " AND (name LIKE ? OR phone LIKE ? OR card_number LIKE ? OR email LIKE ?)"
        args += [like, like, like, like]
    sql += " ORDER BY name LIMIT ?"
    args.append(min(int_arg("limit", 100), 500))
    return jsonify([dict(r) for r in q(g.db, sql, args)])


@api_bp.route("/customers/by-card/<card>")
@auth.perm_any_required("customers", "pos")
@api
def customer_by_card(card):
    row = one(g.db, "SELECT * FROM customers WHERE card_number = ? OR phone = ?", (card, card))
    if row is None:
        return jsonify({"error": f"«{card}» mijoz topilmadi"}), 404
    return jsonify(dict(row))


@api_bp.route("/customers/<int:cid>")
@auth.perm_any_required("customers", "pos")
@api
def customer_get(cid):
    row = one(g.db, "SELECT * FROM customers WHERE id = ?", (cid,))
    if row is None:
        return jsonify({"error": "Mijoz topilmadi"}), 404
    d = dict(row)
    d["sales"] = rep.sales_list(g.db, customer_id=cid, limit=30)
    d["loyalty"] = [dict(r) for r in q(
        g.db, "SELECT lt.*, s.number FROM loyalty_transactions lt "
              "LEFT JOIN sales s ON s.id = lt.sale_id WHERE lt.customer_id = ? "
              "ORDER BY lt.id DESC LIMIT 40", (cid,))]
    return jsonify(d)


@api_bp.route("/customers", methods=["POST"])
@auth.perm_required("customers", api=True)
@api
@transactional
def customer_save():
    d = body()
    name = str(d.get("name") or "").strip()
    if not name:
        raise BizError("Mijoz ismi bo'sh")
    card = str(d.get("card_number") or "").strip() or None
    if card:
        dup = one(g.db, "SELECT id FROM customers WHERE card_number = ? AND id <> ?",
                  (card, d.get("id") or 0))
        if dup:
            raise BizError("Bu karta raqami boshqa mijozda mavjud")
    if d.get("id"):
        g.db.execute(
            "UPDATE customers SET name=?, phone=?, email=?, card_number=?, discount_percent=?, "
            "tags=?, note=?, marketing_ok=? WHERE id=?",
            (name, d.get("phone", ""), d.get("email", ""), card,
             float(d.get("discount_percent") or 0), d.get("tags", ""), d.get("note", ""),
             1 if d.get("marketing_ok") else 0, int(d["id"])))
        cid = int(d["id"])
    else:
        cur = g.db.execute(
            "INSERT INTO customers(name, phone, email, card_number, discount_percent, tags, note, "
            "marketing_ok, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (name, d.get("phone", ""), d.get("email", ""), card,
             float(d.get("discount_percent") or 0), d.get("tags", ""), d.get("note", ""),
             1 if d.get("marketing_ok") else 0, now()))
        cid = cur.lastrowid
    audit(g.db, g.user["id"], "customer.save", "customer", cid, name, request.remote_addr or "")
    return jsonify({"id": cid})


@api_bp.route("/customers/<int:cid>/points", methods=["POST"])
@auth.perm_required("customers", api=True)
@api
@transactional
def customer_points(cid):
    d = body()
    pts = int(d.get("points") or 0)
    row = one(g.db, "SELECT * FROM customers WHERE id = ?", (cid,))
    if row is None:
        return jsonify({"error": "Mijoz topilmadi"}), 404
    if row["points"] + pts < 0:
        raise BizError("Ballar manfiy bo'lib qoladi")
    g.db.execute("UPDATE customers SET points = points + ? WHERE id = ?", (pts, cid))
    g.db.execute(
        "INSERT INTO loyalty_transactions(customer_id, points, kind, note, user_id, created_at) "
        "VALUES(?,?,?,?,?,?)",
        (cid, pts, "adjust", d.get("note") or "Qo'lda o'zgartirildi", g.user["id"], now()))
    audit(g.db, g.user["id"], "customer.points", "customer", cid, f"{pts:+d} ball",
          request.remote_addr or "")
    # Yangi ballni bazadan o'qiymiz: eski (eski) qiymatni qaytarsang,
    # parallel o'zgarishda brauzerga noto'g'ri yig'indi ko'rinardi.
    left = scalar(g.db, "SELECT points FROM customers WHERE id = ?", (cid,), 0)
    return jsonify({"points": left})


@api_bp.route("/customers/<int:cid>", methods=["DELETE"])
@auth.perm_required("customers", api=True)
@api
@transactional
def customer_delete(cid):
    used = scalar(g.db, "SELECT COUNT(*) FROM sales WHERE customer_id = ?", (cid,), 0)
    if used:
        raise BizError("Bu mijozda savdolar bor — o'chirib bo'lmaydi")
    g.db.execute("DELETE FROM customers WHERE id = ?", (cid,))
    return jsonify({"ok": True})


# ------------------------------------------------------------------ savdo
@api_bp.route("/preview", methods=["POST"])
@auth.perm_required("pos", api=True)
@api
def cart_preview():
    return jsonify(svc.preview(g.db, body(), g.settings, g.user, g.location_id))


@api_bp.route("/sales", methods=["POST"])
@auth.perm_required("pos", api=True)
@api
@transactional
def sale_create():
    d = body()
    if d.get("kind") in ("return", "exchange") and not auth.has_perm(g.user, "returns.own"):
        return jsonify({"error": "Qaytarish uchun ruxsat yo'q"}), 403
    if d.get("allow_price") and not auth.has_perm(g.user, "price.override"):
        return jsonify({"error": "Narxni o'zgartirish uchun ruxsat yo'q"}), 403
    # Pulli chegirmalar ham ruxsat talab qiladi: faqat discount_percentni
    # tekshirish yetarli emas edi — `manual_discount` yoki qator `discount`
    # orqali ruxsatsiz chegirma berib bo'lardi.
    try:
        dp = float(d.get("discount_percent") or 0)
        manual_off = float(d.get("manual_discount") or 0)
        line_off = sum(float(it.get("discount") or 0) for it in (d.get("items") or []))
    except (TypeError, ValueError, AttributeError):
        raise BizError("Chegirma qiymati son bo'lishi kerak")
    if (dp > 0 or manual_off > 0 or line_off > 0) and not auth.has_perm(g.user, "discount.small"):
        return jsonify({"error": "Chegirma berish uchun ruxsat yo'q"}), 403
    if dp > 10 and not auth.has_perm(g.user, "discount.big"):
        return jsonify({"error": "10% dan ortiq chegirma uchun menejer ruxsati kerak"}), 403
    shift = shv.current_shift(g.db, g.user["id"])
    if auth.has_perm(g.user, "shift.own") and shift is None:
        raise BizError("Smena ochilmagan — avval kassani oching")
    # Pauza'dagi savdo egaligini SAVDO YARATILISHIDAN OLDIN tekshiramiz:
    # aks holda hujjat yozilib, xato keyin chiqqan bo'lardi.
    held = d.get("held_id")
    if held:
        h = svc.get_held(g.db, int(held))
        own = auth.has_perm(g.user, "reports") or auth.has_perm(g.user, "*")
        if not own and h.get("user_id") != g.user["id"]:
            raise BizError("Pauza'dagi savdo topilmadi")
    res = svc.create_sale(g.db, d, g.user, g.location_id, g.settings,
                          shift["id"] if shift else None, request.remote_addr or "")
    if held:
        svc.delete_held(g.db, int(held))
    return jsonify(res)


@api_bp.route("/sales")
@auth.perm_any_required("reports", "pos")
@api
def sales_list():
    d1, d2 = daterange(0)
    if request.args.get("today"):
        d1, d2 = date.today().isoformat(), date.today().isoformat()
    uid = None
    if not auth.has_perm(g.user, "reports") and not auth.has_perm(g.user, "*"):
        uid = g.user["id"]
    elif int_arg("user_id", 0):
        uid = int_arg("user_id")
    return jsonify(rep.sales_list(g.db, d1 or None, d2 or None, uid,
                                  arg("kind"), int_arg("customer_id", 0) or None,
                                  min(int_arg("limit", 200), 1000), scope_location(),
                                  arg("search")))


@api_bp.route("/sales/<int:sale_id>")
@api
def sale_detail(sale_id):
    s = one(g.db, "SELECT * FROM sales WHERE id = ?", (sale_id,))
    if s is None:
        return jsonify({"error": "Savdo topilmadi"}), 404
    if not auth.has_perm(g.user, "reports") and s["user_id"] != g.user["id"]:
        return jsonify({"error": "Ruxsat yo'q"}), 403
    return jsonify(svc.receipt(g.db, sale_id))


@api_bp.route("/sales/<int:sale_id>/cart")
@api
def sale_cart(sale_id):
    s = one(g.db, "SELECT * FROM sales WHERE id = ?", (sale_id,))
    if s is None:
        return jsonify({"error": "Savdo topilmadi"}), 404
    # IDOR: `returns.own` — faqat O'Z savdosini qaytarish huquqi. Begona chek
    # aravachasini faqat egasi, `returns.all` yoki `reports` (menejer/admin)
    # ochishi shart; aks holda istalgan sotuvchi begona savdoni o'qib,
    # qaytarish uchun asos qilib ishlatishi mumkin edi.
    if not (s["user_id"] == g.user["id"] or auth.has_perm(g.user, "returns.all")
            or auth.has_perm(g.user, "reports")):
        return jsonify({"error": "Ruxsat yo'q"}), 403
    return jsonify(svc.sale_to_cart(g.db, sale_id))


@api_bp.route("/sales/<int:sale_id>/refund", methods=["POST"])
@auth.perm_required("returns.own", api=True)
@api
@transactional
def sale_refund(sale_id):
    # IDOR: `returns.own` faqat O'Z savdosini qaytarishga ruxsat beradi.
    # Begona chekni qaytarish — `returns.all` yoki `reports` (menejer/admin)
    # huquqini talab qiladi (avval istalgan sotuvchi begona savdoni to'liq
    # qaytarib, naqd pul olib qo'yishi mumkin edi).
    orig = one(g.db, "SELECT id, user_id FROM sales WHERE id = ?", (sale_id,))
    if orig is None:
        return jsonify({"error": "Savdo topilmadi"}), 404
    if orig["user_id"] != g.user["id"] and not (auth.has_perm(g.user, "returns.all")
                                                or auth.has_perm(g.user, "reports")):
        return jsonify({"error": "Ruxsat yo'q"}), 403
    d = body()
    d["kind"] = "return"
    d["original_sale_id"] = sale_id
    shift = shv.current_shift(g.db, g.user["id"])
    return jsonify(svc.create_sale(g.db, d, g.user, g.location_id, g.settings,
                                   shift["id"] if shift else None, request.remote_addr or ""))


# ------------------------------------------------------------------ pauza (held)
# Pauza — terminal funksiyasi: `pos` ruxsati bo'lmagan (masalan omborchi)
# xodim bu yerda begona savdo aravachalarini ko'rmaydi va yaratmaydi.
@api_bp.route("/held")
@auth.perm_required("pos", api=True)
@api
def held_list():
    show_all = auth.has_perm(g.user, "reports") or auth.has_perm(g.user, "*")
    return jsonify(svc.list_held(g.db, None if show_all else g.user["id"], g.location_id))


@api_bp.route("/held", methods=["POST"])
@auth.perm_required("pos", api=True)
@api
@transactional
def held_save():
    d = body()
    hid = svc.hold_sale(g.db, g.user["id"], g.location_id, str(d.get("name") or ""),
                        d.get("payload") or {})
    return jsonify({"id": hid})


def _held_scope():
    """Pauza'dagi savdoni o'qish/o'chirish chegarasi (IDOR oldini oladi).

    held_list bilan bir xil qoida: oddiy foydalanuvchi faqat O'Z savdolarini,
    reports ruxsati borlar joydagi barcha savdolarni ko'radi.
    """
    show_all = auth.has_perm(g.user, "reports") or auth.has_perm(g.user, "*")
    return None if show_all else g.user["id"]


@api_bp.route("/held/<int:hid>")
@auth.perm_required("pos", api=True)
@api
def held_get(hid):
    h = svc.get_held(g.db, hid)
    uid = _held_scope()
    if uid is not None and h.get("user_id") != uid:
        return jsonify({"error": "Ruxsat yo'q"}), 403
    return jsonify(h)


@api_bp.route("/held/<int:hid>", methods=["DELETE"])
@auth.perm_required("pos", api=True)
@api
@transactional
def held_delete(hid):
    h = svc.get_held(g.db, hid)
    uid = _held_scope()
    if uid is not None and h.get("user_id") != uid:
        return jsonify({"error": "Ruxsat yo'q"}), 403
    svc.delete_held(g.db, hid)
    return jsonify({"ok": True})


# ------------------------------------------------------------------ smena
@api_bp.route("/shift/current")
@api
def shift_current():
    sh = shv.current_shift(g.db, g.user["id"])
    return jsonify(shv.shift_report(g.db, sh["id"]) if sh else None)


@api_bp.route("/shift/open", methods=["POST"])
@auth.perm_required("shift.own", api=True)
@api
@transactional
def shift_open():
    opening = money(body().get("opening_cash"))
    return jsonify(shv.open_shift(g.db, g.user, g.location_id, opening,
                                  request.remote_addr or ""))


@api_bp.route("/shift/close", methods=["POST"])
@auth.perm_required("shift.own", api=True)
@api
@transactional
def shift_close():
    d = body()
    sh = shv.current_shift(g.db, g.user["id"])
    if sh is None:
        raise BizError("Ochiq smena yo'q")
    return jsonify(shv.close_shift(g.db, sh["id"], d.get("counts") or {}, d.get("note") or "",
                                   g.user, request.remote_addr or ""))


@api_bp.route("/shifts")
@api
def shift_list():
    # `shift.view` yoki `reports` bo'lsa — barcha smenalar; aks holda faqat
    # o'z niklari (begona kassa hisoblari ko'rinmasin).
    wide = auth.has_perm(g.user, "shift.view") or auth.has_perm(g.user, "reports")
    only_own = None if wide else g.user["id"]
    return jsonify(shv.shift_rows(g.db, min(int_arg("limit", 100), 500), only_own))


@api_bp.route("/shift/<int:shift_id>/report/<kind>")
@api
def shift_report_get(shift_id, kind):
    if kind not in ("X", "Z"):
        raise BizError("Hisobot turi X yoki Z bo'ladi")
    sh = one(g.db, "SELECT id, user_id FROM shifts WHERE id = ?", (shift_id,))
    if sh is None:
        return jsonify({"error": "Smena topilmadi"}), 404
    # X/Z hisobida kassa puli yig'indisi bor — begona smena uchun berilmaydi.
    wide = auth.has_perm(g.user, "shift.view") or auth.has_perm(g.user, "reports")
    if not wide and sh["user_id"] != g.user["id"]:
        return jsonify({"error": "Ruxsat yo'q"}), 403
    return jsonify(shv.shift_report(g.db, shift_id, kind))


# ------------------------------------------------------------------ ombor
@api_bp.route("/stock")
@auth.perm_required("stock.view", api=True)
@api
def stock_list():
    loc = int_arg("location_id", 0) or g.location_id
    rows = q(g.db, "SELECT p.id, p.sku, p.name, p.unit, p.min_stock, p.price, p.cost_price, "
                   "COALESCE(sl.qty,0) AS qty FROM products p "
                   "LEFT JOIN stock_levels sl ON sl.product_id = p.id AND sl.location_id = ? "
                   "WHERE p.active = 1 AND p.track_stock = 1 AND p.is_service = 0 "
                   "ORDER BY p.name", (loc,))
    out = []
    for r in rows:
        out.append({"id": r["id"], "sku": r["sku"], "name": r["name"], "unit": r["unit"],
                    "qty": round(r["qty"], 3), "min_stock": r["min_stock"],
                    "price": r["price"] / 1000.0, "cost_price": r["cost_price"] / 1000.0,
                    "value": round(r["qty"] * r["cost_price"] / 1000.0, 2),
                    "low": r["qty"] <= r["min_stock"]})
    return jsonify(out)


@api_bp.route("/stock/low")
@auth.perm_required("stock.view", api=True)
@api
def stock_low():
    return jsonify(inv.low_stock(g.db, int_arg("location_id", 0) or g.location_id,
                                min(int_arg("limit", 60), 300)))


@api_bp.route("/stock/adjust", methods=["POST"])
@auth.perm_required("stock.edit", api=True)
@api
@transactional
def stock_adjust():
    d = body()
    loc = int(d.get("location_id") or g.location_id)
    if d.get("set_qty") not in (None, ""):
        set_stock(g.db, int(d["product_id"]), loc, float(d["set_qty"]),
                  d.get("note") or "", g.user["id"])
    else:
        inv.adjust_stock(g.db, int(d["product_id"]), loc, float(d.get("qty") or 0),
                         d.get("kind") or "manual", d.get("note") or "", g.user,
                         request.remote_addr or "")
    qty = scalar(g.db, "SELECT qty FROM stock_levels WHERE product_id = ? AND location_id = ?",
                 (int(d["product_id"]), loc), 0.0)
    return jsonify({"qty": round(qty, 3)})


# ------------------------------------------------------------------ xarid buyurtmalari
@api_bp.route("/po")
@auth.perm_required("orders.view", api=True)
@api
def po_list():
    sql = ("SELECT po.*, s.name AS supplier_name, l.name AS loc_name, u.name AS user_name, "
           "(SELECT COALESCE(SUM(qty*unit_cost),0) FROM po_lines WHERE po_id = po.id) AS amount, "
           "(SELECT COUNT(*) FROM po_lines WHERE po_id = po.id) AS lines "
           "FROM purchase_orders po LEFT JOIN suppliers s ON s.id = po.supplier_id "
           "LEFT JOIN locations l ON l.id = po.location_id "
           "LEFT JOIN users u ON u.id = po.created_by WHERE 1=1")
    args: list = []
    if arg("status"):
        sql += " AND po.status = ?"
        args.append(arg("status"))
    sql += " ORDER BY po.id DESC LIMIT ?"
    args.append(min(int_arg("limit", 100), 500))
    out = []
    for r in q(g.db, sql, args):
        d = dict(r)
        d["amount"] = d["amount"] / 1000.0
        out.append(d)
    return jsonify(out)


@api_bp.route("/po/<int:po_id>")
@auth.perm_required("orders.view", api=True)
@api
def po_get(po_id):
    po = one(g.db, "SELECT po.*, s.name AS supplier_name, s.phone AS supplier_phone, "
                   "l.name AS loc_name FROM purchase_orders po "
                   "LEFT JOIN suppliers s ON s.id = po.supplier_id "
                   "LEFT JOIN locations l ON l.id = po.location_id WHERE po.id = ?", (po_id,))
    if po is None:
        return jsonify({"error": "Buyurtma topilmadi"}), 404
    lines = []
    for r in q(g.db, "SELECT pl.*, p.name, p.sku, p.unit, p.cost_price, "
                     "COALESCE(sl.qty,0) AS stock FROM po_lines pl "
                     "JOIN products p ON p.id = pl.product_id "
                     "LEFT JOIN stock_levels sl ON sl.product_id = pl.product_id "
                     "AND sl.location_id = ? WHERE pl.po_id = ? ORDER BY pl.id",
               (po["location_id"], po_id)):
        lines.append({"id": r["id"], "product_id": r["product_id"], "name": r["name"],
                      "sku": r["sku"], "unit": r["unit"], "qty": r["qty"],
                      "received_qty": r["received_qty"], "unit_cost": r["unit_cost"] / 1000.0,
                      "stock": round(r["stock"], 3)})
    d = dict(po)
    d["lines"] = lines
    return jsonify(d)


@api_bp.route("/po", methods=["POST"])
@auth.perm_required("orders.edit", api=True)
@api
@transactional
def po_save():
    return jsonify({"id": inv.save_po(g.db, body(), g.user, request.remote_addr or "")})


@api_bp.route("/po/<int:po_id>/status", methods=["POST"])
@auth.perm_required("orders.edit", api=True)
@api
@transactional
def po_set_status(po_id):
    inv.po_status(g.db, po_id, str(body().get("status")), g.user, request.remote_addr or "")
    return jsonify({"ok": True})


@api_bp.route("/po/<int:po_id>/receive", methods=["POST"])
@auth.perm_required("orders.edit", api=True)
@api
@transactional
def po_receive(po_id):
    return jsonify(inv.receive_po(g.db, po_id, body().get("received") or {}, g.user, g.settings,
                                  request.remote_addr or ""))


# ------------------------------------------------------------------ inventarizatsiya / ko'chirish
@api_bp.route("/counts")
@auth.perm_required("stock.edit", api=True)
@api
def counts_list():
    return jsonify([dict(r) for r in q(
        g.db, "SELECT sc.*, l.name AS loc_name, u.name AS user_name, "
              "(SELECT COUNT(*) FROM stock_count_lines WHERE count_id = sc.id) AS lines "
              "FROM stock_counts sc LEFT JOIN locations l ON l.id = sc.location_id "
              "LEFT JOIN users u ON u.id = sc.user_id ORDER BY sc.id DESC LIMIT 100")])


@api_bp.route("/counts/<int:cnt_id>")
@auth.perm_required("stock.edit", api=True)
@api
def count_get(cnt_id):
    c = one(g.db, "SELECT sc.*, l.name AS loc_name FROM stock_counts sc "
                  "LEFT JOIN locations l ON l.id = sc.location_id WHERE sc.id = ?", (cnt_id,))
    if c is None:
        return jsonify({"error": "Inventarizatsiya topilmadi"}), 404
    lines = [dict(r) for r in q(
        g.db, "SELECT cl.*, p.name, p.sku, p.unit, p.cost_price FROM stock_count_lines cl "
              "JOIN products p ON p.id = cl.product_id WHERE cl.count_id = ? ORDER BY p.name",
        (cnt_id,))]
    for ln in lines:
        ln["cost_price"] = ln["cost_price"] / 1000.0
        ln["diff"] = None if ln["counted_qty"] is None else round(
            ln["counted_qty"] - ln["system_qty"], 3)
    d = dict(c)
    d["lines"] = lines
    return jsonify(d)


@api_bp.route("/counts", methods=["POST"])
@auth.perm_required("stock.edit", api=True)
@api
@transactional
def count_save():
    return jsonify({"id": inv.save_count(g.db, body(), g.user, request.remote_addr or "")})


@api_bp.route("/counts/<int:cnt_id>/post", methods=["POST"])
@auth.perm_required("stock.edit", api=True)
@api
@transactional
def count_post(cnt_id):
    return jsonify(inv.post_count(g.db, cnt_id, g.user, g.location_id, request.remote_addr or ""))


@api_bp.route("/transfers")
@auth.perm_required("transfers", api=True)
@api
def transfers_list():
    return jsonify([dict(r) for r in q(
        g.db, "SELECT t.*, a.name AS from_name, b.name AS to_name, u.name AS user_name "
              "FROM transfers t LEFT JOIN locations a ON a.id = t.from_id "
              "LEFT JOIN locations b ON b.id = t.to_id "
              "LEFT JOIN users u ON u.id = t.user_id ORDER BY t.id DESC LIMIT 100")])


@api_bp.route("/transfers/<int:tr_id>")
@auth.perm_required("transfers", api=True)
@api
def transfer_get(tr_id):
    t = one(g.db, "SELECT * FROM transfers WHERE id = ?", (tr_id,))
    if t is None:
        return jsonify({"error": "Ko'chirish topilmadi"}), 404
    d = dict(t)
    d["lines"] = [dict(r) for r in q(
        g.db, "SELECT tl.*, p.name, p.sku, p.unit FROM transfer_lines tl "
              "JOIN products p ON p.id = tl.product_id WHERE tl.transfer_id = ?", (tr_id,))]
    return jsonify(d)


@api_bp.route("/transfers", methods=["POST"])
@auth.perm_required("transfers", api=True)
@api
@transactional
def transfer_save():
    return jsonify({"id": inv.save_transfer(g.db, body(), g.user, request.remote_addr or "")})


@api_bp.route("/transfers/<int:tr_id>/send", methods=["POST"])
@auth.perm_required("transfers", api=True)
@api
@transactional
def transfer_send(tr_id):
    inv.send_transfer(g.db, tr_id, g.user, g.settings, request.remote_addr or "")
    return jsonify({"ok": True})


@api_bp.route("/transfers/<int:tr_id>/receive", methods=["POST"])
@auth.perm_required("transfers", api=True)
@api
@transactional
def transfer_receive(tr_id):
    inv.receive_transfer(g.db, tr_id, g.user, request.remote_addr or "")
    return jsonify({"ok": True})


# ------------------------------------------------------------------ aksiyalar
@api_bp.route("/promotions")
@auth.perm_required("promotions", api=True)
@api
def promo_list():
    out = []
    for r in q(g.db, "SELECT p.*, c.name AS cat_name, pr.name AS prod_name FROM promotions p "
                     "LEFT JOIN categories c ON c.id = p.category_id "
                     "LEFT JOIN products pr ON pr.id = p.product_id ORDER BY p.priority, p.id"):
        d = dict(r)
        # `value` — 'amount' turida TIYIN da saqlanadi, 'percent' turida oddiy foiz
        d["value"] = r["value"] / 1000.0 if r["kind"] == "amount" else r["value"]
        d["min_amount"] = r["min_amount"] / 1000.0
        out.append(d)
    return jsonify(out)


@api_bp.route("/promotions", methods=["POST"])
@auth.perm_required("promotions", api=True)
@api
@transactional
def promo_save():
    d = body()
    if not str(d.get("name") or "").strip():
        raise BizError("Aksiya nomi bo'sh")
    if d.get("kind") not in ("percent", "amount", "bogo"):
        raise BizError("Aksiya turi noto'g'ri")
    # `value` konvensiyasi (promo_list / pricing.py): 'amount' turida TIYIN da,
    # 'percent' turida oddiy foiz. UI so'mda kiritadi — shuning uchun 'amount'
    # uchun money() bilan tiyinga o'tkaziladi (bu bo'lmasa chegirma 1000 marta
    # kichik bo'lib qolardi).
    raw_value = d.get("value") or 0
    fields = dict(
        name=str(d["name"]).strip(), kind=d["kind"],
        value=money(raw_value) if d["kind"] == "amount" else float(raw_value),
        min_amount=money(d.get("min_amount")), min_qty=float(d.get("min_qty") or 0),
        free_qty=float(d.get("free_qty") or 0), category_id=d.get("category_id") or None,
        product_id=d.get("product_id") or None, start_at=d.get("start_at") or None,
        end_at=d.get("end_at") or None, priority=int(d.get("priority") or 100),
        stackable=1 if d.get("stackable") else 0, active=1 if d.get("active", True) else 0,
        note=d.get("note") or "")
    if d.get("id"):
        cols = ", ".join(f"{k} = ?" for k in fields)
        g.db.execute(f"UPDATE promotions SET {cols} WHERE id = ?", (*fields.values(), int(d["id"])))
        pid = int(d["id"])
    else:
        keys = ", ".join(fields)
        marks = ", ".join("?" * len(fields))
        pid = g.db.execute(f"INSERT INTO promotions({keys}) VALUES({marks})",
                           tuple(fields.values())).lastrowid
    audit(g.db, g.user["id"], "promo.save", "promotion", pid, fields["name"],
          request.remote_addr or "")
    return jsonify({"id": pid})


@api_bp.route("/promotions/<int:pid>", methods=["DELETE"])
@auth.perm_required("promotions", api=True)
@api
@transactional
def promo_delete(pid):
    g.db.execute("DELETE FROM promotions WHERE id = ?", (pid,))
    return jsonify({"ok": True})


# ------------------------------------------------------------------ hisobotlar
REPORTS = {
    "sales-by-day": rep.sales_by_day,
    "sales-by-hour": rep.sales_by_hour,
    "top-products": rep.top_products,
    "by-category": rep.by_category,
    "by-payment": rep.by_payment,
    "by-user": rep.by_user,
    "by-location": rep.by_location,
    "stock": rep.stock_report,
    "movements": rep.movement_report,
    "customers-top": rep.customers_top,
    "kpis": rep.kpis,
}


def run_report(name: str) -> object:
    if name not in REPORTS:
        raise BizError("Noma'lum hisobot")
    d1, d2 = daterange()
    loc = scope_location()
    fn = REPORTS[name]
    if name == "kpis":
        return fn(g.db, d1, d2, loc)
    if name in ("stock",):
        return fn(g.db, loc, min(int_arg("limit", 500), 2000))
    if name == "movements":
        return fn(g.db, d1, d2, loc, min(int_arg("limit", 500), 2000))
    if name == "customers-top":
        return fn(g.db, d1, d2, min(int_arg("limit", 20), 200))
    if name == "by-location":
        return fn(g.db, d1, d2)
    if name == "top-products":
        return fn(g.db, d1, d2, min(int_arg("limit", 20), 200), loc)
    return fn(g.db, d1, d2, loc)


@api_bp.route("/reports/<name>")
@auth.login_required
@api
def report(name):
    if not auth.has_perm(g.user, "reports") and not auth.has_perm(g.user, "*"):
        return jsonify({"error": "Hisobotlar uchun ruxsat yo'q"}), 403
    return jsonify({"from": arg("from"), "to": arg("to"), "data": run_report(name)})


@api_bp.route("/export/<name>")
@auth.login_required
@api
def report_export(name):
    if not auth.has_perm(g.user, "reports") and not auth.has_perm(g.user, "*"):
        return jsonify({"error": "Hisobotlar uchun ruxsat yo'q"}), 403
    data = run_report(name)
    if isinstance(data, dict):
        data = [data]
    csv = rep.to_csv(data)
    d1, d2 = daterange()
    fn = f"{name}_{d1}_{d2}.csv"
    return Response("\ufeff" + csv.lstrip("\ufeff"), mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{fn}"'})


@api_bp.route("/dashboard")
@auth.perm_required("reports", api=True)
@api
def dashboard():
    from pos.services.inventory import low_stock
    data = rep.dashboard(g.db, g.location_id)
    data["low"] = low_stock(g.db, g.location_id, 8)
    return jsonify(data)


# ------------------------------------------------------------------ boshqaruv
@api_bp.route("/users")
@auth.perm_required("users.view", api=True)
@api
def users_list():
    out = []
    for r in q(g.db, "SELECT id, login, name, role, active, commission, last_login, perms, pin "
                     "FROM users ORDER BY name"):
        d = dict(r)
        d["pin"] = "***" if r["pin"] else ""
        d["perms"] = sorted(auth.ROLE_PERMS.get(r["role"], set()) | set(auth.user_perms(r)))
        out.append(d)
    return jsonify(out)


@api_bp.route("/users", methods=["POST"])
@auth.perm_required("*", api=True)
@api
@transactional
def user_save():
    d = body()
    login = str(d.get("login") or "").strip().lower()
    name = str(d.get("name") or "").strip()
    if not login or not name:
        raise BizError("Login va ism majburiy")
    if login.isdigit() and len(login) < 4:
        raise BizError("Raqamli login (tabel) kamida 4 belgi bo'lsin")
    if d.get("role") not in auth.ROLES:
        raise BizError("Rol noto'g'ri")
    pin = str(d.get("pin") or "").strip()
    if pin and (not pin.isdigit() or len(pin) < int(g.settings.get("pin_length_min") or 4)):
        raise BizError(f"PIN raqamdan iborat va kamida "
                       f"{g.settings.get('pin_length_min')} belgi bo'lishi kerak")
    if d.get("id"):
        uid = int(d["id"])
        if one(g.db, "SELECT id FROM users WHERE id = ?", (uid,)) is None:
            raise BizError("Xodim topilmadi")
        dup = one(g.db, "SELECT id FROM users WHERE login = ? AND id <> ?", (login, uid))
        if dup:
            raise BizError("Bu login band")
        # O'zini bloklash taqiqi — UPDATE'dan OLDIN tekshiriladi: ulanish
        # autocommit rejimida, tekshiruv keyin qilsa blok yozib bo'lingan
        # bo'lardi (admin o'zini bloklab qo'yar edi).
        if uid == g.user["id"] and not d.get("active", True):
            raise BizError("O'zingizni bloklay olmaysiz")
        g.db.execute(
            "UPDATE users SET login=?, name=?, role=?, active=?, commission=?, perms=?"
            + (", password_hash=?" if d.get("password") else "")
            + (", pin=?" if pin or d.get("clear_pin") else "")
            + " WHERE id=?",
            (login, name, d["role"], 1 if d.get("active", True) else 0,
             float(d.get("commission") or 0), json.dumps(d.get("perms") or []),
             *((hash_password(d["password"]),) if d.get("password") else ()),
             # PIN ham hash qilinadi (xavfsizlik — bazada oddiy matn qolmasin)
             *((hash_password(pin) if pin else None,) if (pin or d.get("clear_pin")) else ()),
             uid))
    else:
        if not d.get("password"):
            raise BizError("Parol kiriting")
        if one(g.db, "SELECT id FROM users WHERE login = ?", (login,)):
            raise BizError("Bu login band")
        uid = g.db.execute(
            "INSERT INTO users(login, name, password_hash, pin, role, perms, active, commission, "
            "created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (login, name, hash_password(d["password"]),
             hash_password(pin) if pin else None, d["role"],
             json.dumps(d.get("perms") or []), 1 if d.get("active", True) else 0,
             float(d.get("commission") or 0), now())).lastrowid
    audit(g.db, g.user["id"], "user.save", "user", uid, f"{login} / {d['role']}",
          request.remote_addr or "")
    return jsonify({"id": uid})


@api_bp.route("/users/<int:uid>/toggle", methods=["POST"])
@auth.perm_required("*", api=True)
@api
@transactional
def user_toggle(uid):
    if uid == g.user["id"]:
        raise BizError("O'zingizni bloklay olmaysiz")
    row = one(g.db, "SELECT * FROM users WHERE id = ?", (uid,))
    if row is None:
        raise BizError("Xodim topilmadi")
    g.db.execute("UPDATE users SET active = ? WHERE id = ?", (0 if row["active"] else 1, uid))
    audit(g.db, g.user["id"], "user.toggle", "user", uid,
          "bloklandi" if row["active"] else "faollashtirildi", request.remote_addr or "")
    return jsonify({"active": 0 if row["active"] else 1})


@api_bp.route("/permissions")
@auth.perm_required("users.view", api=True)
@api
def permissions_catalog():
    return jsonify({"roles": auth.ROLES, "role_perms": {k: sorted(v) for k, v in
                                                        auth.ROLE_PERMS.items()},
                    "all": sorted(PERMISSIONS)})


PERMISSIONS = {
    "pos", "products.view", "products.edit", "stock.view", "stock.edit", "orders.view",
    "orders.edit", "transfers", "reports", "customers", "promotions", "shift.own", "shift.view",
    "discount.small", "discount.big", "price.override", "returns.own", "returns.all",
    "audit.view", "users.view", "settings", "*",
}


@api_bp.route("/settings", methods=["POST"])
@auth.perm_required("settings", api=True)
@api
@transactional
def settings_save():
    d = body()
    allowed = {"company_name", "company_address", "company_phone", "company_tax_id", "currency",
               "receipt_footer", "tax_percent", "tax_included", "loyalty_rate", "loyalty_step",
               "loyalty_value", "cash_round", "allow_negative_stock", "require_customer_refund",
               "pin_length_min"}
    for k, v in d.items():
        if k not in allowed:
            continue
        if k == "tax_included":
            v = "1" if v in (1, True, "1", "true", "on") else "0"
        if k in ("allow_negative_stock", "require_customer_refund"):
            v = "1" if v in (1, True, "1", "true", "on") else "0"
        # Sonli sozlamalarni tekshirish: bu yerga "abc" kirsa, keyinchalik
        # settings_map() har bir so'rovda float() da charchab butun saytni
        # 500 qilardi.
        if k in ("tax_percent", "loyalty_rate", "loyalty_step", "loyalty_value",
                 "cash_round", "pin_length_min"):
            try:
                num_v = float(v)
            except (TypeError, ValueError):
                raise BizError(f"«{k}» qiymati son bo'lishi kerak")
            if num_v < 0:
                raise BizError(f"«{k}» manfiy bo'lishi mumkin emas")
            if k == "tax_percent" and num_v > 100:
                raise BizError("Soliq 100% dan ortiq bo'lishi mumkin emas")
            if k == "pin_length_min" and not float(v).is_integer():
                raise BizError("PIN uzunligi butun son bo'lishi kerak")
        set_setting(g.db, k, str(v))
    audit(g.db, g.user["id"], "settings.save", "settings", "", ",".join(d.keys()),
          request.remote_addr or "")
    return jsonify(get_settings(g.db))


@api_bp.route("/locations", methods=["POST"])
@auth.perm_required("settings", api=True)
@api
@transactional
def location_save():
    d = body()
    if not str(d.get("name") or "").strip():
        raise BizError("Nom bo'sh")
    if d.get("id"):
        g.db.execute("UPDATE locations SET name=?, address=?, phone=?, active=? WHERE id=?",
                     (d["name"], d.get("address", ""), d.get("phone", ""),
                      1 if d.get("active", True) else 0, int(d["id"])))
        return jsonify({"id": int(d["id"])})
    cur = g.db.execute("INSERT INTO locations(name, address, phone) VALUES(?,?,?)",
                       (d["name"], d.get("address", ""), d.get("phone", "")))
    return jsonify({"id": cur.lastrowid})


@api_bp.route("/audit")
@auth.perm_required("audit.view", api=True)
@api
def audit_list():
    sql = ("SELECT a.*, u.name AS user_name, u.login FROM audit_log a "
           "LEFT JOIN users u ON u.id = a.user_id WHERE 1=1")
    args: list = []
    if arg("action"):
        sql += " AND a.action LIKE ?"
        args.append(f"%{arg('action')}%")
    if arg("user_id"):
        sql += " AND a.user_id = ?"
        args.append(int_arg("user_id"))
    if arg("from"):
        sql += " AND a.created_at >= ?"
        args.append(arg("from"))
    sql += " ORDER BY a.id DESC LIMIT ?"
    args.append(min(int_arg("limit", 150), 1000))
    return jsonify([dict(r) for r in q(g.db, sql, args)])
