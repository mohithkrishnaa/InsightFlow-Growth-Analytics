"""
Analytics Service Orchestration layer.
Executes parameterized, aggregated PostgreSQL queries via pandas.read_sql
and returns compact DataFrames/scalar values cached across Streamlit reruns.
"""

import pandas as pd
import streamlit as st
from sqlalchemy import text
from src.database.connection import get_engine

CACHE_TTL_SECONDS = 1800


class AnalyticsService:
    """Service class executing warehouse queries and compiling statistics."""

    def __init__(self) -> None:
        """Initializes the analytics service with the global database engine."""
        self.engine = get_engine()

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_executive_kpis(_self) -> pd.DataFrame:
        """
        Retrieves all six Executive Overview scalar KPIs in a single database round-trip,
        scanning loan_events once instead of three times.
        """
        query = """
        WITH loan_stats AS (
            SELECT
                COUNT(*) AS total_loans,
                COUNT(*) FILTER (WHERE approval_status = 'Disbursed') AS disbursed_loans,
                COUNT(*) FILTER (WHERE approval_status IN ('Approved', 'Disbursed')) AS approved_or_disbursed,
                AVG(loan_amount) FILTER (WHERE approval_status IN ('Approved', 'Disbursed')) AS avg_loan_amount
            FROM loan_events
        )
        SELECT
            (SELECT COUNT(*) FROM users) AS total_users,
            (SELECT COUNT(*) FROM marketing_events) AS marketing_events,
            (SELECT COUNT(*) FROM app_events WHERE event_name = 'Loan Apply') AS applications,
            COALESCE(ls.disbursed_loans, 0) AS loans_disbursed,
            COALESCE((ls.approved_or_disbursed::float / NULLIF(ls.total_loans, 0)) * 100.0, 0.0) AS approval_rate,
            COALESCE(ls.avg_loan_amount::float, 0.0) AS avg_loan_amount
        FROM loan_stats ls;
        """
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_total_users(_self) -> int:
        """Retrieves the total count of registered users."""
        query = "SELECT COUNT(*) as count FROM users;"
        df = pd.read_sql(query, _self.engine)
        val = df["count"].iloc[0]
        return int(val) if pd.notnull(val) else 0

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_total_marketing_events(_self) -> int:
        """Retrieves the total count of marketing events."""
        query = "SELECT COUNT(*) as count FROM marketing_events;"
        df = pd.read_sql(query, _self.engine)
        val = df["count"].iloc[0]
        return int(val) if pd.notnull(val) else 0

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_total_applications(_self) -> int:
        """Retrieves the total count of loan applications."""
        query = "SELECT COUNT(*) as count FROM app_events WHERE event_name = 'Loan Apply';"
        df = pd.read_sql(query, _self.engine)
        val = df["count"].iloc[0]
        return int(val) if pd.notnull(val) else 0

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_total_disbursed(_self) -> int:
        """Retrieves the total number of disbursed loans."""
        query = "SELECT COUNT(*) as count FROM loan_events WHERE approval_status = 'Disbursed';"
        df = pd.read_sql(query, _self.engine)
        val = df["count"].iloc[0]
        return int(val) if pd.notnull(val) else 0

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_approval_rate(_self) -> float:
        """Calculates the loan approval rate percentage."""
        query = (
            "SELECT (COUNT(CASE WHEN approval_status IN ('Approved', 'Disbursed') THEN 1 END)::float / "
            "NULLIF(COUNT(*), 0)) * 100 as rate FROM loan_events;"
        )
        df = pd.read_sql(query, _self.engine)
        val = df["rate"].iloc[0]
        return float(val) if pd.notnull(val) else 0.0

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_average_loan_amount(_self) -> float:
        """Calculates the average loan amount for approved/disbursed loans."""
        query = "SELECT AVG(loan_amount) as avg_amt FROM loan_events WHERE approval_status IN ('Approved', 'Disbursed');"
        df = pd.read_sql(query, _self.engine)
        val = df["avg_amt"].iloc[0]
        return float(val) if pd.notnull(val) else 0.0

    def _get_marketing_events_cte(self) -> str:
        """
        Returns a slim CTE projecting only the columns required to derive
        marketing event_type from sequential row number partitioning.
        """
        return """
        normalized_marketing AS (
            SELECT
                event_id,
                user_id,
                campaign,
                channel,
                timestamp,
                CASE
                    WHEN row_num = 1 THEN 'Impression'
                    WHEN row_num = 2 THEN 'Click'
                    WHEN row_num = 3 THEN 'Install'
                END AS event_type
            FROM (
                SELECT
                    event_id,
                    user_id,
                    campaign,
                    channel,
                    timestamp,
                    ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY event_id ASC) AS row_num
                FROM marketing_events
            ) sub
        )
        """

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_funnel_data(_self) -> pd.DataFrame:
        """
        Retrieves user volumes and percentage rates across all 11 funnel stages
        using single-pass aggregations on marketing_events, app_events, and loan_events.
        """
        query = """
        WITH mkt_per_user AS (
            SELECT user_id, COUNT(*) AS evt_cnt
            FROM marketing_events
            GROUP BY user_id
        ),
        mkt_counts AS (
            SELECT
                COUNT(*) FILTER (WHERE evt_cnt >= 1) AS impressions,
                COUNT(*) FILTER (WHERE evt_cnt >= 2) AS clicks,
                COUNT(*) FILTER (WHERE evt_cnt >= 3) AS installs
            FROM mkt_per_user
        ),
        app_counts AS (
            SELECT
                event_name,
                COUNT(DISTINCT user_id) AS unique_users
            FROM app_events
            WHERE event_name IN (
                'App Open', 'Signup', 'OTP Verification',
                'KYC Start', 'KYC Complete', 'Loan Apply'
            )
            GROUP BY event_name
        ),
        loan_counts AS (
            SELECT
                approval_status,
                COUNT(DISTINCT user_id) AS unique_users
            FROM loan_events
            WHERE approval_status IN ('Approved', 'Disbursed')
            GROUP BY approval_status
        ),
        funnel_volumes AS (
            SELECT 1 AS stage_num, 'Marketing Impression' AS stage_name, impressions AS unique_users FROM mkt_counts
            UNION ALL
            SELECT 2, 'Marketing Click', clicks FROM mkt_counts
            UNION ALL
            SELECT 3, 'Marketing Install', installs FROM mkt_counts
            UNION ALL
            SELECT 4, 'App Open', COALESCE((SELECT unique_users FROM app_counts WHERE event_name = 'App Open'), 0)
            UNION ALL
            SELECT 5, 'Signup', COALESCE((SELECT unique_users FROM app_counts WHERE event_name = 'Signup'), 0)
            UNION ALL
            SELECT 6, 'OTP Verification', COALESCE((SELECT unique_users FROM app_counts WHERE event_name = 'OTP Verification'), 0)
            UNION ALL
            SELECT 7, 'KYC Start', COALESCE((SELECT unique_users FROM app_counts WHERE event_name = 'KYC Start'), 0)
            UNION ALL
            SELECT 8, 'KYC Complete', COALESCE((SELECT unique_users FROM app_counts WHERE event_name = 'KYC Complete'), 0)
            UNION ALL
            SELECT 9, 'Loan Apply', COALESCE((SELECT unique_users FROM app_counts WHERE event_name = 'Loan Apply'), 0)
            UNION ALL
            SELECT 10, 'Loan Approved', COALESCE((SELECT unique_users FROM loan_counts WHERE approval_status = 'Approved'), 0)
            UNION ALL
            SELECT 11, 'Loan Disbursed', COALESCE((SELECT unique_users FROM loan_counts WHERE approval_status = 'Disbursed'), 0)
        )
        SELECT
            stage_num,
            stage_name,
            unique_users,
            ROUND(unique_users::numeric / NULLIF(FIRST_VALUE(unique_users) OVER (ORDER BY stage_num), 0) * 100, 2) AS pct_of_tof,
            ROUND(unique_users::numeric / NULLIF(LAG(unique_users, 1, unique_users) OVER (ORDER BY stage_num), 0) * 100, 2) AS pct_of_previous
        FROM funnel_volumes
        ORDER BY stage_num;
        """
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_stage_conversion(_self) -> pd.DataFrame:
        """
        Retrieves step-to-step stage conversion rates using independent single-pass
        aggregations (eliminating multiplicative app_events x loan_events joins).
        """
        query = """
        WITH app_counts AS (
            SELECT
                event_name,
                COUNT(DISTINCT user_id) AS unique_users
            FROM app_events
            WHERE event_name IN (
                'App Open', 'Signup', 'OTP Verification',
                'KYC Start', 'KYC Complete', 'Loan Apply'
            )
            GROUP BY event_name
        ),
        loan_counts AS (
            SELECT
                approval_status,
                COUNT(DISTINCT user_id) AS unique_users
            FROM loan_events
            WHERE approval_status IN ('Approved', 'Disbursed')
            GROUP BY approval_status
        ),
        totals AS (
            SELECT
                COALESCE((SELECT unique_users FROM app_counts WHERE event_name = 'App Open'), 0) AS s1_app_open,
                COALESCE((SELECT unique_users FROM app_counts WHERE event_name = 'Signup'), 0) AS s2_signup,
                COALESCE((SELECT unique_users FROM app_counts WHERE event_name = 'OTP Verification'), 0) AS s3_otp,
                COALESCE((SELECT unique_users FROM app_counts WHERE event_name = 'KYC Start'), 0) AS s4_kyc_start,
                COALESCE((SELECT unique_users FROM app_counts WHERE event_name = 'KYC Complete'), 0) AS s5_kyc_complete,
                COALESCE((SELECT unique_users FROM app_counts WHERE event_name = 'Loan Apply'), 0) AS s6_loan_apply,
                COALESCE((SELECT unique_users FROM loan_counts WHERE approval_status = 'Approved'), 0) AS s7_loan_approve,
                COALESCE((SELECT unique_users FROM loan_counts WHERE approval_status = 'Disbursed'), 0) AS s8_loan_disburse
        )
        SELECT 'App Open -> Signup' AS transition, ROUND((s2_signup::numeric / NULLIF(s1_app_open, 0)) * 100, 2) AS conversion_rate FROM totals
        UNION ALL
        SELECT 'Signup -> OTP Verification', ROUND((s3_otp::numeric / NULLIF(s2_signup, 0)) * 100, 2) FROM totals
        UNION ALL
        SELECT 'OTP Verification -> KYC Start', ROUND((s4_kyc_start::numeric / NULLIF(s3_otp, 0)) * 100, 2) FROM totals
        UNION ALL
        SELECT 'KYC Start -> KYC Complete', ROUND((s5_kyc_complete::numeric / NULLIF(s4_kyc_start, 0)) * 100, 2) FROM totals
        UNION ALL
        SELECT 'KYC Complete -> Loan Apply', ROUND((s6_loan_apply::numeric / NULLIF(s5_kyc_complete, 0)) * 100, 2) FROM totals
        UNION ALL
        SELECT 'Loan Apply -> Loan Approved', ROUND((s7_loan_approve::numeric / NULLIF(s6_loan_apply, 0)) * 100, 2) FROM totals
        UNION ALL
        SELECT 'Loan Approved -> Loan Disbursed', ROUND((s8_loan_disburse::numeric / NULLIF(s7_loan_approve, 0)) * 100, 2) FROM totals;
        """
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_overall_conversion(_self) -> pd.DataFrame:
        """
        Calculates overall funnel conversion rate (App Open to Disbursed)
        without cross-product event joins.
        """
        query = """
        WITH totals AS (
            SELECT
                (SELECT COUNT(DISTINCT user_id) FROM app_events WHERE event_name = 'App Open') AS app_open,
                (SELECT COUNT(DISTINCT user_id) FROM loan_events WHERE approval_status = 'Disbursed') AS disbursed
        )
        SELECT
            app_open,
            disbursed,
            ROUND((disbursed::numeric / NULLIF(app_open, 0)) * 100, 2) AS conversion_rate
        FROM totals;
        """
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_marketing_kpis(_self) -> pd.DataFrame:
        """Retrieves high-level marketing metrics: campaigns, spend, revenue, ROI, and avg CAC."""
        query = """
        WITH spend AS (
            SELECT
                COUNT(DISTINCT campaign) AS total_campaigns,
                COALESCE(SUM(cost), 0) AS total_spend
            FROM marketing_events
        ),
        rev_cac AS (
            SELECT
                COUNT(DISTINCT user_id) AS disbursed_users,
                COALESCE(SUM(loan_amount * 0.02 + loan_amount * (interest_rate / 100.0)), 0) AS total_revenue
            FROM loan_events
            WHERE approval_status = 'Disbursed'
        )
        SELECT
            s.total_campaigns,
            s.total_spend,
            rc.total_revenue,
            COALESCE(ROUND(((rc.total_revenue - s.total_spend) / NULLIF(s.total_spend, 0)) * 100, 2), 0.00) AS overall_roi_pct,
            CASE WHEN rc.disbursed_users > 0 THEN ROUND((s.total_spend / rc.disbursed_users), 2) ELSE 0.00 END AS average_cac
        FROM spend s, rev_cac rc;
        """
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_channel_summary(_self) -> pd.DataFrame:
        """
        Retrieves unified channel-level spend, estimated revenue, acquisitions, ROI,
        and CAC in a single database query.
        """
        query = """
        WITH channel_spend AS (
            SELECT channel, SUM(cost) AS total_spend
            FROM marketing_events
            GROUP BY channel
        ),
        channel_outcomes AS (
            SELECT
                u.acquisition_channel,
                COUNT(DISTINCT le.user_id) AS acquired_customers,
                SUM(le.loan_amount * 0.02 + le.loan_amount * (le.interest_rate / 100.0)) AS total_revenue
            FROM loan_events le
            JOIN users u ON u.user_id = le.user_id
            WHERE le.approval_status = 'Disbursed'
            GROUP BY u.acquisition_channel
        )
        SELECT
            cs.channel AS acquisition_channel,
            cs.total_spend AS marketing_spend,
            ROUND(COALESCE(co.total_revenue, 0), 2) AS estimated_revenue,
            COALESCE(co.acquired_customers, 0) AS acquired_customers,
            COALESCE(
                ROUND(((COALESCE(co.total_revenue, 0) - cs.total_spend) / NULLIF(cs.total_spend, 0)) * 100, 2),
                0.00
            ) AS roi_pct,
            CASE
                WHEN COALESCE(co.acquired_customers, 0) > 0
                THEN ROUND((cs.total_spend / co.acquired_customers), 2)
                ELSE 0.00
            END AS customer_acquisition_cost
        FROM channel_spend cs
        LEFT JOIN channel_outcomes co ON cs.channel = co.acquisition_channel
        ORDER BY cs.total_spend DESC;
        """
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_roi_by_channel(_self) -> pd.DataFrame:
        """Retrieves ROI split by marketing channel."""
        query = """
        WITH channel_spend AS (
            SELECT channel, SUM(cost) AS total_spend FROM marketing_events GROUP BY channel
        ),
        channel_revenue AS (
            SELECT
                u.acquisition_channel,
                SUM(le.loan_amount * 0.02 + le.loan_amount * (le.interest_rate / 100.0)) AS total_revenue
            FROM loan_events le
            JOIN users u ON u.user_id = le.user_id
            WHERE le.approval_status = 'Disbursed'
            GROUP BY u.acquisition_channel
        )
        SELECT
            cs.channel AS acquisition_channel,
            COALESCE(ROUND(((COALESCE(cr.total_revenue, 0) - cs.total_spend) / NULLIF(cs.total_spend, 0)) * 100, 2), 0.00) AS roi_pct
        FROM channel_spend cs
        LEFT JOIN channel_revenue cr ON cs.channel = cr.acquisition_channel
        ORDER BY roi_pct DESC;
        """
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_spend_vs_revenue(_self) -> pd.DataFrame:
        """Retrieves channel-level comparison of marketing spend vs generated revenue."""
        query = """
        WITH channel_spend AS (
            SELECT channel, SUM(cost) AS total_spend FROM marketing_events GROUP BY channel
        ),
        channel_revenue AS (
            SELECT
                u.acquisition_channel,
                SUM(le.loan_amount * 0.02 + le.loan_amount * (le.interest_rate / 100.0)) AS total_revenue
            FROM loan_events le
            JOIN users u ON u.user_id = le.user_id
            WHERE le.approval_status = 'Disbursed'
            GROUP BY u.acquisition_channel
        )
        SELECT
            cs.channel AS acquisition_channel,
            cs.total_spend AS marketing_spend,
            ROUND(COALESCE(cr.total_revenue, 0), 2) AS estimated_revenue
        FROM channel_spend cs
        LEFT JOIN channel_revenue cr ON cs.channel = cr.acquisition_channel
        ORDER BY cs.total_spend DESC;
        """
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_cac_by_channel(_self) -> pd.DataFrame:
        """Retrieves Customer Acquisition Cost (CAC) split by channel."""
        query = """
        WITH channel_spend AS (
            SELECT channel, SUM(cost) AS total_spend FROM marketing_events GROUP BY channel
        ),
        channel_acquisitions AS (
            SELECT
                u.acquisition_channel,
                COUNT(DISTINCT le.user_id) AS acquired_customers
            FROM loan_events le
            JOIN users u ON u.user_id = le.user_id
            WHERE le.approval_status = 'Disbursed'
            GROUP BY u.acquisition_channel
        )
        SELECT
            cs.channel AS acquisition_channel,
            cs.total_spend AS marketing_spend,
            COALESCE(ca.acquired_customers, 0) AS acquired_customers,
            CASE
                WHEN COALESCE(ca.acquired_customers, 0) > 0
                THEN ROUND((cs.total_spend / ca.acquired_customers), 2)
                ELSE 0.00
            END AS customer_acquisition_cost
        FROM channel_spend cs
        LEFT JOIN channel_acquisitions ca ON cs.channel = ca.acquisition_channel
        ORDER BY customer_acquisition_cost ASC;
        """
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_campaign_performance(_self) -> pd.DataFrame:
        """Retrieves metrics grouped by marketing campaign with pre-filtered disbursed users."""
        query = f"""
        WITH {_self._get_marketing_events_cte()},
        user_campaign AS (
            SELECT DISTINCT ON (user_id)
                user_id,
                campaign,
                channel
            FROM normalized_marketing
            WHERE event_type = 'Install'
            ORDER BY user_id, timestamp ASC
        ),
        disbursed_users AS (
            SELECT DISTINCT user_id
            FROM loan_events
            WHERE approval_status = 'Disbursed'
        ),
        campaign_funnel AS (
            SELECT
                uc.campaign,
                uc.channel,
                COUNT(DISTINCT uc.user_id) AS total_installs,
                COUNT(DISTINCT u.user_id) AS signups,
                COUNT(DISTINCT du.user_id) AS disbursements
            FROM user_campaign uc
            JOIN users u ON uc.user_id = u.user_id
            LEFT JOIN disbursed_users du ON u.user_id = du.user_id
            GROUP BY uc.campaign, uc.channel
        ),
        campaign_spend AS (
            SELECT
                campaign,
                channel,
                SUM(cost) AS total_spend
            FROM marketing_events
            GROUP BY campaign, channel
        )
        SELECT
            cf.campaign,
            cf.channel,
            COALESCE(cs.total_spend, 0) AS campaign_spend,
            cf.total_installs,
            cf.signups,
            cf.disbursements,
            CASE WHEN cf.disbursements > 0 THEN ROUND((cs.total_spend / cf.disbursements), 2) ELSE 0.00 END AS cac,
            ROUND((cf.signups::numeric / NULLIF(cf.total_installs, 0)) * 100, 2) AS install_to_signup_rate_pct,
            ROUND((cf.disbursements::numeric / NULLIF(cf.signups, 0)) * 100, 2) AS signup_to_disbursed_rate_pct
        FROM campaign_funnel cf
        LEFT JOIN campaign_spend cs ON cf.campaign = cs.campaign AND cf.channel = cs.channel
        ORDER BY disbursements DESC;
        """
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_customer_kpis(_self) -> pd.DataFrame:
        """Retrieves high-level portfolio KPIs: total customers, avg income, avg CIBIL, active states."""
        query = """
        SELECT
            COUNT(*) AS total_customers,
            AVG(monthly_income) AS avg_income,
            AVG(CASE WHEN has_credit_history = TRUE THEN cibil_score END) AS avg_cibil,
            COUNT(DISTINCT state) AS active_states
        FROM users;
        """
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_cibil_histogram(_self, nbins: int = 20) -> pd.DataFrame:
        """
        Computes CIBIL score histogram buckets in PostgreSQL (returning <= nbins rows
        instead of ~83,800 raw scores).
        """
        query = """
        WITH bounds AS (
            SELECT
                MIN(cibil_score)::numeric AS min_val,
                MAX(cibil_score)::numeric AS max_val,
                COUNT(*) AS cnt
            FROM users
            WHERE has_credit_history = TRUE AND cibil_score IS NOT NULL
        ),
        binned AS (
            SELECT
                LEAST(:nbins, GREATEST(1, WIDTH_BUCKET(u.cibil_score::numeric, b.min_val, b.max_val + 1, :nbins))) AS bin_num,
                b.min_val,
                (b.max_val + 1 - b.min_val) / :nbins AS bin_width
            FROM users u
            CROSS JOIN bounds b
            WHERE b.cnt > 0
              AND u.has_credit_history = TRUE
              AND u.cibil_score IS NOT NULL
        )
        SELECT
            bin_num,
            ROUND(min_val + (bin_num - 1) * bin_width, 1) AS bin_start,
            ROUND(min_val + bin_num * bin_width, 1) AS bin_end,
            ROUND(min_val + (bin_num - 0.5) * bin_width, 1) AS bin_midpoint,
            COUNT(*) AS user_count
        FROM binned
        GROUP BY bin_num, min_val, bin_width
        ORDER BY bin_num;
        """
        return pd.read_sql(text(query), _self.engine, params={"nbins": int(nbins)})

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_income_histogram(_self, nbins: int = 25) -> pd.DataFrame:
        """
        Computes monthly income histogram buckets in PostgreSQL (returning <= nbins rows
        instead of 100,000 raw incomes).
        """
        query = """
        WITH bounds AS (
            SELECT
                MIN(monthly_income)::numeric AS min_val,
                MAX(monthly_income)::numeric AS max_val,
                COUNT(*) AS cnt
            FROM users
            WHERE monthly_income IS NOT NULL
        ),
        binned AS (
            SELECT
                LEAST(:nbins, GREATEST(1, WIDTH_BUCKET(u.monthly_income::numeric, b.min_val, b.max_val + 1, :nbins))) AS bin_num,
                b.min_val,
                (b.max_val + 1 - b.min_val) / :nbins AS bin_width
            FROM users u
            CROSS JOIN bounds b
            WHERE b.cnt > 0
              AND u.monthly_income IS NOT NULL
        )
        SELECT
            bin_num,
            ROUND(min_val + (bin_num - 1) * bin_width, 0) AS bin_start,
            ROUND(min_val + bin_num * bin_width, 0) AS bin_end,
            ROUND(min_val + (bin_num - 0.5) * bin_width, 0) AS bin_midpoint,
            COUNT(*) AS user_count
        FROM binned
        GROUP BY bin_num, min_val, bin_width
        ORDER BY bin_num;
        """
        return pd.read_sql(text(query), _self.engine, params={"nbins": int(nbins)})

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_age_histogram(_self, nbins: int = 15) -> pd.DataFrame:
        """
        Computes user age histogram buckets in PostgreSQL (returning <= nbins rows
        instead of 100,000 raw ages).
        """
        query = """
        WITH bounds AS (
            SELECT
                MIN(age)::numeric AS min_val,
                MAX(age)::numeric AS max_val,
                COUNT(*) AS cnt
            FROM users
            WHERE age IS NOT NULL
        ),
        binned AS (
            SELECT
                LEAST(:nbins, GREATEST(1, WIDTH_BUCKET(u.age::numeric, b.min_val, b.max_val + 1, :nbins))) AS bin_num,
                b.min_val,
                (b.max_val + 1 - b.min_val) / :nbins AS bin_width
            FROM users u
            CROSS JOIN bounds b
            WHERE b.cnt > 0
              AND u.age IS NOT NULL
        )
        SELECT
            bin_num,
            ROUND(min_val + (bin_num - 1) * bin_width, 1) AS bin_start,
            ROUND(min_val + bin_num * bin_width, 1) AS bin_end,
            ROUND(min_val + (bin_num - 0.5) * bin_width, 1) AS bin_midpoint,
            COUNT(*) AS user_count
        FROM binned
        GROUP BY bin_num, min_val, bin_width
        ORDER BY bin_num;
        """
        return pd.read_sql(text(query), _self.engine, params={"nbins": int(nbins)})

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_cibil_distribution(_self) -> pd.DataFrame:
        """Retrieves raw CIBIL scores of users with credit history (legacy compatibility)."""
        query = "SELECT cibil_score FROM users WHERE has_credit_history = TRUE AND cibil_score IS NOT NULL;"
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_income_distribution(_self) -> pd.DataFrame:
        """Retrieves monthly incomes of all users (legacy compatibility)."""
        query = "SELECT monthly_income FROM users WHERE monthly_income IS NOT NULL;"
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_state_distribution(_self) -> pd.DataFrame:
        """Retrieves user counts grouped by state."""
        query = "SELECT state, COUNT(*) as user_count FROM users WHERE state IS NOT NULL GROUP BY state ORDER BY user_count DESC;"
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_occupation_distribution(_self) -> pd.DataFrame:
        """Retrieves user counts grouped by occupation."""
        query = "SELECT occupation, COUNT(*) as user_count FROM users WHERE occupation IS NOT NULL GROUP BY occupation ORDER BY user_count DESC;"
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_device_distribution(_self) -> pd.DataFrame:
        """Retrieves user counts grouped by device platform."""
        query = """
        SELECT
            CASE
                WHEN device LIKE '%%Android%%' THEN 'Android'
                WHEN device LIKE '%%iPhone%%' OR device LIKE '%%iOS%%' OR device LIKE '%%iPad%%' THEN 'iOS'
                ELSE 'Other'
            END as device_platform,
            COUNT(*) as user_count
        FROM users
        GROUP BY device_platform;
        """
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_age_distribution(_self) -> pd.DataFrame:
        """Retrieves age of all users (legacy compatibility)."""
        query = "SELECT age FROM users;"
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_experiment_summary(_self) -> pd.DataFrame:
        """
        Computes experiment conversion lift, incremental revenue, Z-score,
        significance status, and launch recommendation in a single scan of experiments.
        """
        query = """
        WITH stats AS (
            SELECT
                experiment_name,
                SUM(CASE WHEN variant = 'Control' THEN 1.0 ELSE 0.0 END) AS nc,
                SUM(CASE WHEN variant = 'Control' AND converted = TRUE THEN 1.0 ELSE 0.0 END) AS xc,
                SUM(CASE WHEN variant = 'Treatment' THEN 1.0 ELSE 0.0 END) AS nt,
                SUM(CASE WHEN variant = 'Treatment' AND converted = TRUE THEN 1.0 ELSE 0.0 END) AS xt,
                SUM(CASE WHEN variant = 'Control' THEN revenue_generated ELSE 0 END) AS control_rev,
                SUM(CASE WHEN variant = 'Treatment' THEN revenue_generated ELSE 0 END) AS treatment_rev
            FROM experiments
            GROUP BY experiment_name
        ),
        calculations AS (
            SELECT
                experiment_name,
                (xc / NULLIF(nc, 0)) AS pc,
                (xt / NULLIF(nt, 0)) AS pt,
                ((xt / NULLIF(nt, 0)) - (xc / NULLIF(nc, 0))) / NULLIF(
                    SQRT(
                        ((xc + xt) / NULLIF(nc + nt, 0))
                        * (1.0 - ((xc + xt) / NULLIF(nc + nt, 0)))
                        * (1.0 / NULLIF(nc, 0) + 1.0 / NULLIF(nt, 0))
                    ),
                    0
                ) AS z_val,
                ROUND(((xt / NULLIF(nt, 0)) - (xc / NULLIF(nc, 0))) / NULLIF((xc / NULLIF(nc, 0)), 0) * 100, 2) AS lift_pct,
                ROUND(treatment_rev - (control_rev * (nt::numeric / NULLIF(nc, 0))), 2) AS incremental_revenue
            FROM stats
            WHERE nc > 0 AND nt > 0
        )
        SELECT
            experiment_name,
            ROUND(z_val, 2) AS z_score,
            ROUND(ABS(z_val), 2) AS abs_z_score,
            CASE
                WHEN ABS(z_val) >= 1.96 THEN 'Significant'
                ELSE 'Not Significant'
            END AS significance_status,
            CASE
                WHEN z_val >= 1.96 AND pt > pc THEN 'Ship'
                WHEN z_val <= -1.96 THEN 'Reject'
                ELSE 'Monitor'
            END AS recommendation,
            lift_pct,
            incremental_revenue
        FROM calculations
        ORDER BY abs_z_score DESC;
        """
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_experiment_kpis(_self) -> pd.DataFrame:
        """Retrieves high-level experiment metrics: active count, winning variants, avg lift, total revenue lift."""
        query = """
        WITH stats AS (
            SELECT
                experiment_name,
                SUM(CASE WHEN variant = 'Control' THEN 1.0 ELSE 0.0 END) as nc,
                SUM(CASE WHEN variant = 'Control' AND converted = TRUE THEN 1.0 ELSE 0.0 END) as xc,
                SUM(CASE WHEN variant = 'Treatment' THEN 1.0 ELSE 0.0 END) as nt,
                SUM(CASE WHEN variant = 'Treatment' AND converted = TRUE THEN 1.0 ELSE 0.0 END) as xt,
                (SUM(CASE WHEN variant = 'Control' AND converted = TRUE THEN 1.0 ELSE 0.0 END) / NULLIF(SUM(CASE WHEN variant = 'Control' THEN 1.0 ELSE 0.0 END), 0)) as pc,
                (SUM(CASE WHEN variant = 'Treatment' AND converted = TRUE THEN 1.0 ELSE 0.0 END) / NULLIF(SUM(CASE WHEN variant = 'Treatment' THEN 1.0 ELSE 0.0 END), 0)) as pt,
                SUM(CASE WHEN variant = 'Control' THEN revenue_generated ELSE 0 END) as control_rev,
                SUM(CASE WHEN variant = 'Treatment' THEN revenue_generated ELSE 0 END) as treatment_rev
            FROM experiments
            GROUP BY experiment_name
        ),
        calculations AS (
            SELECT
                experiment_name,
                nc,
                nt,
                xc,
                xt,
                pc,
                pt,
                control_rev,
                treatment_rev,
                (pt - pc) / NULLIF(SQRT(((xc + xt) / NULLIF(nc + nt, 0)) * (1.0 - ((xc + xt) / NULLIF(nc + nt, 0))) * (1.0 / NULLIF(nc, 0) + 1.0 / NULLIF(nt, 0))), 0) as z_val,
                ROUND(treatment_rev - (control_rev * (nt / NULLIF(nc, 0))), 2) as incremental_revenue
            FROM stats
            WHERE nc > 0 AND nt > 0
        )
        SELECT
            COUNT(DISTINCT experiment_name) as total_experiments,
            COALESCE(SUM(CASE WHEN z_val >= 1.96 AND pt > pc THEN 1 ELSE 0 END), 0) as winning_variants,
            COALESCE(ROUND(AVG(((pt - pc) / NULLIF(pc, 0)) * 100), 2), 0.0) as avg_lift_pct,
            COALESCE(SUM(incremental_revenue), 0.0) as total_revenue_lift
        FROM calculations;
        """
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_experiment_results(_self) -> pd.DataFrame:
        """Retrieves Control vs Treatment sample size, conversions, and conversion rates per experiment."""
        query = """
        SELECT
            experiment_name,
            variant,
            COUNT(DISTINCT user_id) as sample_size,
            SUM(CASE WHEN converted = TRUE THEN 1 ELSE 0 END) as conversions,
            ROUND((SUM(CASE WHEN converted = TRUE THEN 1 ELSE 0 END)::numeric / NULLIF(COUNT(DISTINCT user_id), 0)) * 100, 2) as conversion_rate
        FROM experiments
        GROUP BY experiment_name, variant
        ORDER BY experiment_name, variant;
        """
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_conversion_lift(_self) -> pd.DataFrame:
        """Retrieves conversion lift percentage of Treatment over Control."""
        query = """
        WITH stats AS (
            SELECT
                experiment_name,
                SUM(CASE WHEN variant = 'Control' THEN 1.0 ELSE 0.0 END) as nc,
                SUM(CASE WHEN variant = 'Control' AND converted = TRUE THEN 1.0 ELSE 0.0 END) as xc,
                SUM(CASE WHEN variant = 'Treatment' THEN 1.0 ELSE 0.0 END) as nt,
                SUM(CASE WHEN variant = 'Treatment' AND converted = TRUE THEN 1.0 ELSE 0.0 END) as xt
            FROM experiments
            GROUP BY experiment_name
        )
        SELECT
            experiment_name,
            ROUND((((xt / NULLIF(nt, 0)) - (xc / NULLIF(nc, 0))) / NULLIF((xc / NULLIF(nc, 0)), 0)) * 100, 2) as lift_pct
        FROM stats
        ORDER BY lift_pct DESC;
        """
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_revenue_lift(_self) -> pd.DataFrame:
        """Retrieves incremental revenue lift per experiment."""
        query = """
        WITH stats AS (
            SELECT
                experiment_name,
                SUM(CASE WHEN variant = 'Control' THEN 1 ELSE 0 END) as nc,
                SUM(CASE WHEN variant = 'Control' THEN revenue_generated ELSE 0 END) as rc,
                SUM(CASE WHEN variant = 'Treatment' THEN 1 ELSE 0 END) as nt,
                SUM(CASE WHEN variant = 'Treatment' THEN revenue_generated ELSE 0 END) as rt
            FROM experiments
            GROUP BY experiment_name
        )
        SELECT
            experiment_name,
            ROUND(rt - (rc * (nt::numeric / NULLIF(nc, 0))), 2) as incremental_revenue
        FROM stats
        ORDER BY incremental_revenue DESC;
        """
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
    def get_confidence_scores(_self) -> pd.DataFrame:
        """Retrieves z-score and statistical significance classifications."""
        query = """
        WITH stats AS (
            SELECT
                experiment_name,
                SUM(CASE WHEN variant = 'Control' THEN 1.0 ELSE 0.0 END) as nc,
                SUM(CASE WHEN variant = 'Control' AND converted = TRUE THEN 1.0 ELSE 0.0 END) as xc,
                SUM(CASE WHEN variant = 'Treatment' THEN 1.0 ELSE 0.0 END) as nt,
                SUM(CASE WHEN variant = 'Treatment' AND converted = TRUE THEN 1.0 ELSE 0.0 END) as xt
            FROM experiments
            GROUP BY experiment_name
        ),
        calculations AS (
            SELECT
                experiment_name,
                (xc / NULLIF(nc, 0)) as pc,
                (xt / NULLIF(nt, 0)) as pt,
                (xt / NULLIF(nt, 0) - xc / NULLIF(nc, 0)) /
                    NULLIF(SQRT(((xc + xt) / NULLIF(nc + nt, 0)) * (1.0 - ((xc + xt) / NULLIF(nc + nt, 0))) * (1.0 / NULLIF(nc, 0) + 1.0 / NULLIF(nt, 0))), 0) as z_val
            FROM stats
            WHERE nc > 0 AND nt > 0
        )
        SELECT
            experiment_name,
            ROUND(z_val, 2) as z_score,
            ROUND(ABS(z_val), 2) as abs_z_score,
            CASE
                WHEN ABS(z_val) >= 1.96 THEN 'Significant'
                ELSE 'Not Significant'
            END as significance_status,
            CASE
                WHEN z_val >= 1.96 AND pt > pc THEN 'Ship'
                WHEN z_val <= -1.96 THEN 'Reject'
                ELSE 'Monitor'
            END as recommendation
        FROM calculations
        ORDER BY abs_z_score DESC;
        """
        return pd.read_sql(query, _self.engine)

    @st.cache_data(ttl=CACHE_TTL_SECONDS, max_entries=32, show_spinner=False)
    def get_daily_user_trend(_self, start_date: str = "2026-06-24", end_date: str = "2026-06-30") -> pd.DataFrame:
        """
        Retrieves daily registrations and app opens count for the specified inclusive
        date range using parameterized SQL and an index-friendly timestamp predicate.
        """
        start_dt = pd.to_datetime(start_date).strftime("%Y-%m-%d")
        end_dt = pd.to_datetime(end_date).strftime("%Y-%m-%d")
        query = """
        SELECT
            DATE(timestamp) AS date,
            COUNT(DISTINCT CASE WHEN event_name = 'Signup' THEN user_id END) AS users,
            COUNT(DISTINCT CASE WHEN event_name = 'App Open' THEN user_id END) AS app_opens
        FROM app_events
        WHERE event_name IN ('Signup', 'App Open')
          AND timestamp >= CAST(:start_date AS date)
          AND timestamp < (CAST(:end_date AS date) + INTERVAL '1 day')
        GROUP BY DATE(timestamp)
        ORDER BY date ASC;
        """
        return pd.read_sql(
            text(query),
            _self.engine,
            params={"start_date": start_dt, "end_date": end_dt},
        )
