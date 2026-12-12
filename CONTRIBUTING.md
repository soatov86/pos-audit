# Contributing

## Getting started

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pytest tests -q
```

All 185 tests must pass before you submit a change.

## Project conventions

- **Backend**: Flask + SQLite. Every API endpoint must re-check the user role server-side (`pos/api.py`) — never trust the client.
- **Frontend**: Vanilla JS, no framework. Rendered output is escaped by default; columns returning trusted HTML must be marked `raw: true` (see `tests/test_js_audit.py`).
- **SQL**: parameterized queries only — never string-concatenate user input.
- **Tests**: every bug fix gets a regression test in `tests/`. JS/template checks live in `tests/test_js_audit.py` (static analysis, no Node required).

## Commit messages

Use a short imperative summary, optionally with a scope:

```
fix: escape render output in POS.table()
test: add regression for IDOR in /api/customers
docs: update README with RU/EN versions
```

## Pull requests

1. Fork and create a branch from `main`.
2. Keep changes focused — one fix per PR when possible.
3. Run `pytest tests -q` and `tools/check_integrity.py` locally.
4. Describe what changed and why in the PR description.