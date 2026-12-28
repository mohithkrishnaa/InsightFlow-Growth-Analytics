# InsightFlow Final Pre-Deployment QA & Validation Report

**Date:** 2026-12-28  
**Project Directory:** `E:\College\InsightFlow`  
**Target Stack:** Python 3.12 · Streamlit Community Cloud · Neon PostgreSQL · GitHub  
**Overall QA Verdict:** **CONDITIONAL PASS (Code & Local QA: `PASS` | Live Neon Verification: `BLOCKED` pending Neon provisioning & secrets)**

---

## A. Test Summary

| Test Category | Scope & Method | Result | Status |
| :--- | :--- | :--- | :---: |
| **Full `pytest` Suite** | `.\venv\Scripts\python.exe -m pytest -v` across 11 test modules (unit, config, DB, analytics, seeder, data generation, integration, dashboards) | **118 passed, 0 failed, 0 skipped, 0 warnings** (8.73s) | **PASS** |
| **Unit Tests — Database & Config** | `tests/test_database.py` (18 tests: local Postgres, Neon SSL/URL normalization, `st.secrets` priority, special password chars, invalid URLs, pooling/timeout kwargs, `@st.cache_resource` caching, `test_connection`, error sanitization) | **18 passed** (mocked engine / `st.secrets`) | **PASS** |
| **Unit Tests — Analytics Service** | `tests/test_analytics.py` (33 tests: all KPI, funnel, marketing, customer, histogram, experiment queries, SQL parameterization, injection rejection, caching, empty datasets, DB failure propagation) | **33 passed** (mocked `read_sql` / engine) | **PASS** |
| **Unit Tests — Neon Seeder** | `tests/test_seed_neon.py` (10 tests: CSV discovery, FK order, missing/mismatched CSVs, empty-DB check, non-empty safety block, dry-run, row/PK/FK/null validation, rollback, secret masking) | **10 passed** (temp CSVs / mocked `raw_connection`) | **PASS** |
| **Data Generation & Pipeline E2E** | `test_demographics`, `test_finance`, `test_geography`, `test_profile`, `test_validators`, `test_journey_simulator`, `test_experiments_generator`, `test_integration` | **41 passed** (real pipeline on temp dirs) | **PASS** |
| **Dashboard `AppTest` Suite** | `tests/test_dashboards.py` (16 tests via `streamlit.testing.v1.AppTest`: all 5 dashboards rendering, date-range filter, light theme, notification/refresh controls, empty DataFrames, sanitized DB error banners) | **16 passed** (mocked `AnalyticsService` / DB failure) | **PASS** |
| **Clean Env Installation & Imports** | Fresh temporary Python `3.12.10` venv + `pip install -r requirements.txt` (40 resolved packages; all runtime & page module imports verified) | `ALL_IMPORTS_OK`; `AppTest` starts without local Postgres | **PASS** |
| **Security & `.gitignore` Checks** | `git ls-files` secret scan (83 tracked files), `git check-ignore` on `.env`, `.env.*`, `.streamlit/secrets.toml`, plus Git history audit | Working tree clean of real secrets; `.env` & `secrets.toml` ignored; legacy commit `ebb3224` noted | **PASS** *(with action)* |
| **Live Neon End-to-End Integration** | Live connection, schema apply, 1.27M-row load, `EXPLAIN ANALYZE`, live dashboard render | Not run (`DATABASE_URL` / `NEON_DIRECT_URL` / `.streamlit/secrets.toml` not configured) | **BLOCKED** |

---

## B. Database Status

