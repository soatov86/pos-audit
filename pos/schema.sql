-- Savdo terminali (POS) — SQLite sxemasi
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    login         TEXT NOT NULL UNIQUE,
    name          TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    pin           TEXT,
    role          TEXT NOT NULL DEFAULT 'seller',
    perms         TEXT NOT NULL DEFAULT '[]',
    active        INTEGER NOT NULL DEFAULT 1,
    commission    REAL NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    last_login    TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS locations (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT NOT NULL,
    address   TEXT DEFAULT '',
    phone     TEXT DEFAULT '',
    is_main   INTEGER NOT NULL DEFAULT 0,
    active    INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS categories (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT NOT NULL UNIQUE,
    parent_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    color     TEXT DEFAULT '#2f6df6'
);

CREATE TABLE IF NOT EXISTS suppliers (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    name    TEXT NOT NULL,
    phone   TEXT DEFAULT '',
    email   TEXT DEFAULT '',
    address TEXT DEFAULT '',
    note    TEXT DEFAULT '',
    active  INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS products (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    sku          TEXT NOT NULL UNIQUE,
    barcode      TEXT DEFAULT '',
    parent_id    INTEGER REFERENCES products(id) ON DELETE SET NULL,
    variant_label TEXT DEFAULT '',
    name         TEXT NOT NULL,
    category_id  INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    supplier_id  INTEGER REFERENCES suppliers(id) ON DELETE SET NULL,
    unit         TEXT DEFAULT 'dona',
    cost_price   INTEGER NOT NULL DEFAULT 0,
    price        INTEGER NOT NULL DEFAULT 0,
    tax_percent  REAL NOT NULL DEFAULT 15,
    track_stock  INTEGER NOT NULL DEFAULT 1,
    min_stock    REAL NOT NULL DEFAULT 0,
    active       INTEGER NOT NULL DEFAULT 1,
    is_service   INTEGER NOT NULL DEFAULT 0,
    note         TEXT DEFAULT '',
    created_at   TEXT NOT NULL,
    updated_at   TEXT
);
CREATE INDEX IF NOT EXISTS ix_products_name ON products(name);
CREATE INDEX IF NOT EXISTS ix_products_barcode ON products(barcode);
CREATE INDEX IF NOT EXISTS ix_products_cat ON products(category_id);

CREATE TABLE IF NOT EXISTS stock_levels (
    product_id  INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    location_id INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,
    qty         REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (product_id, location_id)
);

CREATE TABLE IF NOT EXISTS stock_movements (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id  INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    location_id INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,
    qty         REAL NOT NULL,
    kind        TEXT NOT NULL,
    ref         TEXT DEFAULT '',
    user_id     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_sm_prod ON stock_movements(product_id, created_at);

CREATE TABLE IF NOT EXISTS customers (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL,
    phone           TEXT DEFAULT '',
    email           TEXT DEFAULT '',
    card_number     TEXT UNIQUE,
    points          INTEGER NOT NULL DEFAULT 0,
    credit          INTEGER NOT NULL DEFAULT 0,
    discount_percent REAL NOT NULL DEFAULT 0,
    tags            TEXT DEFAULT '',
    note            TEXT DEFAULT '',
    marketing_ok    INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_cust_phone ON customers(phone);

CREATE TABLE IF NOT EXISTS sales (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    number          TEXT NOT NULL UNIQUE,
    kind            TEXT NOT NULL DEFAULT 'sale',
    status          TEXT NOT NULL DEFAULT 'completed',
    location_id     INTEGER NOT NULL REFERENCES locations(id),
    user_id         INTEGER NOT NULL REFERENCES users(id),
    customer_id     INTEGER REFERENCES customers(id) ON DELETE SET NULL,
    shift_id        INTEGER REFERENCES shifts(id) ON DELETE SET NULL,
    subtotal        INTEGER NOT NULL DEFAULT 0,
    discount_total  INTEGER NOT NULL DEFAULT 0,
    tax_total       INTEGER NOT NULL DEFAULT 0,
    tip             INTEGER NOT NULL DEFAULT 0,
    total           INTEGER NOT NULL DEFAULT 0,
    paid            INTEGER NOT NULL DEFAULT 0,
    change          INTEGER NOT NULL DEFAULT 0,
    cost_total      INTEGER NOT NULL DEFAULT 0,
    points_earned   INTEGER NOT NULL DEFAULT 0,
    points_redeemed INTEGER NOT NULL DEFAULT 0,
    note            TEXT DEFAULT '',
    original_sale_id INTEGER REFERENCES sales(id) ON DELETE SET NULL,
    external_id     TEXT DEFAULT '',
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_sales_day ON sales(created_at);
CREATE INDEX IF NOT EXISTS ix_sales_user ON sales(user_id, created_at);

CREATE TABLE IF NOT EXISTS sale_items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_id     INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
    product_id  INTEGER REFERENCES products(id) ON DELETE SET NULL,
    name        TEXT NOT NULL,
    sku         TEXT DEFAULT '',
    qty         REAL NOT NULL,
    price       INTEGER NOT NULL DEFAULT 0,
    cost_price  INTEGER NOT NULL DEFAULT 0,
    tax_percent REAL NOT NULL DEFAULT 0,
    discount    INTEGER NOT NULL DEFAULT 0,
    line_total  INTEGER NOT NULL DEFAULT 0,
    promo_id    INTEGER,
    note        TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_si_sale ON sale_items(sale_id);
CREATE INDEX IF NOT EXISTS ix_si_prod ON sale_items(product_id);

CREATE TABLE IF NOT EXISTS payments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_id    INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
    method     TEXT NOT NULL,
    amount     INTEGER NOT NULL,
    tip        INTEGER NOT NULL DEFAULT 0,
    ref        TEXT DEFAULT '',
    shift_id   INTEGER REFERENCES shifts(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_pay_sale ON payments(sale_id);
CREATE INDEX IF NOT EXISTS ix_pay_shift ON payments(shift_id, created_at);

CREATE TABLE IF NOT EXISTS held_sales (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT DEFAULT '',
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    location_id INTEGER NOT NULL,
    payload     TEXT NOT NULL,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS promotions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    kind        TEXT NOT NULL,
    value       REAL NOT NULL DEFAULT 0,
    min_amount  INTEGER NOT NULL DEFAULT 0,
    min_qty     REAL NOT NULL DEFAULT 0,
    free_qty    REAL NOT NULL DEFAULT 0,
    category_id INTEGER REFERENCES categories(id) ON DELETE CASCADE,
    product_id  INTEGER REFERENCES products(id) ON DELETE CASCADE,
    start_at    TEXT,
    end_at      TEXT,
    priority    INTEGER NOT NULL DEFAULT 100,
    stackable   INTEGER NOT NULL DEFAULT 0,
    active      INTEGER NOT NULL DEFAULT 1,
    note        TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS purchase_orders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    number      TEXT NOT NULL UNIQUE,
    supplier_id INTEGER REFERENCES suppliers(id) ON DELETE SET NULL,
    location_id INTEGER NOT NULL REFERENCES locations(id),
    status      TEXT NOT NULL DEFAULT 'draft',
    expected_at TEXT,
    note        TEXT DEFAULT '',
    created_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at  TEXT NOT NULL,
    received_at TEXT
);

CREATE TABLE IF NOT EXISTS po_lines (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    po_id        INTEGER NOT NULL REFERENCES purchase_orders(id) ON DELETE CASCADE,
    product_id   INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    qty          REAL NOT NULL DEFAULT 0,
    received_qty REAL NOT NULL DEFAULT 0,
    unit_cost    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS stock_counts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    number      TEXT NOT NULL UNIQUE,
    location_id INTEGER NOT NULL REFERENCES locations(id),
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    status      TEXT NOT NULL DEFAULT 'draft',
    note        TEXT DEFAULT '',
    user_id     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stock_count_lines (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    count_id    INTEGER NOT NULL REFERENCES stock_counts(id) ON DELETE CASCADE,
    product_id  INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    system_qty  REAL NOT NULL DEFAULT 0,
    counted_qty REAL
);

CREATE TABLE IF NOT EXISTS transfers (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    number      TEXT NOT NULL UNIQUE,
    from_id     INTEGER NOT NULL REFERENCES locations(id),
    to_id       INTEGER NOT NULL REFERENCES locations(id),
    status      TEXT NOT NULL DEFAULT 'draft',
    note        TEXT DEFAULT '',
    user_id     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at  TEXT NOT NULL,
    sent_at     TEXT
);

CREATE TABLE IF NOT EXISTS transfer_lines (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    transfer_id INTEGER NOT NULL REFERENCES transfers(id) ON DELETE CASCADE,
    product_id  INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    qty         REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS shifts (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    number         TEXT NOT NULL UNIQUE,
    user_id        INTEGER NOT NULL REFERENCES users(id),
    location_id    INTEGER NOT NULL REFERENCES locations(id),
    opening_cash   INTEGER NOT NULL DEFAULT 0,
    status         TEXT NOT NULL DEFAULT 'open',
    counted_cash   INTEGER,
    expected_cash  INTEGER,
    difference     INTEGER,
    closing_counts TEXT DEFAULT '{}',
    note           TEXT DEFAULT '',
    opened_at      TEXT NOT NULL,
    closed_at      TEXT
);

CREATE TABLE IF NOT EXISTS loyalty_transactions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    points      INTEGER NOT NULL,
    kind        TEXT NOT NULL,
    sale_id     INTEGER REFERENCES sales(id) ON DELETE SET NULL,
    note        TEXT DEFAULT '',
    user_id     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action     TEXT NOT NULL,
    entity     TEXT DEFAULT '',
    entity_id  TEXT DEFAULT '',
    detail     TEXT DEFAULT '',
    ip         TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_audit_day ON audit_log(created_at);

CREATE TABLE IF NOT EXISTS login_attempts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    login      TEXT NOT NULL,
    ip         TEXT DEFAULT '',
    ok         INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
