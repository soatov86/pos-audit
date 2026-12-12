# Xavfsizlik auditi — batafsil hisobot

> To'liq ro'yxat README'dagi 17 bandlik jadvalda. Ushbu hujjatda har bir band
> uchun: muammo, tahlil, yechim va tekshiruv. Barcha tuzatishlar test bilan
> qoplangan (185 test, `pytest tests -q`).

## 1. `app.js` `table()` — XSS (render escape-by-default)

**Muammo:** `render:` kolonkalari natijasini to'g'ridan-to'g'ri `innerHTML` ga
yozardi — mahsulot/mijoz nomi kabi foydalanuvchi kiritgan matn HTML sifatida
bajarilishi mumkin edi.

**Yechim:** `table()` render natijasini standart holda `esc()` qiladi. HTML
qaytarishi aniq kerak bo'lgan kolonkalar `raw: true` bilan belgilanadi —
bu opt-in yondashuv: xato qilish oson emas, chunki `raw` ni qolda yozish kerak.

**Tekshiruv:** `tests/test_js_audit.py` (skopka balansi parseri bilan har bir
`render:` kolonkasi ajratiladi va `raw` belgisi tekshiriladi).

## 2. `pos.js` `canPrice()` — client-side narx tekshiruvi

**Tahlil:** `canPrice()` faqat UI tugmasini bloklash uchun; yakuniy qaror
serverda (`api.py`) rol va `price.override` ruxsati bo'yicha qayta
tekshiriladi. Client-side tekshiruv — himoya emas, qulaylik.

**Natija:** Xavfsiz. O'zgartirish talab etilmaydi.

## 3. `openPayment` / `payAndClose` — `payKind` parametri

**Muammo:** To'lov turi client tomonidan parametr orqali uzatilar edi —
o'rtadagi kishi yoki skript uni almashtirishi mumkin.

**Yechim:** `payKind` parametri olib tashlandi; server to'lov turini o'zi,
sessiya va smena kontekstidan aniqlaydi.

## 4. `left` o'zgaruvchisi — o'lik kod

**Yechim:** Hech qayerda ishlatilmagan `left` o'zgaruvchisi o'chirildi.

## 5. `updateChange()` bonus sharti

**Tahlil:** Bonus hisoblash shartida noaniq izoh bor edi. Mantiq to'g'ri —
faqat izoh qo'shildi (nima uchun aynan shu shart).

## 6. `app.js` `toast()` — escape-by-default

**Muammo:** `toast()` matnni HTML sifatida chiqarardi.

**Yechim:** Standart holda `esc()`; ishonchli markup uchun faqat
`{html: ...}` rejimi (qasadan).

## 7. `panels.js` `panel-reload` — takroriy listener

**Muammo:** Har bir `panel-reload` hodisasida yangi listener birikardi —
panellar ko'p marta qayta yuklanib, xotira oqardi.

**Yechim:** Bir marta birikish uchun guard (flag) qo'shildi.

## 8. `rep_stock` / `rep_products` — eksportda `res.ok`

**Muammo:** Eksport fetch natijasi tekshirilmagan edi — 403/500 javobi ham
CSV fayl sifatida saqlanardi.

**Yechim:** `res.ok` tekshiruvi qo'shildi; xato bo'lsa foydalanuvchiga
xabar chiqadi, fayl saqlanmaydi.

## 9. `money()` — summa yaxlitlash

**Tahlil:** `money()` 2 xona bilan yaxlitlaydi — bu POS uchun to'g'ri (so'm
o'nda-uluklarsiz ishlaydi). Xato emas.

## 10. `liveTable` — bo'sh ro'yxatda ustun tipi

**Muammo:** Bo'sh ma'lumotlar ro'yxatida ustun tipi aniqlanmas, jadval buzilardi.

**Yechim:** Bo'sh ro'yxatda ham boshlang'ich ustun tipi saqlanadi.

## 11. `panels.js` global `st` holati

**Tahlil:** Global `st` obyekti ataylab bitta — panellar bir xil holatni
ulashadi. Bu xato emas, arxitektura qarori.

## 12. `dataset.rid` — o'lik kod

**Yechim:** Hech qayerda o'qilmagan `dataset.rid` yozuvi o'chirildi.

## 13. Skaner regex `{6,}` cheklovi

**Tahlil:** `{6,}` cheklovi ataylab qo'yilgan (juda uzun mosliklardan
kelib chiqadigan ReDoS xavfini kamaytiradi). Hujjatlashtirildi.

## 14. Escape sharti — orttiqcha tarmoq

**Yechim:** Ikki marta ketma-ket escape qiladigan ortiqcha tarmoq olib
tashlandi (ikki marta escape — matnni buzardi: `&amp;amp;`).

## 15. `SAFE_WORDS` — ataylab bo'sh

**Tahlil:** Ro'yxat bo'sh — whitelist yondashuvi XSS'da ishonchsiz
(dengizlar har doim topiladi). Escape-by-default afzal. Izohda tushuntirildi.

## 16. `probe.js` — o'chirildi

Fayl hech qayerda ulangmagan edi (skript qoldig'i) — o'chirildi.

## 17. `browser_check/` — o'chirildi

Eski dublikat skriptlar papkasi — asosiy kod bilan ziddiyat keltirmasligi
uchun o'chirildi.

---

## Qo'shimcha: CodeQL skanerlash (2026-12-12)

GitHub CodeQL 13 ta ogohlantirish berdi; ular tahlil qilinib, quyidagilar
bajarildi (commit `6a1ab4e`):

| Ogohlantirish | Joy | Tahlil | Harakat |
|---|---|---|---|
| Uncontrolled data in path expression (×7) | `pos/i18n.py` | `lang` avval `LOCALES` ro'yxatidan o'tadi — amalda traversal imkonsiz, lekin himoya qatlami kerak | `_locale_path()` yordamchisi: ro'yxat + ikkinchi tekshiruv bilan qat'iy yo'l qurish |
| DOM text reinterpreted as HTML | `base.html:102` | `location='/location/'+this.value` — select qiymati DOM'dan | `encodeURIComponent(this.value)` |
| Workflow does not contain permissions | `tests.yml` | Default `GITHUB_TOKEN` ruxsatlari keng | `permissions: contents: read` qo'shildi |
| URL redirection from remote source (×3) | `app.py`, `auth.py` | **Soxta musbat**: `safe_next()`/`referrer_path()` allaqachon ichki yo'lni majburiy qiladi | O'zgartirish shart emas; CodeQL'ga «false positive» deb belgilash mumkin |
| Information exposure through an exception | `api.py:32` | `BizError` — faqat biznes-xato matni (maxsus tuzilgan), ichki tafsilot emas | O'zgartirish shart emas |

> CodeQL ogohlantirishlari Security → Code scanning sahifasida qolaveradi;
> ularni «Close → False positive» bilan yopish mumkin (har bir o'zgarish
> uchun alohida qaror).

## Regressiya testlari

- **185 test** — `pytest tests -q` (~40 s).
- JS audit testlari `node` talab qilmaydi — statik tahlil.
- Izchillik: `tools/check_integrity.py` → «XULOSA: IZCHILLIK BUZILMAGAN».