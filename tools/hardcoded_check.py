# pos.js ichida t() ga bog'lanmagan, foydalanuvchiga ko'rinadigan o'zbekcha matnlarni topadi
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')
src = open(r'pos\static\js\pos.js', encoding='utf-8').read()
lines = src.split('\n')

# Foydalanuvchiga ko'rinadigan funksiya argumentlaridagi matnlar
UIFN = r'(toast|confirmDlg|promptNum|promptText|dlg|modal|title|label|placeholder)'
# o'zbekcha so'z belgilari (oddiy lotin so'zlari)
UZ = re.compile(r"\b(qo'?shildi|qo'shildi|Buni|Yangi|Savdo|tasdiq|Tasdiq|kerak|uchun|bor|yo'?q|bo'ls|qiling|urmizmi|asimizmi|tugagan|topilmadi|Ishlatish|ball|so'm|soʻm|smena|Smena|chek|Chek|yopildi|ochildi|dastlabki|Boshlang)\b")

found = 0
for i, l in enumerate(lines, 1):
    ls = l.strip()
    if ls.startswith(('//', '*', '/*')):
        continue
    # har bir string literalni olamiz
    for m in re.finditer(r"'((?:\\.|[^'\\])*)'|`((?:\\.|[^`\\])*)`", l):
        s = m.group(1) or m.group(2) or ''
        if not s:
            continue
        # t("...") ichidagi kalit emasligini tekshirish: oldida t( bo'lsa
        pre = l[:m.start()]
        if re.search(r'\bt\(\s*$', pre):
            continue
        if UZ.search(s):
            print(f'{i}: {ls[:160]}')
            found += 1
            break

print('--- jami shubjali qatorlar:', found)
