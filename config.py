"""
Configuration Module for the InsightFlow Streamlit Application.
Resolves database configuration from Streamlit secrets, DATABASE_URL, or local .env.
"""

import hashlib
import logging
import os
from pathlib import Path
from typing import Any, Dict, Optional
from dotenv import load_dotenv
from sqlalchemy.engine import URL, make_url

# Setup configuration-specific logging
logger = logging.getLogger("InsightFlowConfig")
if not logger.handlers:
    handler = logging.StreamHandler()
    formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

# Determine project root and dotenv path using pathlib.Path
BASE_DIR = Path(__file__).resolve().parent
DOTENV_PATH = BASE_DIR / ".env"

# Streamlit App Configurations
APP_TITLE = "InsightFlow - FinTech Analytics Dashboard"
APP_ICON = "📈"
LAYOUT = "wide"

# Database Connection Settings (populated dynamically; never hardcoded)
DATABASE_URL: Optional[str] = None
DB_HOST: Optional[str] = None
DB_PORT: Optional[int] = 5432
DB_NAME: Optional[str] = None
DB_USER: Optional[str] = None
DB_PASSWORD: Optional[str] = None
DB_SSLMODE: Optional[str] = None

# Cloud-safe Connection Pooling Settings (Neon + Streamlit Community Cloud)
DB_POOL_SIZE = 3
DB_MAX_OVERFLOW = 2
DB_POOL_TIMEOUT = 30
DB_POOL_RECYCLE = 300
DB_CONNECT_TIMEOUT = 10

# Assets & Paths using pathlib.Path
CSS_FILE_PATH = BASE_DIR / "assets" / "styles.css"
LOGO_FILE_PATH = BASE_DIR / "assets" / "logo.png"

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_ALLOWED_SCHEMES = ("postgres://", "postgresql://", "postgresql+psycopg2://")


class DatabaseConfigError(ValueError):
    """Raised when database configuration is missing or invalid (always sanitized)."""


def _parse_int_env(name: str, default: int, min_value: int = 1, max_value: Optional[int] = None) -> int:
    """Safely parses an integer environment variable with bounds checking."""
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        raise DatabaseConfigError(f"Invalid integer value configured for {name}.") from None
    if value < min_value or (max_value is not None and value > max_value):
        raise DatabaseConfigError(f"Configuration value for {name} is out of valid range.")
    return value


def _get_streamlit_secret(key: str) -> Optional[str]:
    """Safely retrieves a secret from Streamlit st.secrets without raising outside Streamlit runtime."""
    try:
        import streamlit as st
        value = st.secrets.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    except Exception:
        return None
    return None


def _is_local_host(host: Optional[str]) -> bool:
    """Returns True if the host refers to a local loopback address."""
    return bool(host and host.strip().lower() in _LOCAL_HOSTS)


def _parse_and_validate_database_url(raw_url: str) -> URL:
    """
    Validates, normalizes, and parses a PostgreSQL connection URL without ever
    exposing credentials in raised error messages.
    """
    cleaned = raw_url.strip()
    if not cleaned:
        raise DatabaseConfigError("DATABASE_URL is empty.")

    lowered = cleaned.lower()
    if not lowered.startswith(_ALLOWED_SCHEMES):
        raise DatabaseConfigError(
            "Invalid DATABASE_URL scheme. Expected a PostgreSQL connection string (postgresql://...)."
        )

    # SQLAlchemy 2.0 requires postgresql:// instead of postgres://
    if lowered.startswith("postgres://"):
        cleaned = "postgresql://" + cleaned[len("postgres://"):]

    try:
        parsed = make_url(cleaned)
    except Exception:
        raise DatabaseConfigError(
            "Invalid DATABASE_URL format. Verify PostgreSQL URL syntax and URL-encode special characters in passwords."
        ) from None

    if not parsed.drivername.startswith("postgresql"):
        raise DatabaseConfigError("Invalid DATABASE_URL driver. Only PostgreSQL is supported.")

    if not parsed.host or not parsed.database or not parsed.username:
        raise DatabaseConfigError(
            "Incomplete DATABASE_URL: username, host, and database name are required."
        )

    if parsed.port is not None and not (1 <= parsed.port <= 65535):
        raise DatabaseConfigError("Invalid port number in DATABASE_URL.")

    # Enforce SSL for non-local PostgreSQL hosts (e.g. Neon) unless explicitly specified
    if not _is_local_host(parsed.host) and "sslmode" not in parsed.query:
        parsed = parsed.update_query_dict({"sslmode": "require"})

    return parsed


