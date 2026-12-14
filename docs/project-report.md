# GreenLeaf Grocers — Short Project Report

## Project summary

GreenLeaf Grocers is a local Flask application for product inventory, cashier billing, and sales analytics. It uses SQLite for persistence and Bootstrap for responsive pages. Product and sales analysis is calculated with pandas; Matplotlib generates report charts; ReportLab creates printable PDF bills.

## Design

- Users have `admin` or `cashier` roles. Public registration offers separate admin and cashier options with no account-count limit. Two Admin login sessions may be active at once; cashier logins are not limited. Admins can manage products, billing, reports, and team access; cashiers can only access billing.
- A database-backed session registry reserves Admin login slots atomically and expires idle sessions after 30 minutes. Logout and account deletion revoke sessions immediately.
- Existing user tables receive additive profile columns and an `is_active` flag. The migration creates the session registry, removes obsolete registered-Admin-limit triggers, and preserves existing accounts, credentials, products, and sales.
- Team Access prevents self-deletion and deletion of the last active Admin. Accounts with sales are deactivated instead of removed so bill and report history remains joined to the original user.
- Products keep an active/archive flag. Sale items retain their sold unit price, and foreign keys prevent the deletion of referenced history.
- A bill, its item rows, the discount amount, final payable amount, and stock deductions are written in one SQLite transaction.
- Reports use the stored final sale amount. Product/category revenue is distributed in proportion to item gross amounts so category totals include bill discounts.
- The suppliers table exists as requested but is not connected to products and has no management screen.

## Challenges and decisions

- Ensuring a multi-item bill and stock reductions cannot partially save required an immediate SQLite transaction and stock validation before inserts.
- Limiting simultaneous Admin logins across concurrent requests requires reserving session rows inside an immediate SQLite transaction rather than counting registered accounts or relying on browser cookies alone.
- Discounted revenue cannot be assigned to each product without a line-level discount model. The report therefore allocates the bill discount proportionally across its items for product/category analysis, while the authoritative bill totals remain the stored final amounts.
- The brief does not define a stock-turnover formula or period. That KPI is intentionally deferred; no formula has been invented.
- The two-day schedule is an intensive prototype target. Correctness and complete tests take priority if more time is required.

## Learning outcomes

The project demonstrates Flask routing and role checks, role-specific public registration, concurrent Admin-session limits, safe account deactivation, password hashing, relational database constraints, transaction handling, input validation, CSV processing, pandas aggregation, chart generation, PDF output, and isolated automated tests.

