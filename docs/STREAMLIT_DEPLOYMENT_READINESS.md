# Streamlit Community Cloud Deployment Readiness Guide

This guide summarizes the runtime environment, dependency cleanup, asset checks, secrets configuration, and deployment steps for **InsightFlow** on **Streamlit Community Cloud** with **Neon PostgreSQL**.

---

## 1. Python Version & Runtime Entry Point

- **Python version:** `3.12` (configured in [`.python-version`](../.python-version); select Python **3.12** in Streamlit Community Cloud **Advanced settings**).
- **Entry point:** [`app.py`](../app.py)
- **Streamlit runtime config:** [`.streamlit/config.toml`](../.streamlit/config.toml)
  - `server.headless = true`
  - `client.showErrorDetails = "none"` (prevents raw Python stack traces from rendering to public visitors)
  - `browser.gatherUsageStats = false`

---

## 2. Dependencies

### Runtime Dependencies ([`requirements.txt`](../requirements.txt) — 7 direct packages)
- `streamlit>=1.59.0,<2.0.0`
- `pandas>=3.0.0,<4.0.0`
- `numpy>=2.5.0,<3.0.0`
- `plotly>=6.0.0,<7.0.0`
- `SQLAlchemy>=2.0.30,<2.1.0`
- `psycopg2-binary>=2.9.9,<3.0.0`
- `python-dotenv>=1.0.0,<2.0.0`

### Development & Data Generation Dependencies ([`requirements-dev.txt`](../requirements-dev.txt))
Inherits `requirements.txt` and adds:
- `pytest>=9.0.0,<10.0.0` (unit & integration test suite)
- `pydantic>=2.10.0,<3.0.0` (synthetic data config validation)
- `PyYAML>=6.0.0,<7.0.0` (`config/settings.yaml` loader)
- `Faker>=40.0.0,<41.0.0` (synthetic data/testing dependency)

---

## 3. Required Secrets & Configuration Priority

[`config.py`](../config.py) resolves database configuration in strict order:
1. **Streamlit Secrets (`DATABASE_URL`)** — used on Streamlit Community Cloud (or local `.streamlit/secrets.toml`).
2. **Environment Variable (`DATABASE_URL`)** — fallback for container/CLI deployments.
3. **Local `.env` PostgreSQL variables** — `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`.

In **Streamlit Community Cloud → App Settings → Secrets**, configure your **Neon pooled** connection string:

```toml
DATABASE_URL = "postgresql://<USER>:<URL_ENCODED_PASSWORD>@<ENDPOINT>-pooler.<REGION>.aws.neon.tech/<DB_NAME>?sslmode=require"
```

- Both `.env` and `.streamlit/secrets.toml` are ignored by [`.gitignore`](../.gitignore).
- Never commit real credentials or connection strings.

---

## 4. Required Static Assets

All dashboard assets are tracked in Git with lowercase filenames and resolved safely via `config.BASE_DIR`:
- `assets/logo.png` (favicon & sidebar brand logo)
- `assets/styles.css` (global Linear/Stripe-inspired theme)
- `assets/india_map.png` (Executive Overview geographic map)

Missing optional assets fall back gracefully without crashing the application.

---

## 5. Local Startup Instructions

1. Activate your virtual environment and install dependencies:
   ```powershell
   .\venv\Scripts\python.exe -m pip install -r requirements-dev.txt
   ```
2. Ensure `.env` (for local PostgreSQL) or untracked `.streamlit/secrets.toml` (for Neon) is configured.
3. Start the application:
   ```powershell
   .\venv\Scripts\python.exe -m streamlit run app.py
   ```
4. Run the automated test suite:
   ```powershell
   .\venv\Scripts\python.exe -m pytest -v
   ```

---

## 6. Cloud Deployment Prerequisites

Before clicking **Deploy** on Streamlit Community Cloud:
1. **Neon database populated:** Provision Neon, run `scripts/seed_neon.py --seed` using `NEON_DIRECT_URL`, and verify with `--validate`.
2. **GitHub repository synced:** Commit and push the hardened configuration, database integration, optimizations, and minimal `requirements.txt`.
3. **Streamlit Cloud settings:**
   - Repository: `mohithkrishnaa/InsightFlow-Growth-Analytics` (`https://github.com/mohithkrishnaa/InsightFlow-Growth-Analytics`), Branch: `main`, Main file path: `app.py`
   - Advanced settings → Python version: `3.12`
   - Secrets → `DATABASE_URL` set to the Neon `-pooler` URL with `?sslmode=require`.

---

## 7. Known Limitations

- **Neon Free-Tier Auto-Suspend:** Compute sleeps after 5 minutes of inactivity; the first uncached request after sleep takes ~1–3s to wake up (`pool_pre_ping=True` and `pool_recycle=300` handle reconnection automatically).
- **Neon Storage Cap (0.5 GB):** Total synthetic dataset is `125.46 MB` raw (`1,267,304` rows) plus 11 B-tree indexes. Monitor storage before applying optional indexes in `sql/indexes_recommended.sql`.
- **Streamlit Cloud RAM (~1 GB):** Mitigated by PostgreSQL-side `WIDTH_BUCKET` binning in Customer Analytics (`<= 60` histogram rows instead of `283,801`) and removing duplicate Plotly `Figure` caching.
- **Unimplemented Navigation Links:** Sidebar items `Revenue & Loans` and `Settings` intentionally route to informational placeholder views (`render_mock_page`) in `app.py`.
