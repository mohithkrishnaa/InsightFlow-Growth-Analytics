"""
PostgreSQL Connection Manager for the InsightFlow Application.
Manages SQLAlchemy engine creation, cloud-safe connection pooling, SSL, and health checks.
"""

import logging
from typing import Any, Dict, Optional
import streamlit as st
from sqlalchemy import create_engine as sqlalchemy_create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.sql import text
import config
from config import DatabaseConfigError

# Setup logging
logger = logging.getLogger("InsightFlowDashboard")
if not logger.handlers:
    handler = logging.StreamHandler()
    formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

# Preserved for backward compatibility with existing module references
_engine: Optional[Engine] = None
_engine_signature: Optional[str] = None


def _build_engine_kwargs(db_config: Dict[str, Any]) -> Dict[str, Any]:
    """Constructs cloud-resilient SQLAlchemy engine pooling and timeout arguments."""
    return {
        "pool_pre_ping": True,
        "pool_recycle": db_config["pool_recycle"],
        "pool_size": db_config["pool_size"],
        "max_overflow": db_config["max_overflow"],
        "pool_timeout": db_config["pool_timeout"],
        "connect_args": {
            "connect_timeout": db_config["connect_timeout"],
        },
    }


def _create_engine_from_config(db_config: Dict[str, Any]) -> Engine:
    """Creates a SQLAlchemy Engine from resolved configuration with masked logging."""
    url = db_config["url"]
    masked_url = url.render_as_string(hide_password=True)
    logger.info(
        "Initializing PostgreSQL connection pool (source=%s, target=%s)",
        db_config["source"],
        masked_url,
    )
    try:
        return sqlalchemy_create_engine(url, **_build_engine_kwargs(db_config))
    except SQLAlchemyError:
        logger.error("Failed to initialize SQLAlchemy PostgreSQL engine for source=%s", db_config["source"])
        raise
    except Exception:
        logger.error("Unexpected error while initializing PostgreSQL engine for source=%s", db_config["source"])
        raise


def create_engine() -> Engine:
    """
    Constructs a new SQLAlchemy Engine instance with connection pooling.

    Returns:
        Engine: SQLAlchemy Engine instance.
    """
    db_config = config.resolve_database_config()
    return _create_engine_from_config(db_config)


@st.cache_resource
def get_cached_engine(cache_key: str) -> Engine:
    """
    Creates and caches the SQLAlchemy Engine instance using Streamlit's cache_resource.
    Accepts only a non-secret SHA-256 cache key so credentials are never stored in cache keys.
    """
    db_config = config.resolve_database_config()
    return _create_engine_from_config(db_config)


def get_engine() -> Engine:
    """
    Retrieves the global cached SQLAlchemy Engine instance.
    Utilizes st.cache_resource to reuse connection pools across Streamlit reruns.

    Returns:
        Engine: Cached SQLAlchemy Engine instance.
    """
    db_config = config.resolve_database_config()
    return get_cached_engine(db_config["cache_key"])


def test_connection() -> bool:
    """
    Tests connection to the PostgreSQL database by running a lightweight SELECT 1 query.
    Clears the cached engine if the connection fails so the next attempt can recover.

    Returns:
        bool: True if connection is successful, False otherwise.
    """
    try:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        logger.info("Database connection test succeeded.")
        return True
    except (SQLAlchemyError, DatabaseConfigError) as exc:
        logger.error("Database connection test failed (%s).", type(exc).__name__)
        get_cached_engine.clear()
        return False


def format_db_error_message(exc: Exception) -> str:
    """
    Returns a sanitized, user-friendly error message suitable for UI rendering
    without exposing passwords, connection URLs, hostnames, or raw SQL.
    """
    if isinstance(exc, DatabaseConfigError):
        return f"Database configuration issue: {exc}"

    msg_lower = str(exc).lower()
    if isinstance(exc, OperationalError):
        if "timeout" in msg_lower or "timed out" in msg_lower:
            return (
                "Database connection timed out while connecting to PostgreSQL. "
                "If the cloud database is waking from idle sleep, please click Refresh in a few seconds."
            )
        if "password authentication failed" in msg_lower or "authentication" in msg_lower:
            return "Database authentication failed. Please verify the configured database credentials."
        if "ssl" in msg_lower:
            return "Secure SSL connection to PostgreSQL failed. Please verify database SSL settings."
        return "Unable to reach the PostgreSQL database right now. Please try refreshing shortly."

    if isinstance(exc, SQLAlchemyError):
        return "Unable to retrieve analytics data from the database. Please try again shortly."

    return "An unexpected error occurred while loading dashboard data. Please try refreshing."
