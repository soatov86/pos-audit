# POS Audit — Security Audit of a Sales Terminal (POS)

[![Tests](https://github.com/soatov86/pos-audit/actions/workflows/tests.yml/badge.svg)](https://github.com/soatov86/pos-audit/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.1-lightgrey.svg)](https://flask.palletsprojects.com/)

[🇬🇧 English](#english) · [🇷🇺 Русский](#русский) · [🇺🇿 Oʻzbekcha](#oʻzbekcha)

## Screenshots

| | 🇺🇿 Uzbek | 🇬🇧 English | 🇷🇺 Русский |
|---|---|---|---|
| **Login** | ![Login UZ](docs/screenshot-login-uz.png) | ![Login EN](docs/screenshot-login-en.png) | ![Login RU](docs/screenshot-login-ru.png) |
| **Dashboard** | ![Dashboard UZ](docs/screenshot-dashboard-uz.png) | ![Dashboard EN](docs/screenshot-dashboard-en.png) | ![Dashboard RU](docs/screenshot-dashboard-ru.png) |
| **POS Terminal** | ![Terminal UZ](docs/screenshot-terminal-uz.png) | ![Terminal EN](docs/screenshot-terminal-en.png) | ![Terminal RU](docs/screenshot-terminal-ru.png) |

---

<a name="english"></a>
## 🇬🇧 English

### What is this repo?

A Flask-based Point-of-Sale (POS) system together with a **security audit** that was performed on it: API IDOR / access-control fixes, XSS (escape-by-default rendering), a 17-item JavaScript logic audit, and 185 regression tests.

Every fix is covered by a test. Use it to study real-world XSS/IDOR hardening patterns.

### Highlights

- **XSS**: `POS.table()` escapes rendered output by default; columns that intentionally return HTML must be marked `raw: true`. `toast()` escapes text as well (`{html: ...}` is the opt-in for trusted markup).
- **IDOR / access control**: every API endpoint re-checks the role on the server (`api.py`); customer and seller identifiers are only taken from the authorized scope.
- **JS logic audit**: `pos.js`, `app.js`, `panels.js`, `i18n.js` reviewed across 17 items — 13 fixed, 4 justified as non-issues.

### Audit findings (17 items)

| # | Location | Result |
|---|----------|--------|
| 1 | `app.js` `table()` | **XSS**: output escaped by default; HTML columns marked `raw: true` |
| 2 | `pos.js` `canPrice()` | Verified — server enforces it, safe |
| 3 | `openPayment` / `payAndClose` | Removed spoofable `payKind` parameter |
| 4 | `left` variable | Dead code removed |
| 5 | `updateChange()` bonus branch | Comment added |
| 6 | `app.js` `toast()` | Escapes by default; `{html: ...}` opt-in |
| 7 | `panels.js` `panel-reload` | Guard against duplicate listeners |
| 8 | `rep_stock` / `rep_products` | `res.ok` check added on export (no 403 saved as CSV) |
| 9 | `money()` | Verified — not a bug |
| 10 | `liveTable` | Column type detection for empty lists |
| 11 | `panels.js` global `st` | Verified — not a real issue |
| 12 | `dataset.rid` | Dead code removed |
| 13 | Scanner regex `{6,}` | Intentional limit — documented |
| 14 | Escape condition | Redundant branch removed |
| 15 | `SAFE_WORDS` | Intentionally empty — documented |
| 16 | `probe.js` | **Deleted** (never referenced) |
| 17 | `browser_check/` | **Deleted** (stale duplicates) |

### Project structure

```
pos/
  app.py            # Flask application (server)
  api.py            # API endpoints (with permission checks)
  auth.py           # Authentication, roles, permissions
  db.py, schema.sql # SQLite database
  seed.py           # Demo data
  services/         # Business logic (sales, reports, inventory, pricing, shifts)
  views/            # HTML sahifalar (admin, reports, warehouse)
  static/js/        # app.js, pos.js, panels.js, i18n.js
  templates/        # 24 HTML pages (base, login, error, pos, reports, admin, ...)
tests/              # 12 test files + conftest, 185 tests
tools/              # Helper scripts (check_integrity, smoke_live, ...)
config.py           # Configuration
start.bat           # Launch script
```

### Getting started

Requirement: Python 3.10+ (with a virtual environment).

```bat
:: Clone the repository:
git clone https://github.com/soatov86/pos-audit.git
cd pos-audit

:: One-time setup:
python -m venv .venv
.venv\Scripts\python.exe -m pip install flask

:: Run:
start.bat
```

The browser opens automatically at `http://127.0.0.1:8080/terminal`

> ℹ️ **Database**: `data/` is git-ignored — the SQLite database is created locally on first run. If `data/pos.db` does not exist, `start.bat` automatically seeds it with demo data. To rebuild the database from scratch: `start.bat seed`.

**Demo accounts:**

| Login | Password | PIN | Role |
|-------|----------|-----|------|
| `admin` | `admin123` | 1111 | Administrator |
| `manager` | `manager123` | 2222 | Manager |
| `sotuvchi` | `seller123` | 3333 | Seller (+`price.override`) |
| `kassir` | `cashier123` | 4444 | Cashier |
| `omborchi` | `wh12345` | 5555 | Warehouse |

> ⚠️ Demo credentials are for local study only. Always change them in production.

### Tests

```bat
.venv\Scripts\python.exe -m pytest tests -q
```

Result: **185 passed** (auth 110, sales 297, catalog 186, inventory 164, regress2-4, security 66, ui 209, js_audit 7, ...).

The JS tests (`tests/test_js_audit.py`) do not require Node — JS/template files are analyzed statically (a brace-balance parser isolates each `render:` column).

### Integrity check

```bat
.venv\Scripts\python.exe tools/check_integrity.py
```

### Tech stack

- **Backend**: Python, Flask, SQLite
- **Frontend**: Vanilla JS (no framework), Jinja2 templates
- **Security**: CSRF, escape-by-default rendering, role-based access control (RBAC)
- **Testing**: pytest (185 tests)

### License

MIT

---

<a name="русский"></a>
## 🇷🇺 Русский

### Что это за репозиторий?

Торговая система (POS) на Flask вместе с проведённым **аудитом безопасности**: исправления IDOR / контроля доступа в API, XSS (экранирование по умолчанию), аудит JavaScript-логики по 17 пунктам и 185 регрессионных тестов.

Каждое исправление покрыто тестом. Репозиторий можно использовать как пример реальной защиты от XSS/IDOR.

### Основное

- **XSS**: `POS.table()` по умолчанию экранирует вывод; колонки, которые намеренно возвращают HTML, помечаются `raw: true`. `toast()` тоже экранирует текст (`{html: ...}` — явный режим для доверенной разметки).
- **IDOR / контроль доступа**: каждый API-эндпоинт повторно проверяет роль на сервере (`api.py`); идентификаторы покупателей и продавцов берутся только из разрешённой области.
- **Аудит JS-логики**: `pos.js`, `app.js`, `panels.js`, `i18n.js` проверены по 17 пунктам — 13 исправлены, 4 обоснованы как не являющиеся ошибками.

### Найденные проблемы (17 пунктов)

| № | Место | Результат |
|---|-------|-----------|
| 1 | `app.js` `table()` | **XSS**: вывод экранируется по умолчанию; HTML-колонки помечены `raw: true` |
| 2 | `pos.js` `canPrice()` | Проверено — сервер контролирует, безопасно |
| 3 | `openPayment` / `payAndClose` | Удалён подделываемый параметр `payKind` |
| 4 | Переменная `left` | Мёртвый код удалён |
| 5 | Ветка бонуса в `updateChange()` | Добавлен комментарий |
| 6 | `app.js` `toast()` | Экранирование по умолчанию; режим `{html: ...}` |
| 7 | `panels.js` `panel-reload` | Защита от повторного подключения слушателя |
| 8 | `rep_stock` / `rep_products` | Добавлена проверка `res.ok` при экспорте (403 не сохраняется как CSV) |
| 9 | `money()` | Проверено — ошибкой не является |
| 10 | `liveTable` | Определение типа колонки для пустого списка |
| 11 | Глобальный `st` в `panels.js` | Проверено — реальной проблемы нет |
| 12 | `dataset.rid` | Мёртвый код удалён |
| 13 | Регулярное выражение сканера `{6,}` | Намеренное ограничение — задокументировано |
| 14 | Условие экранирования | Избыточная ветка удалена |
| 15 | `SAFE_WORDS` | Намеренно пусто — задокументировано |
| 16 | `probe.js` | **Удалён** (нигде не использовался) |
| 17 | `browser_check/` | **Удалён** (устаревшие дубликаты) |

### Структура проекта

```
pos/
  app.py            # Flask-приложение (сервер)
  api.py            # API-эндпоинты (с проверкой прав)
  auth.py           # Аутентификация, роли, разрешения
  db.py, schema.sql # База данных SQLite
  seed.py           # Демонстрационные данные
  services/         # Бизнес-логика (продажи, отчёты, склад, цены, смены)
  views/            # HTML-страницы (админ, отчёты, склад)
  static/js/        # app.js, pos.js, panels.js, i18n.js
  templates/        # 24 HTML-страниц (base, login, error, pos, отчёты, админ, ...)
tests/              # 12 файлов тестов + conftest, 185 тестов
tools/              # Вспомогательные скрипты (check_integrity, smoke_live, ...)
config.py           # Конфигурация
start.bat           # Скрипт запуска
```

### Запуск

Требование: Python 3.10+ (с виртуальным окружением).

```bat
:: Клонировать репозиторий:
git clone https://github.com/soatov86/pos-audit.git
cd pos-audit

:: Однократно:
python -m venv .venv
.venv\Scripts\python.exe -m pip install flask

:: Запуск:
start.bat
```

Браузер откроется автоматически: `http://127.0.0.1:8080/terminal`

> ℹ️ **База данных**: `data/` находится в .gitignore — база SQLite создаётся локально при первом запуске. Если `data/pos.db` не существует, `start.bat` автоматически заполняет её демо-данными. Полностью пересоздать базу: `start.bat seed`.

**Демонстрационные учётные записи:**

| Логин | Пароль | PIN | Роль |
|-------|--------|-----|------|
| `admin` | `admin123` | 1111 | Администратор |
| `manager` | `manager123` | 2222 | Менеджер |
| `sotuvchi` | `seller123` | 3333 | Продавец (+`price.override`) |
| `kassir` | `cashier123` | 4444 | Кассир |
| `omborchi` | `wh12345` | 5555 | Кладовщик |

> ⚠️ Демонстрационные пароли только для локального изучения. В production обязательно измените их.

### Тесты

```bat
.venv\Scripts\python.exe -m pytest tests -q
```

Результат: **185 passed** (auth 110, sales 297, catalog 186, inventory 164, regress2-4, security 66, ui 209, js_audit 7, ...).

JS-тесты (`tests/test_js_audit.py`) не требуют Node — файлы JS/шаблонов анализируются статически (парсер баланса скобок выделяет каждую колонку `render:`).

### Проверка целостности

```bat
.venv\Scripts\python.exe tools/check_integrity.py
```

### Технологии

- **Backend**: Python, Flask, SQLite
- **Frontend**: Vanilla JS (без фреймворка), шаблоны Jinja2
- **Безопасность**: CSRF, экранирование по умолчанию, ролевой контроль доступа (RBAC)
- **Тестирование**: pytest (185 тестов)

### Лицензия

MIT

---

<a name="oʻzbekcha"></a>
## 🇺🇿 Oʻzbekcha

### Bu repo nima?

Flask asosidagi savdo terminali (POS) va unda bajarilgan **xavfsizlik auditi**: API IDOR/ruxsat tuzatishlari, XSS (escape-by-default render), JS mantiq auditi (17 band) va 185 ta regressiya testi.

Har bir tuzatish test bilan qoplangan. Haqiqiy XSS/IDOR himoya namunalari bilan tanishish uchun foydalaning.

### Asosiy yechimlar

- **XSS**: `POS.table()` render natijasini standart holda `esc()` qiladi; HTML qaytaradigan ustunlar aniq `raw: true` bilan belgilanadi. `toast()` ham matnni escape qiladi (`{html: ...}` — ishonchli markup uchun ataylab).
- **IDOR / ruxsat**: server tomonida har bir endpointda rol qayta tekshiriladi (`api.py`); mijoz/sotuv identifikatorlari faqat ruxsat etilgan doiradan olinadi.
- **JS mantiq auditi**: `pos.js`, `app.js`, `panels.js`, `i18n.js` bo'yicha 17 band tekshirildi — 13 tasi tuzatildi, 4 tasi «xato emas» deb asoslandi.

### Topilgan muammolar (17 band)

| Band | Joy | Natija |
|------|-----|--------|
| 1 | `app.js` `table()` | **XSS**: render natijasi standart escape; HTML ustunlar `raw: true` |
| 2 | `pos.js` `canPrice()` | Tekshirildi — server yakuniy tekshiradi, xavfsiz |
| 3 | `openPayment` / `payAndClose` | Aldamchi `payKind` parametri olib tashlandi |
| 4 | `left` o'zgaruvchisi | O'lik kod o'chirildi |
| 5 | `updateChange()` bonus sharti | Izoh qo'shildi |
| 6 | `app.js` `toast()` | Standart escape; `{html: ...}` rejimi |
| 7 | `panels.js` `panel-reload` | Takroriy birikishdan himoya |
| 8 | `rep_stock` / `rep_products` | Eksportda `res.ok` tekshiruvi (403 CSV bo'lib yuklanmaydi) |
| 9 | `money()` | Tekshirildi — xato emas |
| 10 | `liveTable` | Bo'sh ro'yxatda ustun tipi aniqlash |
| 11 | `panels.js` `st` global | Tekshirildi — haqiqiy muammo emas |
| 12 | `dataset.rid` | O'lik kod o'chirildi |
| 13 | Skaner regex `{6,}` | Ataylab qilingan cheklov — izoh |
| 14 | Escape sharti | Ortiqcha tarmoq olib tashlandi |
| 15 | `SAFE_WORDS` | Ataylab bo'sh — izohda tushuntirilgan |
| 16 | `probe.js` | **O'chirildi** (hech qayerda ulangmagan) |
| 17 | `browser_check/` | **O'chirildi** (eski dublikatlar) |

### Loyiha tuzilmasi

```
pos/
  app.py            # Flask ilovasi (server)
  api.py            # API endpointlari (ruxsat tekshiruvi bilan)
  auth.py           # Autentifikatsiya, rollar, ruxsatlar
  db.py, schema.sql # SQLite ma'lumotlar bazasi
  seed.py           # Demo ma'lumotlar
  services/         # Biznes mantiq (savdo, hisobot, zaxira, narx, smenalar)
  views/            # HTML sahifalar (admin, hisobotlar, omborxona)
  static/js/        # app.js, pos.js, panels.js, i18n.js
  templates/        # 24 ta HTML sahifa (base, login, error, pos, hisobotlar, admin, ...)
tests/              # 12 ta test fayli + conftest, 185 test
tools/              # Yordamchi skriptlar (check_integrity, smoke_live...)
config.py           # Sozlamalar
start.bat           # Ishga tushirish skripti
```

### Ishga tushirish

Talab: Python 3.10+ (virtual muhit bilan).

```bat
:: Repozitoriyani klonlash:
git clone https://github.com/soatov86/pos-audit.git
cd pos-audit

:: Bir marta:
python -m venv .venv
.venv\Scripts\python.exe -m pip install flask

:: Ishga tushirish:
start.bat
```

Brauzer avtomatik ochiladi: `http://127.0.0.1:8080/terminal`

> ℹ️ **Ma'lumotlar bazasi**: `data/` .gitignore'da — SQLite bazasi birinchi ishga tushirishda lokal yaratiladi. Agar `data/pos.db` mavjud bo'lmasa, `start.bat` uni avtomatik demo ma'lumotlar bilan to'ldiradi. Bazani butunlay qayta yaratish: `start.bat seed`.

**Demo hisoblar:**

| Login | Parol | PIN | Rol |
|-------|-------|-----|-----|
| `admin` | `admin123` | 1111 | Administrator |
| `manager` | `manager123` | 2222 | Menejer |
| `sotuvchi` | `seller123` | 3333 | Sotuvchi (+`price.override`) |
| `kassir` | `cashier123` | 4444 | Kassir |
| `omborchi` | `wh12345` | 5555 | Omborchi |

> ⚠️ Demo parollar faqat lokal o'rganish uchun. Production'da albatta o'zgartirilsin.

### Testlar

```bat
.venv\Scripts\python.exe -m pytest tests -q
```

Natija: **185 passed** (auth 110, sales 297, catalog 186, inventory 164, regress2-4, security 66, ui 209, js_audit 7, ...).

JS testlari (`tests/test_js_audit.py`) `node` talab qilmaydi — JS/shablon fayllari statik tahlil qilinadi (skopka balansi parseri bilan har bir `render:` ustuni ajratiladi).

### Izchillik tekshiruvi

```bat
.venv\Scripts\python.exe tools/check_integrity.py
```

### Texnologiyalar

- **Backend**: Python, Flask, SQLite
- **Frontend**: Vanilla JS (frameworksiz), Jinja2 shablonlari
- **Xavfsizlik**: CSRF, escape-by-default render, rol-based access control (RBAC)
- **Test**: pytest (185 test)

### Litsenziya

MIT