from playwright.sync_api import sync_playwright

p = sync_playwright().start()
b = p.chromium.launch()
pg = b.new_page(viewport={'width': 1280, 'height': 800})


def shot(name):
    pg.wait_for_timeout(400)
    pg.screenshot(path=f'docs/{name}.png')


# LOGIN
pg.goto('http://127.0.0.1:8099/login')
pg.wait_for_load_state('networkidle')
shot('screenshot-login-uz')
pg.click('a.lang-btn:has-text("EN")')
shot('screenshot-login-en')
pg.click('a.lang-btn:has-text("RU")')
shot('screenshot-login-ru')

# UZ'ga qaytib login qilamiz
pg.click('a.lang-btn:has-text("UZ")')
pg.fill('input[name=login]', 'admin')
pg.fill('input[name=password]', 'admin123')
pg.press('input[name=password]', 'Enter')
pg.wait_for_load_state('networkidle')

# DASHBOARD
shot('screenshot-dashboard-uz')
pg.click('a.lang-btn:has-text("EN")')
shot('screenshot-dashboard-en')
pg.click('a.lang-btn:has-text("RU")')
shot('screenshot-dashboard-ru')

# TERMINAL
pg.click('a.lang-btn:has-text("UZ")')
pg.goto('http://127.0.0.1:8099/terminal')
pg.wait_for_load_state('networkidle')
shot('screenshot-terminal-uz')
pg.click('a.lang-btn:has-text("EN")')
shot('screenshot-terminal-en')
pg.click('a.lang-btn:has-text("RU")')
shot('screenshot-terminal-ru')

b.close()
p.stop()
print('OK')