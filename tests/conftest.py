"""POS testlari uchun umumiy fixture'lar.

Bitta marta tez (tarixisiz) demo baza tayyorlanadi, har bir test uchun uning
nusxasi olinadi — testlar bir-biriga ta'sir qilmaydi.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from pos.app import create_app
from pos.seed import seed


@pytest.fixture(scope="session")
def master_db(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("posdb") / "master.db"
    seed(str(path), history=False)
    return path


@pytest.fixture()
def db_path(master_db: Path, tmp_path: Path) -> Path:
    p = tmp_path / "pos.db"
    shutil.copy2(master_db, p)
    return p


@pytest.fixture()
def app(db_path: Path):
    application = create_app(db_path=str(db_path), testing=True)
    application.config["TESTING"] = True
    return application


class Client:
    """API bilan ishlash uchun qulay o'ram: CSRF kalitini o'zi yuboradi."""

    def __init__(self, client):
        self.c = client
        self.csrf = ""

    def _hdr(self, extra=None):
        h = {"X-CSRF-Token": self.csrf}
        if extra:
            h.update(extra)
        return h

    def get(self, url, **kw):
        return self.c.get(url, **kw)

    def post(self, url, json=None, **kw):
        kw.setdefault("headers", self._hdr())
        if json is not None:
            kw["json"] = json
        return self.c.post(url, **kw)

    def delete(self, url, **kw):
        kw.setdefault("headers", self._hdr())
        return self.c.delete(url, **kw)

    def j(self, resp):
        assert resp.is_json, f"JSON kutildi, holat {resp.status_code}: {resp.text[:200]}"
        return resp.get_json()

    def api(self, url, method="GET", json=None):
        if method == "GET":
            return self.j(self.get(url))
        if method == "DELETE":
            return self.j(self.delete(url))
        return self.j(self.post(url, json=json))

    def open_shift(self, opening=200000):
        r = self.post("/api/shift/open", json={"opening_cash": opening})
        assert r.status_code == 200, r.text
        return self.j(r)

    def product(self, sku):
        data = self.api(f"/api/products/scan/{sku}")
        return data

    def sell(self, items, payments=None, **extra):
        payload = {"kind": "sale", "items": items}
        payload.update(extra)
        if payments is None:
            prev = self.api("/api/preview", "POST", payload)
            payments = [{"method": "cash", "amount": prev["total"]}]
        payload["payments"] = payments
        return self.c.post("/api/sales", json=payload, headers=self._hdr())


@pytest.fixture()
def post_login():
    """`/login` POST yordamchisi — forma CSRF kalitini o'zi oladi.

    with_csrf=False bo'lsa ataylab kalit yuborilmaydi (CSRF testi uchun).
    """
    def _post(client, login: str, password: str, next_url: str | None = None,
              with_csrf: bool = True, **extra):
        client.get("/login")
        data = {"login": login, "password": password, **extra}
        if with_csrf:
            with client.session_transaction() as s:
                data["csrf_token"] = s.get("csrf", "")
        url = "/login" + (f"?next={next_url}" if next_url else "")
        return client.post(url, data=data)
    return _post


@pytest.fixture()
def login(app):
    """login(login, password) -> Client"""
    def _login(user="admin", password="admin123"):
        c = app.test_client()
        # Kirish formasida CSRF kaliti bor: avval GET bilan olinadi.
        c.get("/login")
        with c.session_transaction() as s:
            token = s.get("csrf", "")
        r = c.post("/login", data={"login": user, "password": password,
                                   "csrf_token": token})
        assert r.status_code in (200, 302), r.text
        boot = c.get("/api/bootstrap")
        assert boot.status_code == 200, (
            f"{user}: kirishdan keyin /api/bootstrap {boot.status_code} — "
            f"kirish muvaffaqiyatsiz: {boot.get_data(as_text=True)[:200]}")
        cl = Client(c)
        cl.csrf = boot.get_json()["csrf"]
        cl.user = user
        return cl
    return _login


@pytest.fixture()
def admin(login) -> Client:
    return login("admin", "admin123")


@pytest.fixture()
def seller(login) -> Client:
    return login("sotuvchi", "seller123")


@pytest.fixture()
def cashier(login) -> Client:
    return login("kassir", "cashier123")


@pytest.fixture()
def warehouse(login) -> Client:
    return login("omborchi", "wh12345")


@pytest.fixture()
def manager(login) -> Client:
    return login("manager", "manager123")
