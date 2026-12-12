from playwright.sync_api import sync_playwright

p = sync_playwright().start()
b = p.chromium.launch()
pg = b.new_page(viewport={'width': 1280, 'height': 800})

# Login sahifasi
pg.goto('http://127.0.0.1:8099/login')
pg.wait_for_load_state('networkidle')
pg.screenshot(path='docs/screenshot-login.png')

# Login qilish
pg.fill('input[name=login]', 'admin')
pg.fill('input[name=password]', 'admin123')
pg.press('input[name=password]', 'Enter')
pg.wait_for_load_state('networkidle')

# Dashboard
pg.screenshot(path='docs/screenshot-dashboard.png')

# Terminal (POS)
pg.goto('http://127.0.0.1:8099/terminal')
pg.wait_for_load_state('networkidle')
pg.screenshot(path='docs/screenshot-terminal.png')

b.close()
p.stop()
print('OK')