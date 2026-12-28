"""
Unit Tests for Analytics Service Layer.
Verifies fetching live stats and executing read_sql using mocked engines.
"""

import pytest
import pandas as pd
import streamlit as st
from unittest.mock import MagicMock, patch
from sqlalchemy.sql.elements import TextClause
from src.services.analytics import AnalyticsService
from src.components.charts import (
    plot_binned_histogram,
    plot_conversion_funnel,
    plot_experiment_lift,
    plot_user_trend,
)

@pytest.fixture
def mock_engine():
    """Provides a mocked SQLAlchemy engine for testing."""
    with patch("src.services.analytics.get_engine") as mock_get:
        engine = MagicMock()
        mock_get.return_value = engine
        yield engine

def test_get_total_users(mock_engine):
    """Verifies retrieval of total registered users."""
    mock_df = pd.DataFrame({"count": [12500]})
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_total_users()
        assert result == 12500
        mock_read.assert_called_once()

def test_get_total_marketing_events(mock_engine):
    """Verifies retrieval of total marketing events."""
    mock_df = pd.DataFrame({"count": [45000]})
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_total_marketing_events()
        assert result == 45000
        mock_read.assert_called_once()

def test_get_total_applications(mock_engine):
    """Verifies retrieval of total applications."""
    mock_df = pd.DataFrame({"count": [8200]})
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_total_applications()
        assert result == 8200
        mock_read.assert_called_once()

def test_get_total_disbursed(mock_engine):
    """Verifies retrieval of total disbursed loans."""
    mock_df = pd.DataFrame({"count": [3100]})
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_total_disbursed()
        assert result == 3100
        mock_read.assert_called_once()

def test_get_approval_rate(mock_engine):
    """Verifies calculation of loan approval rate."""
    mock_df = pd.DataFrame({"rate": [72.5]})
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_approval_rate()
        assert result == 72.5
        mock_read.assert_called_once()

def test_get_average_loan_amount(mock_engine):
    """Verifies calculation of average loan amount."""
    mock_df = pd.DataFrame({"avg_amt": [65000.0]})
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_average_loan_amount()
        assert result == 65000.0
        mock_read.assert_called_once()

def test_get_funnel_data(mock_engine):
    """Verifies retrieval of funnel stage volumes."""
    mock_df = pd.DataFrame({
        "stage_num": [1, 2],
        "stage_name": ["Impression", "Click"],
        "unique_users": [10000, 5000],
        "pct_of_tof": [100.0, 50.0],
        "pct_of_previous": [100.0, 50.0]
    })
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_funnel_data()
        assert len(result) == 2
        assert list(result["stage_name"]) == ["Impression", "Click"]
        mock_read.assert_called_once()

def test_get_stage_conversion(mock_engine):
    """Verifies retrieval of stage-to-stage conversion rates."""
    mock_df = pd.DataFrame({
        "transition": ["App Open -> Signup"],
        "conversion_rate": [80.0]
    })
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_stage_conversion()
        assert len(result) == 1
        assert result["conversion_rate"].iloc[0] == 80.0
        mock_read.assert_called_once()

def test_get_overall_conversion(mock_engine):
    """Verifies retrieval of overall funnel conversion rate."""
    mock_df = pd.DataFrame({
        "app_open": [1000],
        "disbursed": [20],
        "conversion_rate": [2.00]
    })
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_overall_conversion()
        assert len(result) == 1
        assert result["conversion_rate"].iloc[0] == 2.00
        mock_read.assert_called_once()

def test_get_marketing_kpis(mock_engine):
    """Verifies retrieval of high-level marketing KPI metrics."""
    mock_df = pd.DataFrame({
        "total_campaigns": [5],
        "total_spend": [150000.0],
        "total_revenue": [300000.0],
        "overall_roi_pct": [100.0],
        "average_cac": [250.0]
    })
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_marketing_kpis()
        assert len(result) == 1
        assert result["total_campaigns"].iloc[0] == 5
        assert result["overall_roi_pct"].iloc[0] == 100.0
        mock_read.assert_called_once()

