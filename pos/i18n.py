"""Savdo terminali (POS) — tillar (uz/en/ru) va matn tarjimasi.

Yondashuv: **kalit sifatida o'zbekcha original matn** ishlatiladi.
Shablonlarda ``{{ _('Savdo terminali') }}``, JS'da ``t("Savdo terminali")``.
Tarjima topilmasa original (o'zbekcha) qaytadi — shuning uchun biror matn
lug'atda tushirib qoldirilsa ham interfeys buzilmaydi, o'zbekcha chiqadi.

Lug'at fayllari: ``pos/locales/<kod>.json``
  { "ui":   { "<uz matn>": "<tarjima>", ... },
    "js":   { ... },
    "server": { ... } }

Server xabarlari dinamik (summa, nom) bo'lgani uchun ular uchun qo'shimcha
``server_patterns`` bo'limi bor: regex + tarjima shabloni (``{0}``, ``{1}``).
"""
from __future__ import annotations

import json
import os
import re

LOCALES = ("uz", "en", "ru")
DEFAULT_LOCALE = "uz"
LANG_LABELS = {"uz": "O'zbekcha", "en": "English", "ru": "Русский"}
LANG_SHORT = {"uz": "UZ", "en": "EN", "ru": "RU"}

LOCALE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "locales")

_cache: dict[str, tuple[float, dict]] = {}   # lang -> (mtime, lug'at)
_pat_cache: dict[str, tuple[float, list]] = {}


def _stamp(lang: str) -> float:
    path = _locale_path(lang)
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def _locale_path(lang: str) -> str:
    """Lug'at faylining YO'LINI qat'iy quradi.

    XAVFSIZLIK: `lang` avval `LOCALES` ro'yxatidan o'tkaziladi (`normalize`),
    shuning uchun bu yerga faqat `uz`/`en`/`ru` tushadi — path traversal
    (`../`, `%2e%2e`) amalda imkonsiz. Qo'shimcha himoya sifatida fayl nomi
    ham ro'yxat bilan tekshiriladi (CodeQL ogohlantirishlarini yopish uchun).
    """
    lang = lang if lang in LOCALES else DEFAULT_LOCALE
    if lang not in LOCALES:  # himoya uchun ikkinchi qatlam
        raise ValueError(f"noma'lum til kodi: {lang!r}")
    return os.path.join(LOCALE_DIR, f"{lang}.json")


# --------------------------------------------------------------------- yuklash
def catalog(lang: str) -> dict:
    """Lug'atni (barcha bo'limlar birlashtirilgan, kichin harfli kalit bilan).
    Fayl mtime o'zgarsa qayta o'qiladi — lug'atni tahrirlash uchun serverni
    qayta ishga tushirish shart emas."""
    lang = lang if lang in LOCALES else DEFAULT_LOCALE
    stamp = _stamp(lang)
    hit = _cache.get(lang)
    if hit and hit[0] == stamp:
        return hit[1]
    merged: dict[str, str] = {}
    path = _locale_path(lang)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        for section in ("ui", "js", "server"):
            for k, v in (data.get(section) or {}).items():
                # @plural|... kalitlari obyekt shaklida (one/few/many) —
                # ularni o'zgarishsiz o'tkazamiz (JS tomoni tp() ishlatadi).
                if isinstance(v, dict) and str(k).startswith("@plural|"):
                    merged[norm_key(k)] = v
                elif isinstance(v, str) and v.strip():
                    merged[norm_key(k)] = v
    _cache[lang] = (stamp, merged)
    return merged


def patterns_raw(lang: str) -> list[dict]:
    """Andozalarni (re, tpl) brauzerga berish uchun oddiy ro'yxat ko'rinishida.
    JS tomoni ham xuddi shu andozalardan foydalanadi — lug'at bir marta
    yoziladi, server va brauzerda bir xil ishlaydi."""
    lang = lang if lang in LOCALES else DEFAULT_LOCALE
    path = _locale_path(lang)
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:  # noqa: BLE001
        return []
    return [{"re": item["re"], "tpl": item["tpl"]}
            for item in (data.get("server_patterns") or [])
            if isinstance(item, dict) and item.get("re") and item.get("tpl")]


def _specificity(rx: re.Pattern) -> int:
    r"""Andozaning maxsuslik darajasi: guruh tashqarisidagi belgilar soni.

    Qancha ko'p «oddiy matn» (ya'ni o'zgaruvchi bo'lmagan qism) bo'lsa,
    andoza shuncha aniq. Masalan `«(.+?)» qoldig'i yetarli emas \(...\)` ~40,
    `^(.+?) \(([^()]+)\)$` esa atigi 4 belgi.
    """
    return len(re.sub(r"\([^()]*\)", "", rx.pattern))


