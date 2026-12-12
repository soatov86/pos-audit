from playwright.sync_api import sync_playwright

p = sync_playwright().start()
b = p.chromium.launch()
pg = b.new_page(viewport={'width': 1280, 'height': 800})
pg.goto('http://127.0.0.1:8099/login')
pg.wait_for_load_state('networkidle')

for tag in ['button', 'a', 'span', 'div']:
    els = pg.query_selector_all(tag)
    for el in els:
        txt = el.inner_text().strip()
        if txt in ('UZ', 'EN', 'RU'):
            cls = el.get_attribute('class') or ''
            eid = el.get_attribute('id') or ''
            print(f'{tag}: "{txt}" class="{cls}" id="{eid}"')

b.close()
p.stop()