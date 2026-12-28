# InsightFlow Performance Optimization Report

This document details the audit, SQL/cache/memory optimizations, index recommendations, and measured benchmark results for deploying **InsightFlow** on **Streamlit Community Cloud** (free tier) and **Neon PostgreSQL** (free tier).

---

## 1. Identified Bottlenecks

1. **Unbounded Raw Data Transfers in Customer Analytics (`src/services/analytics.py`, `src/pages/customer.py`)**
   - `get_cibil_distribution()`, `get_income_distribution()`, and `get_age_distribution()` fetched **283,801 raw rows** (`83,801 + 100,000 + 100,000`) over the network into Pandas DataFrames and serialized all 283,801 points into Plotly JSON.
2. **Multiplicative Joins & Repeated Full Scans in Funnel Analytics**
   - `get_funnel_data()` performed a `ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY event_id)` sort over 300,000 wide `marketing_events` rows plus 8 separate `UNION ALL` scans on `app_events` and `loan_events`.
   - `get_stage_conversion()` and `get_overall_conversion()` joined `users × app_events × loan_events` simultaneously, causing a per-user Cartesian product before aggregation.
3. **Redundant Round-Trips on Dashboard Load**
   - **Executive Overview** issued 12 queries (6 separate scalar KPI queries including 3 scans of `loan_events`, plus an unused `get_roi_by_channel()` call).
   - **Marketing Attribution** issued 3 separate channel queries computing the same channel spend/revenue/acquisition joins.
   - **Experiment Analytics** scanned all 50,000 `experiments` rows 5 separate times.
4. **Unsafe / Non-Inclusive Date Query (`get_daily_user_trend`)**
   - Used f-string SQL interpolation (`WHERE timestamp >= '{start_date}' AND timestamp <= '{end_date}'`), which both prevented parameterization and excluded timestamps after `00:00:00` on `end_date`.
5. **Duplicate Memory Caching in `src/components/charts.py`**
   - Decorating every Plotly figure builder with `@st.cache_data` caused Streamlit to re-hash large DataFrames and store pickled `go.Figure` objects in server RAM on top of `AnalyticsService`'s cached DataFrames.

---

## 2. Changes Made

### SQL & Service Layer (`src/services/analytics.py`)
- **Consolidated Queries (preserving exact formulas and legacy method signatures):**
  - Added `get_executive_kpis()`: fetches all 6 Executive Overview scalar KPIs in **1 round-trip** and **1 scan** of `loan_events`.
  - Added `get_channel_summary()`: computes channel spend, revenue, acquisitions, ROI, and CAC in **1 query** instead of 3.
  - Added `get_experiment_summary()`: computes lift, incremental revenue, Z-score, significance status, and recommendation in **1 scan** of `experiments` instead of 4.
- **SQL-Side Histogram Binning (`WIDTH_BUCKET`):**
  - Added `get_cibil_histogram(nbins=20)`, `get_income_histogram(nbins=25)`, and `get_age_histogram(nbins=15)` to aggregate buckets in PostgreSQL (`<= 60` rows total) while keeping legacy `get_*_distribution()` methods intact for backward compatibility.
- **Funnel Query Rewrites:**
  - Rewrote `get_funnel_data()` to use 3 single-pass aggregations (`marketing_events` user event counts `>= 1, 2, 3`; `app_events GROUP BY event_name`; `loan_events GROUP BY approval_status`).
  - Eliminated the `users × app_events × loan_events` join in `get_stage_conversion()` and `get_overall_conversion()`.
- **Marketing Query Rewrites:**
  - Filtered `loan_events` joins with `WHERE le.approval_status = 'Disbursed'` (utilizing `idx_loan_status`) and slimmed `_get_marketing_events_cte()` to only the 5 required columns.
  - Pre-aggregated `disbursed_users` in `get_campaign_performance()`.
- **Parameterized Date Query:**
  - Rewrote `get_daily_user_trend()` using `sqlalchemy.text()` with bound parameters `:start_date` and `:end_date` and inclusive upper bound `< CAST(:end_date AS date) + INTERVAL '1 day'`.
- **Null / Zero-Division Safety:**
  - Added `NULLIF(..., 0)` and `COALESCE(..., 0)` guards so empty tables return clean zero/empty results without `ZeroDivisionError` or `int(None)` failures.

### Caching & Memory (`src/services/analytics.py`, `src/components/charts.py`)
- Increased analytical query cache TTL from `600s` to `1800s` (`show_spinner=False`, `max_entries=32` on parameterized trend queries) to minimize Neon cold-start wakeups while preserving instant manual cache invalidation via the top-bar **Refresh** button (`st.cache_data.clear()`).
- Removed redundant `@st.cache_data` decorators from `src/components/charts.py` so Plotly figures are not double-cached in server RAM.
- Added `plot_binned_histogram()` for SQL-binned DataFrames and `_empty_figure()` guards for empty datasets.

