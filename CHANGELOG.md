# Changelog

All notable changes to this project are documented in this file.

## [1.0.0] - 2026-12-12

Initial public release: POS system + completed security audit.

### Security fixes

- **XSS (critical)**: `POS.table()` now escapes rendered output by default; columns returning trusted HTML must opt in with `raw: true`. `POS.toast()` escapes text by default (`{html: ...}` opt-in). Applied across 18 templates.
- **IDOR / access control**: server-side role re-checks on all API endpoints; customer/seller identifiers taken only from the authorized scope.
- **Payment flow**: removed spoofable `payKind` parameter from `openPayment` / `payAndClose`.
- **Export**: `res.ok` check added in `rep_stock` / `rep_products` (403 responses no longer saved as CSV).
- **Listener leak**: guard against duplicate `panel-reload` bindings in `panels.js`.

### Code cleanup

- Removed dead code: `left` variable (`pos.js`), `dataset.rid` (`panels.js`).
- Removed unused `probe.js` and stale `browser_check/` directory (37 files).
- Documented intentional limits: scanner regex `{6,}`, empty `SAFE_WORDS`.

### Tests

- Added `tests/test_js_audit.py` — 7 static-analysis tests for JS/template safety (no Node required).
- Full suite: **185 tests passing** (auth, sales, catalog, inventory, regressions, security, UI, seed integrity).

### Documentation

- README in English, Russian and Uzbek.
- LICENSE (MIT), SECURITY.md, CONTRIBUTING.md, CHANGELOG.md.
- GitHub Actions CI: pytest + integrity check on every push.