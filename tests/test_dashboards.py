"""
End-to-End Streamlit AppTest QA Suite for all Five InsightFlow Dashboards.
Tests page rendering, navigation, filters, refresh controls, empty datasets,
and sanitized database error handling with mocked AnalyticsService / DB responses.
"""

from unittest.mock import MagicMock, patch
import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest


@pytest.fixture(autouse=True)
def reset_streamlit_caches():
    st.cache_data.clear()
    yield
    st.cache_data.clear()


def _mock_analytics_data():
    """Returns realistic mocked DataFrames matching all AnalyticsService contracts."""
    exec_kpis = pd.DataFrame({
        "total_users": [100000],
        "marketing_events": [300000],
        "applications": [40000],
        "loans_disbursed": [30945],
        "approval_rate": [52.5],
        "avg_loan_amount": [150000.0],
    })
    funnel_df = pd.DataFrame({
        "stage_num": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11],
        "stage_name": [
            "Marketing Impression", "Marketing Click", "Marketing Install",
            "App Open", "Signup", "OTP Verification", "KYC Start",
            "KYC Complete", "Loan Apply", "Loan Approved", "Loan Disbursed",
        ],
        "unique_users": [100000, 100000, 100000, 95000, 90000, 80000, 68000, 60000, 45000, 35000, 30945],
        "pct_of_tof": [100.0, 100.0, 100.0, 95.0, 90.0, 80.0, 68.0, 60.0, 45.0, 35.0, 30.95],
        "pct_of_previous": [100.0, 100.0, 100.0, 95.0, 94.74, 88.89, 85.0, 88.24, 75.0, 77.78, 88.41],
    })
    stage_conv_df = pd.DataFrame({
        "transition": ["App Open -> Signup", "Signup -> OTP Verification", "KYC Complete -> Loan Apply"],
        "conversion_rate": [94.74, 88.89, 75.0],
    })
    overall_conv_df = pd.DataFrame({"app_open": [95000], "disbursed": [30945], "conversion_rate": [32.57]})
    mkt_kpis_df = pd.DataFrame({
        "total_campaigns": [5],
        "total_spend": [2246485.47],
        "total_revenue": [862220061.5],
        "overall_roi_pct": [38280.85],
        "average_cac": [72.6],
    })
    channel_df = pd.DataFrame({
        "acquisition_channel": ["Google Ads", "Meta Ads", "Affiliate"],
        "marketing_spend": [800000.0, 900000.0, 546485.47],
        "estimated_revenue": [350000000.0, 312220061.5, 200000000.0],
        "acquired_customers": [12000, 11000, 7945],
        "roi_pct": [43650.0, 34591.1, 36497.5],
        "customer_acquisition_cost": [66.67, 81.82, 68.78],
    })
    campaigns_df = pd.DataFrame({
        "campaign": ["Google_Search_Branded", "Meta_Feed_Prospecting"],
        "channel": ["Google Ads", "Meta Ads"],
        "campaign_spend": [800000.0, 900000.0],
        "total_installs": [30000, 35000],
        "signups": [30000, 35000],
        "disbursements": [12000, 11000],
        "cac": [66.67, 81.82],
        "install_to_signup_rate_pct": [100.0, 100.0],
        "signup_to_disbursed_rate_pct": [40.0, 31.43],
    })
    customer_kpis_df = pd.DataFrame({
        "total_customers": [100000],
        "avg_income": [48500.0],
        "avg_cibil": [695.4],
        "active_states": [13],
    })
    bin_df = pd.DataFrame({
        "bin_num": [1, 2, 3],
        "bin_start": [300.0, 500.0, 700.0],
        "bin_end": [500.0, 700.0, 900.0],
        "bin_midpoint": [400.0, 600.0, 800.0],
        "user_count": [15000, 35000, 33801],
    })
    state_df = pd.DataFrame({"state": ["Maharashtra", "Karnataka"], "user_count": [18920, 12910]})
    occ_df = pd.DataFrame({"occupation": ["Salaried", "Self-Employed"], "user_count": [64006, 20855]})
    dev_df = pd.DataFrame({"device_platform": ["Android", "iOS"], "user_count": [88170, 8050]})
    exp_summary_df = pd.DataFrame({
        "experiment_name": ["KYC Flow", "Homepage CTA"],
        "z_score": [13.26, 0.0],
        "abs_z_score": [13.26, 0.0],
        "significance_status": ["Significant", "Not Significant"],
        "recommendation": ["Ship", "Monitor"],
        "lift_pct": [8.34, 0.0],
        "incremental_revenue": [75900.0, 0.0],
    })
    exp_results_df = pd.DataFrame({
        "experiment_name": ["KYC Flow", "KYC Flow", "Homepage CTA", "Homepage CTA"],
        "variant": ["Control", "Treatment", "Control", "Treatment"],
        "sample_size": [4924, 5076, 5034, 4966],
        "conversions": [4330, 4836, 5034, 4966],
        "conversion_rate": [87.94, 95.27, 100.0, 100.0],
    })
    trend_df = pd.DataFrame({
        "date": pd.date_range("2026-06-24", periods=7, freq="D"),
        "users": [250, 260, 270, 280, 290, 210, 220],
        "app_opens": [300, 310, 320, 330, 340, 250, 260],
    })
    return {
        "exec_kpis": exec_kpis,
        "funnel": funnel_df,
        "stage_conv": stage_conv_df,
        "overall_conv": overall_conv_df,
        "mkt_kpis": mkt_kpis_df,
        "channel": channel_df,
        "campaigns": campaigns_df,
        "customer_kpis": customer_kpis_df,
        "bin": bin_df,
        "state": state_df,
        "occ": occ_df,
        "dev": dev_df,
        "exp_summary": exp_summary_df,
        "exp_results": exp_results_df,
        "trend": trend_df,
    }