### Dashboard Pages (`src/pages/`)
- `src/pages/executive.py`: switched to `get_executive_kpis()` and removed unused `get_roi_by_channel()` call.
- `src/pages/marketing.py`: switched to `get_channel_summary()`.
- `src/pages/customer.py`: switched to `get_cibil_histogram()`, `get_income_histogram()`, and `get_age_histogram()` with `plot_binned_histogram()`.
- `src/pages/experiments.py`: switched to `get_experiment_summary()` + `get_experiment_results()`.
- `src/pages/funnel.py`: added null-safe check on `overall_df`.

---

## 3. PostgreSQL Index Recommendations

Existing 11 indexes in `sql/indexes.sql` were audited. Three additional targeted indexes are provided separately in [`sql/indexes_recommended.sql`](../sql/indexes_recommended.sql) (not applied automatically):

| Index | Definition | Justification |
| :--- | :--- | :--- |
| `idx_app_timestamp_event_user` | `ON app_events (timestamp, event_name, user_id)` | Supports sargable date-range scans in `get_daily_user_trend()` without scanning 674K rows. |
| `idx_app_event_user` | `ON app_events (event_name, user_id)` | Enables Index-Only Scans for Funnel Analytics distinct user counts per `event_name`. |
| `idx_loan_disbursed_cover` | `ON loan_events (user_id) INCLUDE (loan_amount, interest_rate) WHERE approval_status = 'Disbursed'` | Compact partial covering index (~6% of `loan_events`) accelerating disbursed revenue and channel attribution queries. |

*Indexes on `marketing_events(timestamp)` and `loan_events(timestamp)` were intentionally omitted because no dashboard queries filter on those columns, saving Neon free-tier storage.*

---

## 4. Benchmark Results

Measured locally against `data/synthetic/users.csv` (283,801 raw metric values) and audited query counts across all 5 dashboards (live Neon was not connected during this stage):

### Customer Analytics Histogram Optimization (Measured on `data/synthetic/users.csv`)

| Metric | Previous (Raw Rows + `px.histogram`) | Optimized (SQL-Binned + `plot_binned_histogram`) | Reduction |
| :--- | :---: | :---: | :---: |
| Rows transferred (3 charts) | 283,801 | 60 | **-99.98%** |
| DataFrame memory (RAM) | 2,872.15 KB (2.80 MB) | 2.73 KB | **-99.90%** |
| Serialized Plotly JSON payload | 1,562.79 KB (1.53 MB) | 28.55 KB | **-98.17%** |
| Figure build + JSON serialization | 2.858 s | 0.098 s | **29.2x faster** |

### Query Count & Scan Comparison per Dashboard Page Load

| Dashboard | Queries Before | Queries After | Key SQL / Scan Reduction |
| :--- | :---: | :---: | :--- |
| Executive Overview | 12 | 6 | Consolidated 6 scalar KPIs into 1 query; removed unused `get_roi_by_channel()`; single `loan_events` scan. |
| Funnel Analytics | 5 | 5 | Eliminated 300K-row `ROW_NUMBER()` sort and `users × app_events × loan_events` cross-product joins. |
| Marketing Attribution | 5 | 3 | Consolidated 3 channel queries into `get_channel_summary()`; filtered `loan_events` by `'Disbursed'`. |
| Customer Portfolio Analytics | 7 (283,822 rows) | 7 (<= 82 rows) | Moved CIBIL, income, and age histogram binning into PostgreSQL via `WIDTH_BUCKET`. |
| Experiment Analytics | 5 | 2 | Consolidated 4 experiment summary scans into `get_experiment_summary()`. |

---

## 5. Remaining Limitations & Risks

1. **Cold Neon Compute Latency:** After 5 minutes of inactivity, Neon free-tier compute suspends; the very first uncached query after suspension incurs ~1–3s cold-start latency. `pool_pre_ping=True`, `pool_recycle=300`, and `ttl=1800` minimize frequency and recover stale connections cleanly.
2. **Campaign Performance Sort:** `get_campaign_performance()` still partitions `marketing_events` by `user_id` (`ROW_NUMBER()`), though projected columns were reduced from 9 to 5. If needed in the future, `campaign` and `channel` per `user_id` could be joined directly from `users.acquisition_channel` or pre-aggregated.
3. **Live Neon Verification Pending:** All unit tests and memory/payload benchmarks ran against local CSV data and mocked SQLAlchemy connections; live `EXPLAIN ANALYZE` timings against Neon should be checked once `scripts/seed_neon.py --seed` is run.
