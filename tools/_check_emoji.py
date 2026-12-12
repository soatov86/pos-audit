"""Lug'atlarda emoji kalit/qiymat qolmaganini va keraksizligini tekshirish."""
import re
import json

EMO = re.compile(r'[\U0001F300-\U0001FAFF\u2600-\u27BF\u2190-\u21FF\u23F8\u2716\uFE0F]')

for f in ['pos/locales/en.json', 'pos/locales/ru.json']:
    d = json.load(open(f, encoding='utf-8'))
    bad_k = [k for k in d if EMO.search(k)]
    bad_v = [k for k, v in d.items() if isinstance(v, str) and EMO.search(v)]
    print(f, '-> emoji kalit:', len(bad_k), '| emoji qiymat:', len(bad_v))
    for k in bad_k[:20]:
        print('   K:', k.encode('ascii', 'backslashreplace').decode())
    for k in bad_v[:20]:
        print('   V:', k.encode('ascii', 'backslashreplace').decode())