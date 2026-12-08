# GreenLeaf Grocers — Test Report

## Test command

```bash
(
  mpl_config_dir="$(mktemp -d)" || exit
  trap 'rm -rf "$mpl_config_dir"' EXIT
  MPLCONFIGDIR="$mpl_config_dir" PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s tests -v
)
```

## Coverage

The automated suite uses a temporary SQLite database and covers login, role permissions, cashier-only registration, duplicate username/email handling, password validation and hashing, CSRF protection on state-changing routes (including form tokens and request headers), production secret/debug configuration, admin account creation/promotion, legacy database migration, product validation, editing and archive/restore, product search/filtering, CSV import, multi-item billing, discount bounds and totals, stock deduction and rollback, PDF receipt output, report date validation and CSV output, revenue/quantity chart switching, daily/monthly totals and bill counts, top-10 product ranking, category share and KPI calculations, low-stock/expiry reporting including the 15-day boundary, 30-day slow-mover ranking, and seeded dataset counts/date span.

## Latest verified result

**Passed: 48 tests; failed: 0; errors: 0** using Python 3.14.2. Twenty Python files compiled successfully, and `pip check` reported no broken requirements.

## Database counts (verified separately from tests)

The local application database was inspected read-only on **2026-12-07**. It contained **3 users, 61 products, 602 sales, and 1,545 sale items**. These are observed current counts, not seeded-data targets; the audit and test runs did not modify this database.

The sample-data generator's historical sample is **60 products and 600 sales**. That is a generator output for a fresh database and is not the current local database count. Automated tests use temporary databases and do not change the local application database.

## Browser checks

The Dashboard, Products, Billing, Reports, Login, and Registration screenshots in `docs/screenshots/` use a separate synthetic-data app instance. No real passwords or production database records are included.

