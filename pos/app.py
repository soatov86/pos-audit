"""Savdo terminali (POS) — Flask ilovasi."""
from __future__ import annotations

import json
import os
import secrets
from datetime import date

from flask import (Flask, abort, current_app, g, jsonify, redirect, render_template, request,
                   session, url_for)

from pos import auth, i18n
from pos.config import Config
from pos.db import (audit, connect, init_db, q, settings_for_client, settings_map)
from pos.security import csrf_ok, csrf_token, referrer_path, safe_next
from pos.services.common import BizError

THEME_COOKIE = "pos_theme"
LANG_COOKIE = "pos_lang"


def _asset(app: Flask, filename: str) -> str:
    """Static faylga uning mtime+size'ini kalit qilib qo'shadi (?v=...).
    Fayl o'zgarsa brauzer keshi avtomatik yangilanadi. Size ham qo'shiladi:
    mtime sekundda o'lchanadi, dev-serverda ketma-ket tahrirlash bir xil
    soniyaga tushib, kalit o'zgarmay qolardi (eski JS ishlayaverardi)."""
    path = os.path.join(app.static_folder or "", *filename.split("/"))
    try:
        st = os.stat(path)
        ver = f"{int(st.st_mtime)}-{st.st_size}"
    except OSError:
        ver = "0"
    return url_for("static", filename=filename, v=ver)


def _secret() -> str:
    if Config.SECRET_KEY and Config.SECRET_KEY != "dev-secret-change-me":
        return Config.SECRET_KEY
    os.makedirs(os.path.dirname(Config.SECRET_FILE), exist_ok=True)
    if os.path.exists(Config.SECRET_FILE):
        with open(Config.SECRET_FILE, "r", encoding="utf-8") as fh:
            return fh.read().strip()
    val = secrets.token_hex(32)
    with open(Config.SECRET_FILE, "w", encoding="utf-8") as fh:
        fh.write(val)
    return val


