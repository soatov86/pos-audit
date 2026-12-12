"""Ombor paneli."""
from __future__ import annotations

from flask import Blueprint, abort, render_template

from pos import auth
from pos.auth import login_required

warehouse_bp = Blueprint("warehouse", __name__, url_prefix="/ombor")

PAGES = {
    "stock": ("Qoldiq", "stock.html", "stock.view"),
    "orders": ("Xarid buyurtmalari", "orders.html", "orders.view"),
    "receive": ("Qabul qilish", "wh_receive.html", "orders.edit"),
    "counts": ("Inventarizatsiya", "counts.html", "stock.view"),
    "transfers": ("Ko'chirishlar", "transfers.html", "transfers"),
}


@warehouse_bp.route("/")
@warehouse_bp.route("/<page>")
@login_required
def panel(page: str = "stock"):
    if page not in PAGES:
        abort(404)
    title, tpl, perm = PAGES[page]
    if perm and not auth.has_perm(auth.g.user, perm):
        abort(403)
    return render_template(tpl, title=title, active="wh-" + page, base="warehouse")