| Check | Details | Status |
| :--- | :--- | :---: |
| **Live Neon Connection** | `config.resolve_database_config()` resolved `local_env` (`IS_LOCAL_HOST=True`); no `NEON_DIRECT_URL`, `DATABASE_URL`, or `.streamlit/secrets.toml` is configured yet | **BLOCKED** |
| **Schema (`sql/schema.sql`)** | Verified 5 relational tables (`users`, `marketing_events`, `app_events`, `loan_events`, `experiments`), PKs, 4 FKs to `users(user_id)`, and `CHECK` constraints (`age >= 18`, `chk_credit_profile`) compatible with CSVs | **PASS** *(static audit)* |
| **Indexes (`sql/indexes.sql`)** | 11 standard B-tree indexes verified compatible with Neon PostgreSQL; 3 optional covering/range indexes documented in `sql/indexes_recommended.sql` (not auto-applied) | **PASS** *(static audit)* |
| **Source Synthetic CSVs** | `users.csv` (100,000), `marketing_events.csv` (300,000), `app_events.csv` (674,009), `loan_events.csv` (143,295), `experiments.csv` (50,000) = **1,267,304 rows (125.46 MB)** verified via `--dry-run` | **PASS** |
| **Neon Target Seeded / Row Counts** | Live Neon tables, PK/FK constraints, indexes, and row counts not yet verified against a live Neon instance | **BLOCKED** |

---

## C. Dashboard Status

All five dashboards were verified using `streamlit.testing.v1.AppTest` (`tests/test_dashboards.py`) under mocked `AnalyticsService` responses, empty DataFrames, and simulated DB failures. Live Neon end-to-end rendering remains **NOT TESTED** until Neon is provisioned and seeded.

| Dashboard | Route (`?page=...`) | Mocked `AppTest` Render | Empty Data | Sanitized DB Error | Live Neon Render |
| :--- | :--- | :---: | :---: | :---: | :---: |
| 1. Executive Overview | `Executive Overview` | **PASS** | **PASS** | **PASS** | **NOT TESTED** |
| 2. Funnel Analytics | `Funnel Analytics` | **PASS** | **PASS** | **PASS** | **NOT TESTED** |
| 3. Marketing Attribution | `Marketing Attribution` | **PASS** | **PASS** | **PASS** | **NOT TESTED** |
| 4. Customer Portfolio Analytics | `Customer Analytics` | **PASS** | **PASS** | **PASS** | **NOT TESTED** |
| 5. Experiment Analytics | `Experiment Analytics` / `A/B Testing` | **PASS** | **PASS** | **PASS** | **NOT TESTED** |

*Additional UI controls verified in `AppTest`:* Date Range selectbox (`Jul 06 - Jul 12, 2026`), Light theme (`?theme=light`), Notification toggle (`btn_notify`), and Cache Refresh (`btn_refresh`).  
*Note on unimplemented/unused routes:* Sidebar items `Revenue & Loans` and `Settings` intentionally render placeholder pages via `render_mock_page()`; `src/pages/about.py` and `dashboard/app.py` are unused stubs.

---

## D. Analytics Correctness & Performance Verification

Verified business formulas and Stage 4 optimizations directly against the 1,267,304 synthetic CSV rows and `src/services/analytics.py`:

| Metric / Area | Verification Outcome | Status |
| :--- | :--- | :---: |
| **Executive KPIs** | `get_executive_kpis()` consolidates 6 scalar KPIs into 1 query & 1 `loan_events` scan with identical formulas and `NULLIF(..., 0)` / `COALESCE` guards | **PASS** |
| **Funnel & Stage Conversion** | `COUNT(*) FILTER (WHERE evt_cnt >= 1,2,3)` produced `[100000, 100000, 100000]`, matching `ROW_NUMBER() = 1,2,3` on all 300K `marketing_events` rows; `users × app_events × loan_events` cross-product joins eliminated | **PASS** |
| **Marketing Attribution (ROI / CAC / Campaigns)** | Revenue formula `loan_amount * 0.02 + loan_amount * (interest_rate / 100.0)` on `Disbursed` loans preserved (`spend=2,246,485.47`, `rev=862,220,061.50`, `disbursed_users=30,945`); `get_channel_summary()` cuts 3 channel queries to 1 | **PASS** |
| **Customer Histograms (CIBIL / Income / Age)** | PostgreSQL `WIDTH_BUCKET` reduces transfer from `283,801` raw rows (`2,872.15 KB` RAM, `1,562.79 KB` Plotly JSON) to `60` binned rows (`2.73 KB` RAM, `28.55 KB` JSON) | **PASS** |
| **Experiment Z-Score, Lift & Revenue** | Pooled-proportion Z-test (`|Z| >= 1.96`) and lift parity verified on `experiments.csv` (50K rows): unrounded vs rounded mean lift both `8.31%` (`Homepage CTA`: `Z=0.0`, `Interest Rate Card`: `7.47`, `KYC Flow`: `13.26`, `Loan Offer Banner`: `11.23`, `Referral Banner`: `9.72`) | **PASS** |
| **Daily User Trend (`get_daily_user_trend`)** | Parameterized via `sqlalchemy.text()` (`:start_date`, `:end_date`); inclusive `< end_date + 1 day` fixed a pre-existing bug where `<= '2026-06-30'` returned only **6** days instead of **7** | **PASS** |
| **Live `EXPLAIN ANALYZE` Plans on Neon** | Cannot be measured until Neon is provisioned and seeded | **BLOCKED** |