def _build_local_database_url() -> URL:
    """Builds a SQLAlchemy URL from discrete environment / .env database variables."""
    host = (os.getenv("DB_HOST") or "").strip()
    database = (os.getenv("DB_NAME") or "").strip()
    username = (os.getenv("DB_USER") or "").strip()
    password = os.getenv("DB_PASSWORD")
    sslmode = (os.getenv("DB_SSLMODE") or "").strip()

    missing = []
    if not host:
        missing.append("DB_HOST")
    if not database:
        missing.append("DB_NAME")
    if not username:
        missing.append("DB_USER")
    if password is None or password == "":
        missing.append("DB_PASSWORD")

    if missing:
        raise DatabaseConfigError(
            "Database configuration is missing. Set DATABASE_URL in Streamlit secrets/environment "
            f"or provide {', '.join(missing)} in .env."
        )

    port = _parse_int_env("DB_PORT", 5432, min_value=1, max_value=65535)

    query: Dict[str, str] = {}
    if sslmode:
        query["sslmode"] = sslmode
    elif not _is_local_host(host):
        query["sslmode"] = "require"

    return URL.create(
        drivername="postgresql",
        username=username,
        password=password,
        host=host,
        port=port,
        database=database,
        query=query,
    )


def resolve_database_config() -> Dict[str, Any]:
    """
    Resolves database connection configuration using strict priority:
      1. Streamlit secrets DATABASE_URL
      2. Environment variable DATABASE_URL
      3. Discrete local .env / environment variables (DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD)

    Returns:
        Dict[str, Any]: Resolved URL object, pool settings, source label, and non-secret cache key.
    """
    pool_size = _parse_int_env("DB_POOL_SIZE", DB_POOL_SIZE, min_value=1, max_value=50)
    max_overflow = _parse_int_env("DB_MAX_OVERFLOW", DB_MAX_OVERFLOW, min_value=0, max_value=50)
    pool_timeout = _parse_int_env("DB_POOL_TIMEOUT", DB_POOL_TIMEOUT, min_value=1, max_value=300)
    pool_recycle = _parse_int_env("DB_POOL_RECYCLE", DB_POOL_RECYCLE, min_value=30, max_value=3600)
    connect_timeout = _parse_int_env("DB_CONNECT_TIMEOUT", DB_CONNECT_TIMEOUT, min_value=1, max_value=120)

    secret_url = _get_streamlit_secret("DATABASE_URL")
    if secret_url:
        source = "streamlit_secrets"
        url = _parse_and_validate_database_url(secret_url)
    else:
        env_url = os.getenv("DATABASE_URL")
        if env_url is not None and env_url.strip():
            source = "env_database_url"
            url = _parse_and_validate_database_url(env_url)
        else:
            source = "local_env"
            url = _build_local_database_url()

    # Build a deterministic SHA-256 fingerprint so secrets never enter cache keys
    fingerprint_material = "|".join([
        source,
        url.render_as_string(hide_password=False),
        str(pool_size),
        str(max_overflow),
        str(pool_timeout),
        str(pool_recycle),
        str(connect_timeout),
    ])
    cache_key = hashlib.sha256(fingerprint_material.encode("utf-8")).hexdigest()

    return {
        "url": url,
        "source": source,
        "pool_size": pool_size,
        "max_overflow": max_overflow,
        "pool_timeout": pool_timeout,
        "pool_recycle": pool_recycle,
        "connect_timeout": connect_timeout,
        "cache_key": cache_key,
    }


def reload_config(override_env: bool = False) -> None:
    """
    Loads environment variables from the .env file (without overriding existing
    environment variables unless override_env=True) and refreshes module attributes.
    """
    global DATABASE_URL, DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD, DB_SSLMODE
    global DB_POOL_SIZE, DB_MAX_OVERFLOW, DB_POOL_TIMEOUT, DB_POOL_RECYCLE, DB_CONNECT_TIMEOUT

    if DOTENV_PATH.exists():
        load_dotenv(DOTENV_PATH, override=override_env)

    DATABASE_URL = os.getenv("DATABASE_URL")
    DB_HOST = os.getenv("DB_HOST")
    raw_port = os.getenv("DB_PORT")
    try:
        DB_PORT = int(raw_port) if raw_port and raw_port.strip() else 5432
    except ValueError:
        DB_PORT = None
    DB_NAME = os.getenv("DB_NAME")
    DB_USER = os.getenv("DB_USER")
    DB_PASSWORD = os.getenv("DB_PASSWORD")
    DB_SSLMODE = os.getenv("DB_SSLMODE")

    try:
        DB_POOL_SIZE = _parse_int_env("DB_POOL_SIZE", 3, min_value=1, max_value=50)
        DB_MAX_OVERFLOW = _parse_int_env("DB_MAX_OVERFLOW", 2, min_value=0, max_value=50)
        DB_POOL_TIMEOUT = _parse_int_env("DB_POOL_TIMEOUT", 30, min_value=1, max_value=300)
        DB_POOL_RECYCLE = _parse_int_env("DB_POOL_RECYCLE", 300, min_value=30, max_value=3600)
        DB_CONNECT_TIMEOUT = _parse_int_env("DB_CONNECT_TIMEOUT", 10, min_value=1, max_value=120)
    except DatabaseConfigError:
        pass


# Perform initial safe load when module is imported
reload_config(override_env=False)