def patterns(lang: str) -> list[tuple[re.Pattern, str]]:
    r"""Dinamik server xabarlari uchun regex -> tarjima shabloni.

    MUHIM: ro'yxat JSON'da yozilgan tartibda EMAS, maxsuslik bo'yicha
    (aniqdan umumiyga) qaytariladi. Sabab: `^(.+?) \(([^()]+)\)$` kabi
    umumiy andoza birinchi kelsa, qavsqda tugaydigan barcha xabarlarni
    o'zlashtirib, `«Non» qoldig'i yetarli emas (mavjud: 2, talab: 5)` kabi
    aniq tarjimalarni bloklab qo'yardi (xabar o'zbekcha qolardi).
    """
    lang = lang if lang in LOCALES else DEFAULT_LOCALE
    stamp = _stamp(lang)
    hit = _pat_cache.get(lang)
    if hit and hit[0] == stamp:
        return hit[1]
    path = _locale_path(lang)
    out: list[tuple[re.Pattern, str]] = []
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            for item in data.get("server_patterns") or []:
                rx, tpl = item.get("re"), item.get("tpl")
                if rx and tpl:
                    out.append((re.compile(rx), tpl))
        except Exception:  # noqa: BLE001 — lug'at buzilsa interfeys ishlashi kerak
            out = []
    # barqaror saralash: teng maxsuslikda JSON tartibi saqlanadi
    out.sort(key=lambda pair: -_specificity(pair[0]))
    _pat_cache[lang] = (stamp, out)
    return out


def reload_catalogs() -> None:
    _cache.clear()
    _pat_cache.clear()


# ----------------------------------------------------------------------- tarjima
_APOS = "\u02bb\u02bc\u02be\u2018\u2019\u00b4`\u2032"


def norm_key(text: str) -> str:
    """Kalitni normallashtirish: barcha apostrof xillari ', пробел bitta, kichin."""
    s = re.sub(r"\s+", " ", text or "").strip()
    for ch in _APOS:
        s = s.replace(ch, "'")
    s = s.replace("\u2019", "'")
    return s.lower()


def lookup(lang: str, text: str) -> str:
    """Bitta matnni tarjima qilish (topilmasa original)."""
    if not text or lang == DEFAULT_LOCALE or lang not in LOCALES:
        return text
    hit = catalog(lang).get(norm_key(text))
    return hit if hit else text


def translate_message(lang: str, text: str) -> str:
    """Server xabarini tarjima qilish: avval aniq kalit, keyin regex andoza."""
    if not text or lang == DEFAULT_LOCALE or lang not in LOCALES:
        return text
    exact = lookup(lang, text)
    if exact != text:
        return exact
    norm = re.sub(r"\s+", " ", text.strip())
    for rx, tpl in patterns(lang):
        m = rx.fullmatch(norm)
        if not m:
            continue
        groups = m.groups()
        try:
            # Guruh qiymatlari ham tarjima qilinadi: "💵 Naqd — sanoq" kabi
            # iboralarda to'lov turi o'zbekcha qolmasligi uchun.
            # XAVFSIZLIK: catalog() faqat LUG'AT KALITLARINI saqlaydi, shuning
            # uchun mahsulot/mijoz nomi tasodifan biror tarjimaga to'g'ri
            # kelmaydi — faqat aynan kalit bo'lgan qismlar o'zgaradi.
            groups = tuple(lookup(lang, gg) if isinstance(gg, str) else gg
                           for gg in groups)
            # Andoza ikki xil ko'rinishda yozilishi mumkin: %s (qulayroq)
            # yoki {0}/{1} (str.format usuli).
            #
            # EHTIYOT: "%s" % groups ishlatilmaydi — andozada %s'dan tashqari
            # % belgilari bo'lsa (masalan "Tax (%s% included)") TypeError
            # beradi va tarjima butunlay qulab, matn o'zbekcha qoladi.
            # Shuning uchun almashtirish qo'lda, birinchi %s dan boshlab.
            if "%s" in tpl:
                out = tpl
                for gg in groups:
                    if "%s" not in out:
                        break
                    out = out.replace("%s", str(gg), 1)
                return out
            return tpl.format(*groups)
        except (IndexError, KeyError, TypeError):
            return text
    return text


# ------------------------------------------------------------------ so'rov holati
def normalize(code: str | None) -> str:
    if not code:
        return DEFAULT_LOCALE
    code = str(code).strip().lower().split("-")[0].split("_")[0]
    return code if code in LOCALES else DEFAULT_LOCALE


def detect(request_obj, session_obj) -> str:
    """Til: ?lang= > session > Cookie(til_tanlovi) > Accept-Language > default."""
    try:
        q = request_obj.args.get("lang")
        if q:
            return normalize(q)
    except Exception:  # noqa: BLE001
        pass
    try:
        s = session_obj.get("lang")
        if s:
            return normalize(s)
    except Exception:  # noqa: BLE001
        pass
    try:
        c = request_obj.cookies.get("pos_lang")
        if c:
            return normalize(c)
    except Exception:  # noqa: BLE001
        pass
    try:
        header = request_obj.headers.get("Accept-Language", "")
        for part in header.split(","):
            code = normalize(part.split(";")[0])
            if code != DEFAULT_LOCALE and code in LOCALES:
                return code
    except Exception:  # noqa: BLE001
        pass
    return DEFAULT_LOCALE


def version(lang: str) -> str:
    """Lug'at faylining versiyasi (mtime) — brauzer kesh kaliti uchun.
    Kunlik sana emas: lug'at tahrirlansa kesh avtomatik yangilanadi."""
    return str(int(_stamp(lang)))


def money_words(lang: str) -> str:
    # Rus tilida o'zbek pul birligi "сум" deb yoziladi ("som" — qirg'iz tili).
    return {"uz": "so'm", "en": "UZS", "ru": "сум"}.get(lang, "so'm")
