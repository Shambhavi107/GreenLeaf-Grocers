# GreenLeaf Grocers — Test Report

## Test command

```bash
PYTHONDONTWRITEBYTECODE=1 MPLCONFIGDIR=/tmp/greenleaf-mpl-config \
  /Users/aera/.venvs/greenleaf-py314-clean/bin/python \
  -m unittest discover -s tests -p 'test_app.py' -v
```

## Coverage

The automated suite uses temporary SQLite databases and covers unlimited Admin and Cashier registration, the two-active-Admin-session limit, concurrent login reservation, logout slot release, idle-session expiry, cashier login behavior, login-page role cards, role permissions, Team Access account deletion, session revocation, last-Admin and self-deletion safeguards, preserving sales and report history, duplicate username/email handling, password validation and hashing, CSRF protection, production secret/debug configuration, legacy database migration, product validation, editing and archive/restore, product search/filtering, CSV import, multi-item billing, discount bounds and totals, stock deduction and rollback, PDF receipt output, report date validation and CSV output, revenue/quantity chart switching, daily/monthly totals and bill counts, top-10 product ranking, category share and KPI calculations, low-stock/expiry reporting including the 15-day boundary, 30-day slow-mover ranking, and seeded dataset counts/date span.

## Latest verified result

**65 tests passed** in 15.835 seconds. All tests use temporary SQLite databases, not the existing application database.

## Database counts (verified separately from tests)

The local application database was inspected read-only on **2026-12-07**. It contained **3 users, 61 products, 602 sales, and 1,545 sale items**. These are observed current counts, not seeded-data targets; the audit and test runs did not modify this database.

The sample-data generator's historical sample is **60 products and 600 sales**. That is a generator output for a fresh database and is not the current local database count. Automated tests use temporary databases and do not change the local application database.

## Browser checks

The Dashboard, Products, Billing, Reports, Login, and Registration screenshots in `docs/screenshots/` use a separate synthetic-data app instance. No real passwords or production database records are included.

The updated login page was also checked in a temporary local app instance using a temporary SQLite database. At 1280px wide, the Admin and Cashier cards rendered side by side; at 390px wide, they stacked without horizontal overflow. The preview did not use the existing application database.