def test_get_roi_by_channel(mock_engine):
    """Verifies retrieval of channel-level ROI."""
    mock_df = pd.DataFrame({
        "acquisition_channel": ["Google Ads"],
        "roi_pct": [120.0]
    })
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_roi_by_channel()
        assert len(result) == 1
        assert result["roi_pct"].iloc[0] == 120.0
        mock_read.assert_called_once()

def test_get_spend_vs_revenue(mock_engine):
    """Verifies retrieval of channel-level spend and revenue."""
    mock_df = pd.DataFrame({
        "acquisition_channel": ["Google Ads"],
        "marketing_spend": [50000.0],
        "estimated_revenue": [110000.0]
    })
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_spend_vs_revenue()
        assert len(result) == 1
        assert result["marketing_spend"].iloc[0] == 50000.0
        mock_read.assert_called_once()

def test_get_cac_by_channel(mock_engine):
    """Verifies retrieval of channel-level CAC."""
    mock_df = pd.DataFrame({
        "acquisition_channel": ["Google Ads"],
        "marketing_spend": [50000.0],
        "acquired_customers": [200],
        "customer_acquisition_cost": [250.0]
    })
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_cac_by_channel()
        assert len(result) == 1
        assert result["customer_acquisition_cost"].iloc[0] == 250.0
        mock_read.assert_called_once()

def test_get_campaign_performance(mock_engine):
    """Verifies retrieval of campaign-level metrics."""
    mock_df = pd.DataFrame({
        "campaign": ["Campaign A"],
        "channel": ["Google Ads"],
        "campaign_spend": [10000.0],
        "total_installs": [1000],
        "signups": [500],
        "disbursements": [50],
        "cac": [200.0],
        "install_to_signup_rate_pct": [50.0],
        "signup_to_disbursed_rate_pct": [10.0]
    })
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_campaign_performance()
        assert len(result) == 1
        assert result["campaign"].iloc[0] == "Campaign A"
        assert result["cac"].iloc[0] == 200.0
        mock_read.assert_called_once()

def test_get_customer_kpis(mock_engine):
    """Verifies retrieval of customer summary KPIs."""
    mock_df = pd.DataFrame({
        "total_customers": [10000],
        "avg_income": [55000.0],
        "avg_cibil": [720.0],
        "active_states": [15]
    })
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_customer_kpis()
        assert len(result) == 1
        assert result["total_customers"].iloc[0] == 10000
        assert result["avg_cibil"].iloc[0] == 720.0
        mock_read.assert_called_once()

def test_get_cibil_distribution(mock_engine):
    """Verifies retrieval of CIBIL score distribution."""
    mock_df = pd.DataFrame({"cibil_score": [700, 750, 800]})
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_cibil_distribution()
        assert len(result) == 3
        mock_read.assert_called_once()

def test_get_income_distribution(mock_engine):
    """Verifies retrieval of monthly income distribution."""
    mock_df = pd.DataFrame({"monthly_income": [35000.0, 45000.0]})
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_income_distribution()
        assert len(result) == 2
        mock_read.assert_called_once()

def test_get_state_distribution(mock_engine):
    """Verifies retrieval of user count by state."""
    mock_df = pd.DataFrame({
        "state": ["Maharashtra", "Karnataka"],
        "user_count": [1200, 800]
    })
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_state_distribution()
        assert len(result) == 2
        assert result["state"].iloc[0] == "Maharashtra"
        mock_read.assert_called_once()

def test_get_occupation_distribution(mock_engine):
    """Verifies retrieval of user count by occupation."""
    mock_df = pd.DataFrame({
        "occupation": ["Salaried", "Self-Employed"],
        "user_count": [2500, 1500]
    })
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_occupation_distribution()
        assert len(result) == 2
        assert result["occupation"].iloc[0] == "Salaried"
        mock_read.assert_called_once()

def test_get_device_distribution(mock_engine):
    """Verifies retrieval of user count by device platform."""
    mock_df = pd.DataFrame({
        "device_platform": ["Android", "iOS"],
        "user_count": [3000, 1000]
    })
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_device_distribution()
        assert len(result) == 2
        assert result["device_platform"].iloc[0] == "Android"
        mock_read.assert_called_once()

