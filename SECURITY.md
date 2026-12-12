# Security Policy

## Supported Versions

| Version | Supported |
|---------|-----------|
| 1.0.x   | ✅        |

## Reporting a Vulnerability

If you discover a security vulnerability in this project, please report it privately:

1. **Do not** open a public GitHub issue.
2. Email the maintainer directly (see the GitHub profile) with:
   - A description of the vulnerability
   - Steps to reproduce (proof of concept if possible)
   - Potential impact

You will receive an acknowledgement within 72 hours. Confirmed vulnerabilities will be fixed in the next release, and you will be credited (unless you prefer anonymity).

## Scope

This repository contains a demo POS system used for security-audit study. The demo credentials (`admin/admin123` etc.) are intentional and documented — they are **not** a vulnerability.

Areas previously audited (for reference when reporting):

- XSS (escape-by-default rendering in `POS.table()` / `POS.toast()`)
- IDOR / access control (server-side role checks in `pos/api.py`)
- CSRF protection
- SQL injection (parameterized queries)