def _patch_service_with(data):
    """Patches AnalyticsService methods used by all 5 dashboards."""
    return patch.multiple(
        "src.services.analytics.AnalyticsService",
        get_executive_kpis=lambda self: data["exec_kpis"],
        get_funnel_data=lambda self: data["funnel"],
        get_spend_vs_revenue=lambda self: data["channel"][["acquisition_channel", "marketing_spend", "estimated_revenue"]],
        get_campaign_performance=lambda self: data["campaigns"],
        get_state_distribution=lambda self: data["state"],
        get_daily_user_trend=lambda self, start_date="2026-06-24", end_date="2026-06-30": data["trend"],
        get_stage_conversion=lambda self: data["stage_conv"],
        get_overall_conversion=lambda self: data["overall_conv"],
        get_total_applications=lambda self: 40000,
        get_total_disbursed=lambda self: 30945,
        get_marketing_kpis=lambda self: data["mkt_kpis"],
        get_channel_summary=lambda self: data["channel"],
        get_customer_kpis=lambda self: data["customer_kpis"],
        get_cibil_histogram=lambda self, nbins=20: data["bin"],
        get_income_histogram=lambda self, nbins=25: data["bin"],
        get_age_histogram=lambda self, nbins=15: data["bin"],
        get_occupation_distribution=lambda self: data["occ"],
        get_device_distribution=lambda self: data["dev"],
        get_experiment_summary=lambda self: data["exp_summary"],
        get_experiment_results=lambda self: data["exp_results"],
    )


@pytest.mark.parametrize(
    "page_name",
    [
        "Executive Overview",
        "Funnel Analytics",
        "Marketing Attribution",
        "Customer Analytics",
        "Experiment Analytics",
    ],
)
def test_all_five_dashboards_render_without_exception(page_name):
    """Verifies each of the 5 dashboards renders charts, KPIs, and insights cleanly."""
    data = _mock_analytics_data()
    with patch("src.services.analytics.get_engine", return_value=MagicMock()), _patch_service_with(data):
        at = AppTest.from_file("app.py")
        at.query_params["page"] = page_name
        at.run()
        assert not at.exception, f"{page_name} raised exception: {at.exception}"
        assert len(at.error) == 0, f"{page_name} rendered unexpected errors: {at.error}"


def test_executive_controls_date_range_light_theme_and_refresh():
    """Verifies Date Range filter, Refresh button, notification/profile toggles, and light theme."""
    data = _mock_analytics_data()
    with patch("src.services.analytics.get_engine", return_value=MagicMock()), _patch_service_with(data):
        at = AppTest.from_file("app.py")
        at.query_params["page"] = "Executive Overview"
        at.query_params["theme"] = "light"
        at.run()
        assert not at.exception

        # Change Date Range selectbox
        at.selectbox[0].select("Jul 06 - Jul 12, 2026").run()
        assert not at.exception

        # Click Notification & Refresh buttons
        at.button(key="btn_notify").click().run()
        assert not at.exception
        at.button(key="btn_refresh").click().run()
        assert not at.exception


@pytest.mark.parametrize(
    "page_name",
    [
        "Executive Overview",
        "Funnel Analytics",
        "Marketing Attribution",
        "Customer Analytics",
        "Experiment Analytics",
    ],
)
def test_all_five_dashboards_handle_empty_data_gracefully(page_name):
    """Verifies empty SQL DataFrames do not crash any dashboard."""
    empty = pd.DataFrame()
    empty_data = {
        "exec_kpis": empty,
        "funnel": empty,
        "stage_conv": empty,
        "overall_conv": empty,
        "mkt_kpis": empty,
        "channel": empty,
        "campaigns": empty,
        "customer_kpis": empty,
        "bin": empty,
        "state": empty,
        "occ": empty,
        "dev": empty,
        "exp_summary": empty,
        "exp_results": empty,
        "trend": empty,
    }
    with patch("src.services.analytics.get_engine", return_value=MagicMock()), _patch_service_with(empty_data):
        at = AppTest.from_file("app.py")
        at.query_params["page"] = page_name
        at.run()
        assert not at.exception, f"{page_name} crashed on empty data: {at.exception}"


@pytest.mark.parametrize(
    "page_name",
    [
        "Executive Overview",
        "Funnel Analytics",
        "Marketing Attribution",
        "Customer Analytics",
        "Experiment Analytics",
    ],
)
def test_all_five_dashboards_sanitize_database_errors(page_name):
    """Verifies DB exceptions produce sanitized st.error messages without leaking secrets."""
    with patch("src.services.analytics.get_engine", return_value=MagicMock()), patch(
        "pandas.read_sql",
        side_effect=RuntimeError("postgresql://secret_user:secret_pw@ep-demo.neon.tech/neondb failed"),
    ):
        at = AppTest.from_file("app.py")
        at.query_params["page"] = page_name
        at.run()
        assert not at.exception
        assert len(at.error) >= 1
        err_msg = at.error[0].value
        assert "secret_user" not in err_msg
        assert "secret_pw" not in err_msg
        assert "ep-demo.neon.tech" not in err_msg