def test_get_age_distribution(mock_engine):
    """Verifies retrieval of age distribution."""
    mock_df = pd.DataFrame({"age": [25, 30, 35]})
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_age_distribution()
        assert len(result) == 3
        mock_read.assert_called_once()

def test_get_experiment_kpis(mock_engine):
    """Verifies retrieval of experiment KPIs."""
    mock_df = pd.DataFrame({
        "total_experiments": [3],
        "winning_variants": [1],
        "avg_lift_pct": [2.5],
        "total_revenue_lift": [15000.0]
    })
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_experiment_kpis()
        assert len(result) == 1
        assert result["total_experiments"].iloc[0] == 3
        assert result["winning_variants"].iloc[0] == 1
        mock_read.assert_called_once()

def test_get_experiment_results(mock_engine):
    """Verifies retrieval of Control vs Treatment results."""
    mock_df = pd.DataFrame({
        "experiment_name": ["KYC Flow", "KYC Flow"],
        "variant": ["Control", "Treatment"],
        "sample_size": [5000, 5000],
        "conversions": [350, 400],
        "conversion_rate": [7.0, 8.0]
    })
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_experiment_results()
        assert len(result) == 2
        assert result["variant"].iloc[0] == "Control"
        mock_read.assert_called_once()

def test_get_conversion_lift(mock_engine):
    """Verifies retrieval of conversion lifts."""
    mock_df = pd.DataFrame({
        "experiment_name": ["KYC Flow"],
        "lift_pct": [14.28]
    })
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_conversion_lift()
        assert len(result) == 1
        assert result["lift_pct"].iloc[0] == 14.28
        mock_read.assert_called_once()

def test_get_revenue_lift(mock_engine):
    """Verifies retrieval of incremental revenue lifts."""
    mock_df = pd.DataFrame({
        "experiment_name": ["KYC Flow"],
        "incremental_revenue": [15000.0]
    })
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_revenue_lift()
        assert len(result) == 1
        assert result["incremental_revenue"].iloc[0] == 15000.0
        mock_read.assert_called_once()

def test_get_confidence_scores(mock_engine):
    """Verifies retrieval of statistical confidence scores."""
    mock_df = pd.DataFrame({
        "experiment_name": ["KYC Flow"],
        "z_score": [2.10],
        "abs_z_score": [2.10],
        "significance_status": ["Significant"],
        "recommendation": ["Ship"]
    })
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        service = AnalyticsService()
        result = service.get_confidence_scores()
        assert len(result) == 1
        assert result["recommendation"].iloc[0] == "Ship"
        mock_read.assert_called_once()


def test_get_daily_user_trend_is_parameterized_and_inclusive(mock_engine):
    """Verifies get_daily_user_trend uses SQLAlchemy bound params and inclusive end-date range."""
    mock_df = pd.DataFrame({
        "date": ["2026-06-24", "2026-06-30"],
        "users": [120, 145],
        "app_opens": [300, 340],
    })
    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        st.cache_data.clear()
        service = AnalyticsService()
        result = service.get_daily_user_trend(start_date="2026-06-24", end_date="2026-06-30")

        assert len(result) == 2
        mock_read.assert_called_once()
        args, kwargs = mock_read.call_args
        assert isinstance(args[0], TextClause)
        sql_text = str(args[0])
        assert ":start_date" in sql_text
        assert ":end_date" in sql_text
        assert "INTERVAL '1 day'" in sql_text
        assert kwargs["params"] == {"start_date": "2026-06-24", "end_date": "2026-06-30"}


def test_get_daily_user_trend_rejects_sql_injection_string(mock_engine):
    """Verifies invalid date / SQL injection strings fail parsing before reaching SQL."""
    service = AnalyticsService()
    with pytest.raises(Exception):
        service.get_daily_user_trend(start_date="2026-06-24'; DROP TABLE users;--", end_date="2026-06-30")


