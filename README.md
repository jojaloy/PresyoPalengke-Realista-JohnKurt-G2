# PresyoPalengke

Crowdsourced palengke price checker for Cebu City public markets (IT-317 – G2, Project Development 1).
Full-stack Django (templates) + PostgreSQL/Supabase.

**Phase 1 – Account Feature:** registration, login/logout, role-based dashboards (Shopper, Vendor, Admin), user profile.

**Phase 2 – Core Feature: Price Reporting.** Shoppers report the price they saw for a product at a Cebu City market. Reports are saved to PostgreSQL/Supabase and linked to the shopper who made them.

| Role | What they can do with price reports |
|------|--------------------------------------|
| Shopper | Create, view, edit and delete **their own** reports (`/reports/`, `/reports/new/`) |
| Vendor | View all reports (read-only) to compare against their own prices |
| Admin | View all reports, delete any report (moderation); manage markets/products in Django Admin |

Models (`reports/models.py`): `Market`, `Product` (reference data, seeded by migration) and `PriceReport` (`reporter` → User, `product` → Product, `market` → Market).
Validation: price must be ₱0.01–₱10,000; date cannot be in the future or older than 7 days; one report per user, product, market and day; only active markets/products can be chosen.

**Phase 3 – Hardening (no new features).** Server-side validation, role/ownership checks in every view, custom 403/404/500 pages, `.env`-controlled `DEBUG`/`SECRET_KEY`/HTTPS settings, safe database saves (`transaction.atomic()`, unique/check constraints, `on_delete` rules) and automated tests.

## Setup
```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # then fill in SECRET_KEY and your DB credentials (never commit .env)
python manage.py migrate
python manage.py createsuperuser   # creates an Admin
python manage.py seed_demo         # optional: test accounts (admin_test / vendor_test / shopper_test) + sample reports
python manage.py runserver
```
Open http://127.0.0.1:8000/

## Roles
| Role | How created | Dashboard |
|------|-------------|-----------|
| Shopper | Register form | `/dashboard/shopper/` |
| Vendor | Register form | `/dashboard/vendor/` |
| Admin | `createsuperuser` | `/dashboard/admin/` |

Users can change their own password from the Profile page (`/password/change/`).

Opening another role's dashboard URL returns 403; logged-out users are redirected to login.

## Tests
```bash
python manage.py test                 # everything: accounts, reports and project-wide hardening tests
python manage.py test reports         # core feature (Price Reporting) only
python manage.py test accounts        # Standard Features (register, login/logout, dashboards, profile)
python manage.py test -v 2            # list every test as it runs
```
Tests run on an in-memory SQLite database automatically (see config/settings.py), so they never touch the Supabase database.

| Test file | What it covers |
|-----------|----------------|
| `reports/tests.py` | Core feature CRUD, validation, roles, ownership, model constraints |
| `reports/test_hardening.py` | Login required, blocked access to another user's report by ID, invalid input, 404/405 handling, duplicate-submit race, HTML escaping, query counts |
| `accounts/tests.py`, `accounts/test_hardening.py` | Registration, login/logout, role dashboards, profile, safe `?next=` redirects, upload checks |
| `config/test_project_hardening.py` | Custom 400/403/404/500 pages, CSRF enforcement, no `safe` filter in templates, every POST form has `{% csrf_token %}`, `.env`/`SECRET_KEY`/`DEBUG` rules, `seed_demo` safety |

## Security and error pages
* `.env` holds all secrets and switches (`SECRET_KEY`, `DEBUG`, DB credentials, `USE_HTTPS`); it is git-ignored. `DEBUG` is **off** unless `.env` sets `DEBUG=True`, and with `DEBUG=False` the app refuses to start without a real `SECRET_KEY`.
* To see the custom 404/500 pages locally, set `DEBUG=False` in `.env`, run `python manage.py runserver --insecure` (so the CSS still loads) and open a bad address such as `/no/such/page/`.
* Deployment: set `USE_HTTPS=True` (secure cookies, HTTPS redirect, HSTS) and check with `python manage.py check --deploy`.
* `python manage.py seed_demo` creates demo accounts with a known password, so it only runs when `DEBUG=True`.

## Branching
`main` (stable, no direct commits) ← `develop` (integration) ← work branches created from `develop` and merged through Pull Requests:
`feature/<name>` (PD2), `fix/<issue>` (bug fixes), `hardening/<area>` (PD3 hardening) and `test/<area>` (tests). Merged branches are not deleted.

## Forgot password

Login page -> "Forgot your password?" (`/password/forgot/`). The user enters their email; if an active account has it, a one-hour, single-use reset link is emailed (Django's built-in token system; the page never reveals whether an email is registered). Tests: `python manage.py test accounts.test_password_reset`.

Email delivery uses Django's console backend, so the message (with the reset link) is printed to the server log. Render's free tier blocks SMTP, so real email delivery is listed as future work.

## Deployment

**Live site:** https://YOUR-APP.onrender.com
**Repository:** https://github.com/jojaloy/PresyoPalengke-Realista-JohnKurt-G2
**Hosting:** Render (gunicorn + WhiteNoise) · **Database:** Supabase PostgreSQL (Session pooler)

### Test accounts (test passwords only)
| Role | Username | Password |
|------|----------|----------|
| Admin | admin_test | FILL-IN-TEST-PASSWORD |
| Vendor | vendor_test | FILL-IN-TEST-PASSWORD |
| Shopper | shopper_test | FILL-IN-TEST-PASSWORD |

### Deployment steps
1. Created a Supabase project and copied the **Session pooler** connection details (Render's free tier is IPv4-only).
2. Pointed a local `.env` at Supabase and ran `python manage.py migrate` and `python manage.py seed_demo` (creates the test accounts and sample reports).
3. Added `gunicorn`, `whitenoise`, the WhiteNoise settings and `build.sh` (branch `deploy/production-settings`).
4. Merged `deploy/production-settings` -> `develop` -> `main` through Pull Requests.
5. Created a Render Web Service from `main`: Build Command `./build.sh`, Start Command `gunicorn config.wsgi:application`.
6. Set Render environment variables: `SECRET_KEY`, `DEBUG=False`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `USE_HTTPS=True`, `BEHIND_PROXY=True`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DB_SSLMODE=require`, `PYTHON_VERSION`, `PYTHONUNBUFFERED=1`.
7. Opened the site in a private window and verified HTTPS, CSS, the custom 404 page and login for every role.

### SQLite fallback (local only)
If Supabase cannot be reached, set `ALLOW_SQLITE_FALLBACK=True` (with `DEBUG=True`) in `.env` and the app uses a local `db.sqlite3`. The app refuses this setting when `DEBUG=False`, so the deployed site always uses hosted PostgreSQL.