*Stage 6 fix applied during QA:* Updated `src/components/charts.py` (`plot_user_trend`) to parse dates with `format="ISO8601"` before string fallback, eliminating 5 `pandas` `UserWarning`s when `executive.py` passes pre-formatted labels like `"Jul 13"`.

---

## E. Security Status

| Check | Finding | Status |
| :--- | :--- | :---: |
| **Tracked Working Tree Scan** | All 83 tracked files scanned; zero live passwords, API keys, or private keys present | **PASS** |
| **`.env.example` Template** | Placeholder password only (`your_database_password_here`); safe Neon & local documentation | **PASS** |
| **`.gitignore` Coverage** | Excludes `.env`, `.env.*` (with `!.env.example`), `.streamlit/secrets.toml`, `.pytest_cache/`, `__pycache__/`, `*.pyc`, `*.dump`, `*.sql.gz`, and `venv/` / `.venv/` | **PASS** |
| **Error & Log Sanitization** | `config.py`, `connection.py`, `seed_neon.py`, and all 5 pages mask URLs (`***`) and show sanitized UI errors; `.streamlit/config.toml` sets `client.showErrorDetails = "none"` | **PASS** |
| **SQL Injection Protection** | Dynamic SQL (`get_daily_user_trend`, `get_*_histogram`) uses SQLAlchemy bound parameters (`text(...)`) | **PASS** |
| **Git History Exposure (`ebb3224`)** | Commit `ebb3224` on `origin/main` previously exposed the local PostgreSQL password in `.env.example`. Must be treated as compromised until rotated locally (not rewritten automatically) | **PASS** *(action required: rotate local password)* |

---

## F. Deployment Readiness & Remaining Blockers

- **Python Version:** `.python-version` (`3.12`) — **PASS**
- **Runtime Dependencies:** `requirements.txt` (7 direct packages, 40 total installed cleanly in temp Python 3.12.10 venv) — **PASS**
- **Entry Point & Assets:** `streamlit run app.py`; `assets/logo.png`, `assets/styles.css`, `assets/india_map.png` tracked in Git (lowercase) and resolved via `config.BASE_DIR` — **PASS**
- **Documentation Note:** `docs/NEON_DATABASE_SETUP.md`, `docs/PERFORMANCE_OPTIMIZATION.md`, and `docs/STREAMLIT_DEPLOYMENT_READINESS.md` are up to date; `README.md` still reflects earlier Sprint 3 roadmap text (`PostgreSQL Integration | ⏳ Planned`) and was left unmodified.

### Remaining Deployment Blockers
1. **BLOCKED — Provision & Seed Neon PostgreSQL:** Create the Neon database and run `scripts/seed_neon.py --check`, `--seed`, and `--validate` with `NEON_DIRECT_URL` (`1,267,304` rows).
2. **BLOCKED — Rotate Compromised Local Password:** Rotate the local PostgreSQL password exposed in Git commit `ebb3224` (and ensure Neon uses a unique generated password).
3. **BLOCKED — Commit & Push Staged Architecture to GitHub:** Stage, commit, and push the modified/new files to `origin/main` so Streamlit Community Cloud pulls the updated code.
4. **BLOCKED — Configure Streamlit Community Cloud App & Secrets:** Set Main file `app.py`, Python `3.12`, and `DATABASE_URL` (Neon `-pooler` URL with `?sslmode=require`) in App Settings → Secrets, then verify all 5 dashboards live.
