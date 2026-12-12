"""i18n qatlamini tekshiradi: lug'at yuklash, tarjima, dinamik xabar andozalari."""
from pos import i18n


def main() -> int:
    fails: list[str] = []

    def check(name: str, got, want) -> None:
        ok = got == want
        print(("  OK  " if ok else "  FAIL") + f" {name}: {got!r}" + ("" if ok else f" != {want!r}"))
        if not ok:
            fails.append(name)

    en, ru = i18n.catalog("en"), i18n.catalog("ru")
    print(f"lug'at: en={len(en)} ru={len(ru)}")
    if len(en) < 300 or len(ru) < 300:
        fails.append("lug'at juda kichik")

    # 1) oddiy kalitlar
    check("en menyu", i18n.lookup("en", "Savdo terminali"), "Sales terminal")
    check("ru menyu", i18n.lookup("ru", "Savdo terminali"), "Торговый терминал")
    check("uz o'zgarmaydi", i18n.lookup("uz", "Savdo terminali"), "Savdo terminali")
    check("apostrof normallashtirish", i18n.lookup("en", "Ko\u02bbchirishlar"), "Transfers")
    check("katta-kichik farqsiz", i18n.lookup("en", "SAVDO TERMINALI"), "Sales terminal")
    check("tarjima yo'qsa original", i18n.lookup("en", "Umuman yo'q kalit xyz"), "Umuman yo'q kalit xyz")

    # 2) dinamik server xabarlari (regex andoza)
    check("to'lov yetarli emas (en)",
          i18n.translate_message("en", "To'lov yetarli emas: 700 000 kiritildi, 743 000 kerak"),
          "Insufficient payment: 700 000 entered, 743 000 required")
    check("ko'pi bilan (ru)",
          i18n.translate_message("ru", "\u00abPowerbank 10000mAh\u00bb ni ko'pi bilan 1 dona qaytarish mumkin"),
          "\u00abPowerbank 10000mAh\u00bb — можно вернуть не более 1 шт")
    check("qoldiq yetarli emas (en)",
          i18n.translate_message("en", "\u00abNon\u00bb qoldig'i yetarli emas (mavjud: 2, talab: 5)"),
          'Insufficient stock for "Non" (available: 2, required: 5)')
    check("aniq server kaliti (ru)",
          i18n.translate_message("ru", "Savdo topilmadi"), "Продажа не найдена")
    check("uz xabar o'zgarmaydi",
          i18n.translate_message("uz", "Savdo topilmadi"), "Savdo topilmadi")

    # 3) til tanlash
    check("normalize", i18n.normalize("EN-US"), "en")
    check("normalize noma'lum", i18n.normalize("de"), "uz")
    check("money_words", i18n.money_words("en"), "UZS")

    # 4) lug'atdagi kalitlar topilishi kerak. Ba'zi kalitlar tarjimada ham
    # bir xil (masalan "Top 20"), shuning uchun faqat farq qiladiganlarini tekshiramiz.
    for lang in ("en", "ru"):
        cat = i18n.catalog(lang)
        missing = [k for k in cat if cat[k] != k and i18n.lookup(lang, k) == k]
        if missing:
            fails.append(f"{lang}: {len(missing)} kalit qayta topilmadi, masalan {missing[:3]}")

    print()
    if fails:
        print("YAKUN: XATOLAR:", fails)
        return 1
    print("YAKUN: BARCHASI OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
