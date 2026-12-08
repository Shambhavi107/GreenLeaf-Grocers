# GreenLeaf Grocers

A beginner-friendly inventory and sales management prototype built with Flask, SQLite, Bootstrap, pandas, Matplotlib, and ReportLab.

## UI screenshots

Current premium dark-theme screenshots are saved in `docs/screenshots/`: [Dashboard](docs/screenshots/dashboard.png), [Products](docs/screenshots/products.png), [Billing](docs/screenshots/billing.png), [Reports](docs/screenshots/reports.png), [Login](docs/screenshots/login.png), and [Registration](docs/screenshots/registration.png). They use synthetic demonstration data and contain no real passwords.

## What it includes

- Public account registration creates cashier accounts only. Admins can manage team access, products, billing, and reports; cashiers can only bill.
- Product search, stock/reorder tracking, archive/restore, and CSV import.
- Multi-product bills with validated bill-level percentage discounts, stock checks, atomic stock deduction, and PDF receipts that can also be printed from the browser.
- Date-filtered daily/monthly reports, top products, category sales share, low-stock and 15-day expiry reports, slow-moving candidates, chart switching, and CSV export.
- INR display and no GST/tax.
- The sample-data generator writes to the application's configured database; automated tests use separate temporary databases.

Stock turnover is intentionally not implemented until its formula and period are approved. The reports page marks it as deferred.

## Requirements

- Python 3.10 or later
- `pip`

## Setup

### Fresh installation with a new database

Use these steps only when creating a new local database. If `instance/greenleaf.sqlite` already contains project data, do not use this sequence; see “Using an existing project database” below.

From the project directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
flask --app run.py init-db
flask --app run.py create-user --username admin --role admin
flask --app run.py create-user --username cashier --role cashier
python -m scripts.seed_data
python run.py
```

The user-creation command securely prompts for each password and stores only a password hash. To keep login sessions valid across server restarts, set a private `FLASK_SECRET_KEY` environment variable before launching the app. Do not commit that value.

Open `http://127.0.0.1:5000` in a browser and sign in with one of the accounts you created. If you prefer to add your own inventory instead of demo data, skip the sample-data step and add products through the admin product page.

### Using an existing project database

**Preserve the existing database and accounts. Do not recreate existing accounts or run the sample-data generator against an existing project database.** Activate the existing virtual environment. If dependencies are missing or `requirements.txt` has changed, run `python -m pip install -r requirements.txt` before starting the application.

```bash
source .venv/bin/activate
python run.py
```

`flask --app run.py init-db` applies safe, additive account-profile migrations; it does not reset products, sales, or accounts. Run it only when initialization or that schema update is needed. Existing accounts keep their current credentials. Create only genuinely missing accounts; the CLI can bootstrap the first admin only when the users table is empty. Admins can create or promote admins from the admin-only **Team access** page.

The built-in Flask server is for local development only and binds to `127.0.0.1`. Debug mode is off by default; `FLASK_DEBUG=1` is available only for local development. Do not expose `python run.py` or Flask's built-in server to the internet.

## Production configuration

Production requires a stable, private `FLASK_SECRET_KEY` of at least 32 characters. Generate a key once with `python -c "import secrets; print(secrets.token_hex(32))"` using a trusted local machine or secret manager, store it in the deployment platform's secret store, and keep the same value across restarts and application workers. Do not put the key in source control, screenshots, logs, or a committed `.env` file.

Set `GREENLEAF_ENV=production` and provide `FLASK_SECRET_KEY` before starting the application. The app refuses to start in production mode without the key and keeps Flask debug mode disabled even if `FLASK_DEBUG` is set. Run the application through a production WSGI server, for example `gunicorn --bind 127.0.0.1:8000 run:app`, behind a TLS-terminating reverse proxy; install and configure that server as part of the deployment environment. Do not use the development server as the production server.

Configure request-rate limits for `/login` and `/register` at the trusted reverse proxy or other deployment edge. This prototype does not implement process-local rate limiting; proxy client-address forwarding must be configured so untrusted clients cannot spoof their source address.

The sample generator refuses to run if products or sales already exist. It creates 60 products and 600 sales spread over the prior six months. Use `python -m scripts.seed_data --seed 42` to generate a repeatable alternative dataset in a fresh database.

New users can select **Create an Account** on the login page. Registration requires a full name, unique username and email, and a password of 8–128 characters with at least one letter and one number. Self-registration always creates a cashier account; the form does not accept a role choice.

## Tests

Run from the project directory with the virtual environment active. Matplotlib needs a fresh writable configuration directory in environments where its default configuration causes initialization errors; this command creates one just for the test process and does not set a permanent environment value:

```bash
(
  mpl_config_dir="$(mktemp -d)" || exit
  trap 'rm -rf "$mpl_config_dir"' EXIT
  MPLCONFIGDIR="$mpl_config_dir" PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s tests -v
)
```

Each test creates its own temporary SQLite database; tests do not alter the local application database.

## Database relationships

```mermaid
erDiagram
    USERS ||--o{ SALES : records
    SALES ||--|{ SALE_ITEMS : contains
    PRODUCTS ||--o{ SALE_ITEMS : appears_in
    SUPPLIERS {
        int supplier_id PK
        string name
        string phone
        string email
    }
    USERS {
        int user_id PK
        string full_name
        string username UK
        string email UK
        string password_hash
        string role
    }
    PRODUCTS {
        int product_id PK
        string name
        string category
        decimal unit_price
        int stock_qty
        int reorder_level
        date expiry_date
        boolean is_active
    }
    SALES {
        int sale_id PK
        date sale_date
        time sale_time
        int user_id FK
        decimal discount_amount
        decimal total_amount
    }
    SALE_ITEMS {
        int sale_item_id PK
        int sale_id FK
        int product_id FK
        int quantity
        decimal price
    }
```

The suppliers table is intentionally standalone: supplier-management screens and product-supplier links were not approved.

## Project decisions and limits

- Products with sales history are archived rather than permanently deleted.
- One expiry date is tracked per product.
- Billing uses an inclusive 0–100% bill-level percentage discount. The amount deducted is stored separately; `total_amount` stores the final amount payable.
- The stock-turnover KPI remains deferred pending an approved formula and period.
- Optional forecasting, barcode input, low-stock email, and Docker deployment are not part of this prototype.
- Git setup, GitHub repository creation, and pushing are intentionally not performed. They require separate approval after project completion.
