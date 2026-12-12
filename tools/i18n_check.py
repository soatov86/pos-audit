# pos.js ichidagi barcha t("...") kalitlarini en.json / ru.json bilan solishtiradi
import json
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

src = open(r'pos\static\js\pos.js', encoding='utf-8').read()
pat = re.compile(r"\bt\(\s*(['\"])((?:\\.|(?!\1)[^\\])*)\1")
keys = set()
for m in pat.finditer(src):
    k = m.group(2)
    k = k.replace("\\'", "'").replace('\\"', '"').replace('\\\\', '\\')
    k = k.replace('\\u02bb', '\u02bb')
    keys.add(k)


def flat(path):
    d = json.load(open(path, encoding='utf-8'))
    out = {}
    for sec, val in d.items():
        if isinstance(val, dict):
            out.update(val)
        else:
            out[sec] = val
    return out


en = flat(r'pos\locales\en.json')
ru = flat(r'pos\locales\ru.json')

missing_en = sorted(k for k in keys if k not in en)
missing_ru = sorted(k for k in keys if k not in ru)

print('JS t() kalitlari soni:', len(keys))
print('en.json da yoq:', len(missing_en))
for k in missing_en:
    print('  EN yoq:', repr(k))
print('ru.json da yoq:', len(missing_ru))
for k in missing_ru:
    print('  RU yoq:', repr(k))
