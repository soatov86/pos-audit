# pos.js sintaksis tekshiruvi: qavslar muvozanati + string/comment holati
import sys

path = r'pos\static\js\pos.js'
s = open(path, encoding='utf-8').read()
n = len(s)
i = 0
line = 1
stack = []
in_s = None
esc = False
TEMPLATE = 0  # template literal chuqurligi
errors = []

def err(msg):
    errors.append(f'{msg} (qator {line})')

while i < n:
    c = s[i]
    if c == '\n':
        line += 1
        i += 1
        continue
    if in_s:
        if esc:
            esc = False
        elif c == '\\':
            esc = True
        elif in_s in ('"', "'") and c == in_s:
            in_s = None
        elif in_s == '`' and c == '`':
            in_s = None
        elif in_s == '`' and c == '$' and i + 1 < n and s[i + 1] == '{':
            # ${ ... } ifodasi: o'zi string holatida qolamiz, qatorni 2 ga suramiz
            i += 2
            continue
        elif in_s in ('"', "'") and c == '\n':
            err('string yangi qatorga o\'tib ketdi')
            in_s = None
        i += 1
        continue
    if c == '/' and i + 1 < n and s[i + 1] == '/':
        while i < n and s[i] != '\n':
            i += 1
        continue
    if c == '/' and i + 1 < n and s[i + 1] == '*':
        i += 2
        while i + 1 < n and not (s[i] == '*' and s[i + 1] == '/'):
            if s[i] == '\n':
                line += 1
            i += 1
        i += 2
        continue
    if c in ('"', "'", '`'):
        in_s = c
        i += 1
        continue
    if c in '([{':
        stack.append((c, line, ''))
        i += 1
        continue
    if c in ')]}':
        if not stack:
            err(f'siqilgan {c} ga ochilmagan juft topilmadi')
            break
        o, ol, kind = stack.pop()
        exp = {'(': ')', '[': ']', '{': '}'}[o]
        if c != exp:
            err(f'{o} (qator {ol}) yopilmadi, {c} kelib qoldi')
            break
        i += 1
        continue
    i += 1

if stack:
    for o, ol, kind in stack[:5]:
        err(f'ochiq {o} (qator {ol}) yopilmagan')
if in_s:
    err(f'yopilmagan string {in_s}')

if errors:
    print('XATOLAR:')
    for e in errors:
        print(' -', e)
    sys.exit(1)
print('qavslar va stringlar muvozanatli, umumiy qatorlar:', line)