def test_consolidated_executive_channel_and_experiment_summaries(mock_engine):
    """Verifies consolidated summary methods return expected columns with 1 query each."""
    exec_df = pd.DataFrame({
        "total_users": [100000],
        "marketing_events": [300000],
        "applications": [40000],
        "loans_disbursed": [8000],
        "approval_rate": [55.5],
        "avg_loan_amount": [150000.0],
    })
    chan_df = pd.DataFrame({
        "acquisition_channel": ["Google Ads", "Meta Ads"],
        "marketing_spend": [100000.0, 80000.0],
        "estimated_revenue": [250000.0, 160000.0],
        "acquired_customers": [200, 150],
        "roi_pct": [150.0, 100.0],
        "customer_acquisition_cost": [500.0, 533.33],
    })
    exp_df = pd.DataFrame({
        "experiment_name": ["KYC Flow"],
        "z_score": [2.45],
        "abs_z_score": [2.45],
        "significance_status": ["Significant"],
        "recommendation": ["Ship"],
        "lift_pct": [12.5],
        "incremental_revenue": [50000.0],
    })

    st.cache_data.clear()
    service = AnalyticsService()

    with patch("pandas.read_sql", return_value=exec_df) as m1:
        res_exec = service.get_executive_kpis()
        assert int(res_exec["total_users"].iloc[0]) == 100000
        m1.assert_called_once()

    with patch("pandas.read_sql", return_value=chan_df) as m2:
        res_chan = service.get_channel_summary()
        assert list(res_chan["acquisition_channel"]) == ["Google Ads", "Meta Ads"]
        m2.assert_called_once()

    with patch("pandas.read_sql", return_value=exp_df) as m3:
        res_exp = service.get_experiment_summary()
        assert res_exp["recommendation"].iloc[0] == "Ship"
        m3.assert_called_once()


def test_histogram_queries_are_parameterized_and_bounded(mock_engine):
    """Verifies SQL-binned histogram methods pass nbins via bound params."""
    bin_df = pd.DataFrame({
        "bin_num": [1, 2],
        "bin_start": [300.0, 330.0],
        "bin_end": [330.0, 360.0],
        "bin_midpoint": [315.0, 345.0],
        "user_count": [120, 240],
    })
    st.cache_data.clear()
    service = AnalyticsService()

    for method, expected_nbins in [
        (service.get_cibil_histogram, 20),
        (service.get_income_histogram, 25),
        (service.get_age_histogram, 15),
    ]:
        with patch("pandas.read_sql", return_value=bin_df) as mock_read:
            out = method(nbins=expected_nbins)
            assert len(out) == 2
            args, kwargs = mock_read.call_args
            assert isinstance(args[0], TextClause)
            assert kwargs["params"] == {"nbins": expected_nbins}


def test_cache_data_prevents_duplicate_sql_executions(mock_engine):
    """Verifies repeated calls within TTL hit st.cache_data instead of re-querying DB."""
    mock_df = pd.DataFrame({"state": ["Maharashtra"], "user_count": [18920]})
    st.cache_data.clear()
    service = AnalyticsService()

    with patch("pandas.read_sql", return_value=mock_df) as mock_read:
        first = service.get_state_distribution()
        second = service.get_state_distribution()
        assert first.equals(second)
        mock_read.assert_called_once()


def test_empty_datasets_render_gracefully_in_charts_and_service(mock_engine):
    """Verifies empty SQL results and empty chart DataFrames do not crash."""
    empty_df = pd.DataFrame()
    st.cache_data.clear()
    service = AnalyticsService()

    with patch("pandas.read_sql", return_value=empty_df):
        assert service.get_funnel_data().empty
        assert service.get_channel_summary().empty
        assert service.get_experiment_summary().empty

    for fig in (
        plot_binned_histogram(empty_df, "Empty Histogram", "Value"),
        plot_conversion_funnel(empty_df),
        plot_experiment_lift(empty_df),
        plot_user_trend(empty_df),
    ):
        assert fig is not None
        assert len(fig.layout.annotations) >= 1


def test_database_failure_propagates_cleanly_from_service(mock_engine):
    """Verifies database exceptions bubble cleanly so page layer can sanitize them."""
    st.cache_data.clear()
    service = AnalyticsService()
    with patch("pandas.read_sql", side_effect=RuntimeError("DB timeout")):
        with pytest.raises(RuntimeError, match="DB timeout"):
            service.get_executive_kpis()





