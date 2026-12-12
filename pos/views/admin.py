"""Admin panel sahifalari."""
from __future__ import annotations

from flask import Blueprint, abort, render_template

from pos import auth
from pos.auth import login_required

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

# page -> (sarlavha, shablon, kerakli ruxsat)
PAGES = {
    "dashboard": ("Boshqaruv paneli", "dashboard.html", "reports"),
    "products": ("Mahsulotlar", "products.html", "products.view"),
    "stock": ("Qoldiq", "stock.html", "stock.view"),
    "orders": ("Xarid buyurtmalari", "orders.html", "orders.view"),
    "counts": ("Inventarizatsiya", "counts.html", "stock.view"),
    "transfers": ("Qoldiq ko'chirishlari", "transfers.html", "transfers"),
    "customers": ("Mijozlar", "customers.html", "customers"),
    "promotions": ("Aksiyalar", "promotions.html", "promotions"),
    "users": ("Xodimlar va ruxsatlar", "users.html", "users.view"),
    "shifts": ("Smenalar", "shifts.html", "shift.view"),
    "audit": ("Audit jurnali", "audit.html", "audit.view"),
    "settings": ("Sozlamalar", "settings.html", "settings"),
}


@admin_bp.route("/")
@admin_bp.route("/<page>")
@login_required
def page(page: str = "dashboard"):
    if page not in PAGES:
        abort(404)
    title, tpl, perm = PAGES[page]
    if perm and not auth.has_perm(auth.g.user, perm):
        abort(403)
    return render_template(tpl, title=title, active=page)
