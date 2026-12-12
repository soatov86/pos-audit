"""Hisobotlar paneli."""
from __future__ import annotations

from flask import Blueprint, abort, render_template

from pos import auth
from pos.auth import login_required

reports_bp = Blueprint("reports", __name__, url_prefix="/hisobotlar")

PAGES = {
    "sales": ("Savdo hisobotlari", "rep_sales.html"),
    "products": ("Mahsulotlar harakati", "rep_products.html"),
    "stock": ("Ombor hisobotlari", "rep_stock.html"),
    "staff": ("Xodimlar samaradorligi", "rep_staff.html"),
    "shifts": ("Kassa almashuvi", "rep_shifts.html"),
}


@reports_bp.route("/")
@reports_bp.route("/<page>")
@login_required
def panel(page: str = "sales"):
    if page not in PAGES:
        abort(404)
    if not auth.has_perm(auth.g.user, "reports") and not auth.has_perm(auth.g.user, "*"):
        abort(403)
    title, tpl = PAGES[page]
    return render_template(tpl, title=title, active="rep-" + page, base="reports")