def create_app(db_path: str | None = None, testing: bool = False) -> Flask:
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config.from_object(Config)
    app.config["SECRET_KEY"] = _secret()
    app.config["TESTING"] = testing
    app.config["TEMPLATES_AUTO_RELOAD"] = True
    app.config["DB_PATH"] = db_path or Config.DB_PATH

    init_db(app.config["DB_PATH"])

    # ------------------------------------------------------------ baza ulanishi
    def db():
        if "db" not in g:
            g.db = connect(app.config["DB_PATH"])
        return g.db

    @app.teardown_appcontext
    def _close_db(exc=None):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    # --------------------------------------------------------------- CSRF
    # Kalit va tekshiruv `pos/security.py` da (HTML formalar ham shu yerda
    # tekshiriladi — avval faqat /api/ qoplanardi).

    @app.before_request
    def _before():
        g.db = db()
        g.user = auth.load_user(g.db)
        g.settings = settings_map(g.db)
        g.locations = [dict(r) for r in q(g.db, "SELECT * FROM locations WHERE active = 1 "
                                                "ORDER BY is_main DESC, id")]
        loc = session.get("location_id")
        if not loc or not any(l["id"] == loc for l in g.locations):
            loc = g.locations[0]["id"] if g.locations else 1
            session["location_id"] = loc
        g.location_id = loc
        g.location = next((l for l in g.locations if l["id"] == loc), {"id": loc, "name": "—"})
        g.csrf = csrf_token()
        g.roles = auth.ROLES
        g.lang = i18n.detect(request, session)
        g.theme = request.cookies.get(THEME_COOKIE) or "light"
        if g.theme not in ("light", "dark"):
            g.theme = "light"

        if request.path.startswith("/api/"):
            if request.method in ("POST", "PUT", "DELETE", "PATCH") and not csrf_ok():
                return jsonify({"error": "Sessiya muddati tugagan yoki CSRF kaliti xato. "
                                         "Sahifani yangilang"}), 400
            # Barcha API nuqtalari yopiq: kirishdan tashqari hech narsa anonim
            # berilmaydi (ayrim view'larda login_required qo'yib unutilgan bo'lishi
            # mumkin — shuning uchun tekshiruv shu yerda, markazda qilinadi).
            if g.user is None:
                return jsonify({"error": "Tizimga kirish talab qilinadi"}), 401

    @app.after_request
    def _apply_locale(resp):
        """Barcha javoblarda til/tema Cookie'sini saqlab qolish va JSON xabarlarni
        tarjima qilish (`{"error": "..."}`) — shunda butun server matni tilga mos
        keladi, har bir view'ni alohida o'zgartirish shart emas."""
        if getattr(g, "lang", None) and request.args.get("lang"):
            resp.set_cookie(LANG_COOKIE, g.lang, max_age=365 * 24 * 3600,
                            samesite="Lax", httponly=False)
        # Eski nomli `lang` cookie'si (pos_lang bilan ziddiyatli) — bir marta
        # tozalanadi: aks holda eski brauzerlarda til ikki xil manbadan
        # o'qilib, sahifa bittida, lug'at ikkinchisida yuklanardi.
        if request.cookies.get("lang") is not None:
            resp.delete_cookie("lang", path="/")
        if (resp.is_json and g.get("lang") and g.lang != i18n.DEFAULT_LOCALE
                and resp.status_code >= 400):
            try:
                data = resp.get_json(silent=True)
            except Exception:  # noqa: BLE001
                data = None
            if isinstance(data, dict) and isinstance(data.get("error"), str):
                data["error"] = i18n.translate_message(g.lang, data["error"])
                resp.set_data(json.dumps(data, ensure_ascii=False))
                resp.mimetype = "application/json"
        # Statik JS/CSS: fayl mtime'i ?v= kalitida bo'lsa-da, Chrome ba'zan
        # eski nusxani ishlatib qo'yadi (ayniqsa dev-serverda). JS tarjima
        # mantig'i tez-tez o'zgaradigan fayl — uni umuman keshlamaymiz.
        if request.path.startswith("/static/"):
            resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.context_processor
    def _inject():
        # Shablonlar pul kalitlarini SO'M deb kutadi (settings.html "1 ball
        # qiymati (so'm)"), settings_map esa tiyin beradi — shuning uchun
        # brauzer/shablon tomonida settings_for_client ishlatiladi.
        lang = g.get("lang") or i18n.DEFAULT_LOCALE
        roles = {k: i18n.lookup(lang, v) for k, v in auth.ROLES.items()}
        return dict(user=g.get("user"),
                    settings=settings_for_client(g.get("settings") or {}),
                    locations=g.get("locations") or [], location=g.get("location"),
                    location_id=g.get("location_id"), csrf=g.get("csrf"),
                    roles=roles, has_perm=auth.has_perm, today=date.today().isoformat(),
                    i18n_version=i18n.version(lang),
                    asset=lambda fn: _asset(app, fn),
                    lang=lang, theme=g.get("theme") or "light",
                    langs=i18n.LANG_LABELS, lang_short=i18n.LANG_SHORT,
                    money=i18n.money_words(lang),
                    _=lambda s: i18n.lookup(lang, s),
                    N_=lambda s: i18n.translate_message(lang, s))

    # --------------------------------------------------------------- xatolar
    @app.errorhandler(BizError)
    def _biz(e):
        return jsonify({"error": str(e)}), 400

    @app.errorhandler(403)
    def _403(e):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Ruxsat yo'q"}), 403
        return render_template("error.html", code=403,
                               message=getattr(e, "description", "Ruxsat yo'q")), 403

    @app.errorhandler(404)
    def _404(e):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Topilmadi"}), 404
        return render_template("error.html", code=404, message="Sahifa topilmadi"), 404

    @app.errorhandler(500)
    def _500(e):
        return render_template("error.html", code=500,
                               message="Ichki xato. Administratorga murojaat qiling."), 500

    # ------------------------------------------------------------- markaziy routerlar
    @app.route("/login", methods=["GET", "POST"])
    @app.route("/kirish", methods=["GET", "POST"])
    def login():
        if g.user is not None:
            return redirect(url_for("home"))
        return auth.login_view(g.db)

    @app.route("/logout")
    def logout():
        if g.user:
            audit(g.db, g.user["id"], "logout", "user", g.user["id"], g.user["login"],
                  request.remote_addr or "")
        session.clear()
        return redirect(url_for("login"))

    @app.route("/location/<int:loc_id>")
    @auth.login_required
    def set_location(loc_id):
        if not any(l["id"] == loc_id for l in g.locations):
            abort(404)
        session["location_id"] = loc_id
        # Referer to'liq URL bo'lgani uchun uni to'g'ridan-to'g'ri redirect
        # qilish xato — faqat xavfsiz ichki yo'l olinadi.
        return redirect(referrer_path(url_for("home")))

    @app.route("/locale/<lang>.js")
    @app.route("/locale.js")
    def locale_js(lang=None):
        """Brauzer tarjima lug'atini JS fayl sifatida beradi.

        URL'da til kodini bo'lishi SHART (`/locale/en.js`): aks holda bitta
        kesh kaliti barcha tillarga xizmat qilib, brauzer oldingi til
        lug'atini qaytaradi (xato til ko'rinardi)."""
        code = i18n.normalize(lang) if lang else g.lang
        payload = {"lang": code, "dict": i18n.catalog(code),
                   "patterns": i18n.patterns_raw(code)}
        body = "window.I18N=" + json.dumps(payload, ensure_ascii=False) + ";\n"
        resp = current_app.response_class(body, mimetype="application/javascript")
        # Til kodli manzil — keshlash mumkin; tilsiz eski manzil — yo'q.
        resp.headers["Cache-Control"] = ("public, max-age=300" if lang
                                         else "no-store")
        return resp

    @app.route("/til/<code>")
    @app.route("/lang/<code>")
    def set_lang(code):
        """Tilni tanlash: Cookie + sessiya, keyin qaytib kelish."""
        lang = i18n.normalize(code)
        session["lang"] = lang
        nxt = request.args.get("next") or referrer_path("") or url_for("home")
        nxt = safe_next(nxt, url_for("home"))
        resp = redirect(nxt)
        resp.set_cookie(LANG_COOKIE, lang, max_age=365 * 24 * 3600,
                        samesite="Lax", httponly=False)
        return resp

    @app.route("/")
    @auth.login_required
    def home():
        role = g.user["role"]
        if role in ("seller", "cashier"):
            return redirect(url_for("pos_terminal"))
        if role == "warehouse":
            return redirect(url_for("warehouse.panel"))
        return redirect(url_for("admin.page", page="dashboard"))

    @app.route("/terminal")
    @auth.login_required
    def pos_terminal():
        if not auth.has_perm(g.user, "pos"):
            abort(403)
        return render_template("pos.html")

    # ------------------------------------------------------------- blueprintlar
    from pos.api import api_bp
    from pos.views.admin import admin_bp
    from pos.views.reports import reports_bp
    from pos.views.warehouse import warehouse_bp

    app.register_blueprint(api_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(warehouse_bp)
    app.register_blueprint(reports_bp)

    @app.cli.command("initdb")
    def _initdb():
        """Ma'lumotlar bazasini yaratadi va demo ma'lumot bilan to'ldiradi."""
        from pos.seed import seed
        n = seed(app.config["DB_PATH"])
        click_echo(f"Baza tayyor: {app.config['DB_PATH']} ({n} ta mahsulot)")

    return app


def click_echo(msg: str) -> None:
    print(msg)


app = create_app()

if __name__ == "__main__":
    # debug=True — faqat POS_DEBUG=1 bo'lganda: debug rejimida interaktiv
    # konsol ochiq bo'ladi va xato sahifasi ichki ma'lumotni ko'rsatadi,
    # shuning uchun ishchi (prod) muhitda yoqish xavfli.
    dbg = os.environ.get("POS_DEBUG", "").lower() in ("1", "true", "yes")
    app.run(host=Config.HOST, port=Config.PORT, debug=dbg, use_reloader=dbg)
