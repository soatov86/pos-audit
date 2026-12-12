"""Hisobot API endpointlarini JONLI server (127.0.0.1:8080) orqali tekshiradi.

Eski xatolar:
  - /api/reports/by-category  -> OperationalError: ambiguous column name: name
  - /api/reports/top-products -> 500 (REPORTS kaliti "top-products", tekshiruv
    "top_products" deb yozilgani uchun limit/loc noto'g'ri argument bo'lgan)
"""
import sys

sys.path.insert(0, ".")
from tools.e2e_roles import Client  # noqa: E402

NAMES = ["sales-by-day", "sales-by-hour", "top-products", "by-category",
         "by-payment", "by-user", "by-location", "stock", "movements",
         "customers-top", "kpis"]

fails = []
c = Client()
c.login("admin", "admin123")

print("JONLI server: /api/reports/<name>")
for n in NAMES:
    st, d, _ = c.raw("GET", f"/api/reports/{n}")
    if st == 200:
        data = d.get("data") if isinstance(d, dict) else d
        if isinstance(data, list):
            info = f"{len(data)} satr"
            if data:
                k = list(data[0])[0]
                info += f" | birinchi: {data[0][k]}"
        else:
            info = f"kalitlar: {list(data)[:5]}" if isinstance(data, dict) else str(data)[:60]
        print(f"  [OK]   {n:<15} 200 | {info}")
    else:
        err = d.get("error") if isinstance(d, dict) else str(d)[:120]
        print(f"  [FAIL] {n:<15} {st} | {err}")
        fails.append(f"{n} -> {st} {err}")

# CSV eksport ham shu run_report() dan foydalanadi
for n in ("top-products", "by-category"):
    st, d, h = c.raw("GET", f"/api/export/{n}")
    ok = st == 200
    print(f"  [{'OK' if ok else 'FAIL'}]   export/{n:<12} {st} | "
          f"{str(d)[:70] if not ok else 'CSV'}")
    if not ok:
        fails.append(f"export/{n} -> {st}")

# Dashboard (top_products ni ichida chaqiradi)
st, d, _ = c.raw("GET", "/api/dashboard")
ok = st == 200 and isinstance(d, dict) and "top" in d
print(f"  [{'OK' if ok else 'FAIL'}]   dashboard        {st} | "
      f"top={len(d.get('top') or [])} low={len(d.get('low') or [])}"
      if ok else f"  [FAIL]   dashboard {st} | {str(d)[:100]}")
if not ok:
    fails.append(f"dashboard -> {st}")

c.logout()
print("\nYAKUN:", "BARCHASI OK" if not fails else f"{len(fails)} xato")
for f in fails:
    print("  -", f)
sys.exit(1 if fails else 0)
