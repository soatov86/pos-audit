# POS Audit — Savdo terminali (POS) xavfsizlik auditi

Flask asosidagi savdo terminali (POS) loyihasi va unda bajarilgan **xavfsizlik auditi**: API IDOR/ruxsat tuzatishlari, XSS (escape-by-default), JS mantiq auditi (17 band) va 185 ta regressiya testi.

## Nima uchun bu repo?

Bu repo — audit natijasi: zaif joylar topilib tuzatildi, har bir tuzatish uchun test yozildi. Qiziqish bilan o'rganish uchun:

- **XSS**: `POS.table()` render natijasini standart holda `esc()` qiladi; HTML qaytaradigan ustunlar aniq `raw: true` bilan belgilanadi. `toast()` ham matnni escape qiladi (`{html: ...}` — ataylab HTML uchun).
- **IDOR/ruxsat**: server tomonida har bir endpointda rol tekshiruvi (`api.py`), mijoz/sotuv identifikatori faqat ruxsat etilgan doiradan olinadi.
- **JS mantiq auditi**: `pos.js`, `app.js`, `panels.js`, `i18n.js` bo'yicha 17 band tekshirildi — 13 tasi tuzatildi, 4 tasi «xato emas» deb asoslandi.

## Tuzatishlar (JS audit, 17 band)

| Band | Joy | Natija |
|------|-----|--------|
| 1 | `app.js` `table()` | **XSS**: render natijasi standart escape; HTML ustunlar `raw: true` |
| 2 | `pos.js` `canPrice()` | Tekshirildi — server yakuniy tekshiradi, xavfsiz |
| 3 | `openPayment`/`payAndClose` | Aldamchi `payKind` parametri olib tashlandi |
| 4 | `left` o'zgaruvchisi | O'lik kod o'chirildi |
| 5 | `updateChange()` bonus sharti | Izoh qo'shildi |
| 6 | `app.js` `toast()` | Standart escape; `{html: ...}` rejimi |
| 7 | `panels.js` `panel-reload` | Takroriy birikishdan himoya |
| 8 | `rep_stock`/`rep_products` | Eksportda `res.ok` tekshiruvi |
| 9 | `money()` | Tekshirildi — xato emas |
| 10 | `liveTable` | Bo'sh ro'yxatda ustun tipi aniqlash |
| 11 | `panels.js` `st` global | Tekshirildi — haqiqiy muammo emas |
| 12 | `dataset.rid` | O'lik kod o'chirildi |
| 13 | Skaner regex `{6,}` | Ataylab qilingan cheklov — izoh |
| 14 | Escape sharti | Ortiqcha tarmoq olib tashlandi |
| 15 | `SAFE_WORDS` | Ataylab bo'sh — izohda tushuntirilgan |
| 16 | `probe.js` | **O'chirildi** (ulangmagan) |
| 17 | `browser_check/` | **O'chirildi** (eski dublikatlar) |

## Loyiha tuzilmasi

```
pos/
  app.py            # Flask ilovasi (server)
  api.py            # API endpointlari (ruxsat tekshiruvi bilan)
  auth.py           # Autentifikatsiya, rollar, ruxsatlar
  db.py, schema.sql # SQLite ma'lumotlar bazasi
  seed.py           # Demo ma'lumotlar
  services/         # Biznes mantiq (savdo, hisobot, zaxira, narx)
  static/js/        # app.js, pos.js, panels.js, i18n.js
  templates/        # 18 ta HTML sahifa
tests/              # 13 ta test fayli, 185 test
tools/              # Yordamchi skriptlar (check_integrity, smoke_live...)
config.py           # Sozlamalar
start.bat           # Ishga tushirish skripti
```

## Ishga tushirish

Talab: Python 3.10+ (virtual muhit bilan).

```bat
:: Bir marta:
python -m venv .venv
.venv\Scripts\python.exe -m pip install flask

:: Ishga tushirish:
start.bat
```

Brauzer avtomatik ochiladi: `http://127.0.0.1:8080/terminal`

**Demo hisoblar:**

| Login | Parol | PIN | Rol |
|-------|-------|-----|-----|
| `admin` | `admin123` | 1111 | Administrator |
| `manager` | `manager123` | 2222 | Menejer |
| `sotuvchi` | `seller123` | 3333 | Sotuvchi (+`price.override`) |
| `kassir` | `cashier123` | 4444 | Kassir |
| `omborchi` | `wh12345` | 5555 | Omborchi |

> ⚠️ Demo parollar faqat lokal o'rganish uchun. Production'da albatta o'zgartirilsin.

## Testlar

```bat
.venv\Scripts\python.exe -m pytest tests -q
```

Natija: **185 passed** (auth 110, sales 297, catalog 186, inventory 164, regress2-4, security 66, ui 209, js_audit 7, ...).

JS testlari (`tests/test_js_audit.py`) `node` talab qilmaydi — JS/shablon fayllari statik tahlil qilinadi (skopka balansi parseri bilan `render:` ustunlari ajratiladi).

## Izchillik tekshiruvi

```bat
$env:PYTHONPATH="D:\test_d"; .venv\Scripts\python.exe tools/check_integrity.py
```

## Texnologiyalar

- **Backend**: Python, Flask, SQLite
- **Frontend**: Vanilla JS (frameworksiz), Jinja2 shablonlari
- **Xavfsizlik**: CSRF, escape-by-default render, rol-based access control (RBAC)
- **Test**: pytest (185 test)

## Litsenziya

MIT