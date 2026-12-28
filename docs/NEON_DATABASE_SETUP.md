# Neon PostgreSQL Database Setup & Seeding Guide

This guide explains how to provision **Neon PostgreSQL**, bulk-load InsightFlow's synthetic datasets (`1,267,304` rows across 5 tables), create indexes, and validate data integrity.

---

## 1. Create a Neon Project

1. Sign in to the [Neon Console](https://console.neon.tech) and create a new project (for example, `insightflow`).
2. Choose a PostgreSQL version (PostgreSQL 16 or 17) and select a cloud region close to your Streamlit deployment (for example, **US East** for Streamlit Community Cloud).
3. Keep the default database name (`neondb`) or create a dedicated database (`insightflow`).

---

## 2. Obtain Direct and Pooled Connection Strings

Neon provides two connection strings in **Project Dashboard → Connection Details**:

1. **Direct connection string** (recommended for bulk loading with `scripts/seed_neon.py` and DDL):
   ```text
   postgresql://<USER>:<URL_ENCODED_PASSWORD>@<ENDPOINT>.<REGION>.aws.neon.tech/<DB_NAME>?sslmode=require
   ```
2. **Pooled connection string** (host contains `-pooler`; recommended for the live Streamlit application):
   ```text
   postgresql://<USER>:<URL_ENCODED_PASSWORD>@<ENDPOINT>-pooler.<REGION>.aws.neon.tech/<DB_NAME>?sslmode=require
   ```

> **Note:** Never commit either connection string to Git. Both `.env` and `.streamlit/secrets.toml` are excluded by `.gitignore`.

---

## 3. Configure Environment Variables

### For Seeding (Temporary or Local `.env`)

Set `NEON_DIRECT_URL` in your terminal session (or temporarily in your untracked `.env` file):

**PowerShell:**
```powershell
$env:NEON_DIRECT_URL = "postgresql://<USER>:<URL_ENCODED_PASSWORD>@<ENDPOINT>.<REGION>.aws.neon.tech/<DB_NAME>?sslmode=require"
```

**macOS / Linux:**
```bash
export NEON_DIRECT_URL="postgresql://<USER>:<URL_ENCODED_PASSWORD>@<ENDPOINT>.<REGION>.aws.neon.tech/<DB_NAME>?sslmode=require"
```

### For the Deployed Streamlit App

In **Streamlit Community Cloud → App Settings → Secrets**, add the **pooled** connection string:

```toml
DATABASE_URL = "postgresql://<USER>:<URL_ENCODED_PASSWORD>@<ENDPOINT>-pooler.<REGION>.aws.neon.tech/<DB_NAME>?sslmode=require"
```

*(For local PostgreSQL development, keep `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, and `DB_PASSWORD` in `.env` without `DATABASE_URL`.)*

---

## 4. Verify CSV Files & Target Database (`--check` and `--dry-run`)

Run these read-only commands before loading any data:

```powershell
# 1. Inspect planned CSV-to-table mapping, row counts, and FK insertion order (no DB writes)
.\venv\Scripts\python.exe scripts/seed_neon.py --dry-run

# 2. Verify Neon connectivity, CSV headers, and confirm target tables are empty
.\venv\Scripts\python.exe scripts/seed_neon.py --check
```

---

## 5. Run the Bulk Import (`--seed`)

Once `--check` reports `Ready to Seed : YES`, execute the import:

```powershell
.\venv\Scripts\python.exe scripts/seed_neon.py --seed
```

What `--seed` performs in order:
1. Confirms all 5 target tables are absent or empty (refuses to run if any table already has rows).
2. Applies `sql/schema.sql` and verifies tables and constraints (`PRIMARY KEY`, `FOREIGN KEY`, `CHECK`).
3. Streams CSVs via PostgreSQL `COPY FROM STDIN` in FK dependency order:
   `users` → `marketing_events` → `app_events` → `loan_events` → `experiments`.
4. Applies the 11 indexes from `sql/indexes.sql` after bulk loading.
5. Runs `ANALYZE` on all 5 tables.
6. Validates row counts, PK uniqueness, FK integrity, and `NOT NULL` fields.

---

## 6. Validate Imported Data (`--validate`)

To re-verify the database against `data/synthetic/*.csv` at any time without modifying data:

```powershell
.\venv\Scripts\python.exe scripts/seed_neon.py --validate
```

---

## 7. Troubleshooting

| Symptom | Likely Cause | Resolution |
| :--- | :--- | :--- |
| `Refusing to seed: target tables already contain data` | One or more tables already contain rows | Inspect existing row counts; the script refuses destructive overwrites by design. |
| `SSL connection failed` | Missing SSL parameter | Ensure `?sslmode=require` is included in your Neon URL. |
| `Database connection timed out` | Neon compute waking from idle sleep or firewall blocking port `5432` | Retry after a few seconds; verify outbound TCP port `5432` is allowed. |
| `Database storage or compute quota limit reached` | Neon free-tier storage cap (`0.5 GB`) or compute hours exceeded | Remove unused branches/tables in Neon Console or upgrade storage before retrying. |
| `Column mismatch in <file>.csv` | Local CSV header differs from `sql/schema.sql` | Regenerate or verify the synthetic CSV files in `data/synthetic/`. |
