# GreenLeaf Grocers — Short Project Report

## Project summary

GreenLeaf Grocers is a local Flask application for product inventory, cashier billing, and sales analytics. It uses SQLite for persistence and Bootstrap for responsive pages. Product and sales analysis is calculated with pandas; Matplotlib generates report charts; ReportLab creates printable PDF bills.

## Design

- Users have `admin` or `cashier` roles. Public registration always creates a cashier; an admin-only team page creates or promotes admins. Admins can manage products, billing, reports, and team access; cashiers can only access billing.
- Existing user tables receive additive profile columns and case-insensitive unique indexes. The migration keeps existing accounts and does not rewrite product or sales records.
- Products keep an active/archive flag. Sale items retain their sold unit price, and foreign keys prevent the deletion of referenced history.
- A bill, its item rows, the discount amount, final payable amount, and stock deductions are written in one SQLite transaction.
- Reports use the stored final sale amount. Product/category revenue is distributed in proportion to item gross amounts so category totals include bill discounts.
- The suppliers table exists as requested but is not connected to products and has no management screen.

## Challenges and decisions

- Ensuring a multi-item bill and stock reductions cannot partially save required an immediate SQLite transaction and stock validation before inserts.
- Discounted revenue cannot be assigned to each product without a line-level discount model. The report therefore allocates the bill discount proportionally across its items for product/category analysis, while the authoritative bill totals remain the stored final amounts.
- The brief does not define a stock-turnover formula or period. That KPI is intentionally deferred; no formula has been invented.
- The two-day schedule is an intensive prototype target. Correctness and complete tests take priority if more time is required.

## Learning outcomes

The project demonstrates Flask routing and role checks, cashier-only self-registration, administrator-controlled role assignment, password hashing, relational database constraints, transaction handling, input validation, CSV processing, pandas aggregation, chart generation, PDF output, and isolated automated tests.

