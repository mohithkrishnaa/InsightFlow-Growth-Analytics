"""
Unit Tests for Database Configuration and Connection Layer.
Verifies local PostgreSQL, Neon DATABASE_URL, Streamlit secrets priority,
validation, pooling settings, engine caching, and sanitized failure handling.
"""

from unittest.mock import MagicMock, patch
import pytest
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError, SQLAlchemyError

import config
from config import DatabaseConfigError
import src.database.connection as conn_mod
from src.database.connection import (
    create_engine,
    format_db_error_message,
    get_cached_engine,
    get_engine,
    test_connection as db_test_connection,
)


@pytest.fixture(autouse=True)
def clean_db_env_and_cache(monkeypatch):
    """Isolates environment variables and clears Streamlit engine cache per test."""
    for var in (
        "DATABASE_URL",
        "DB_HOST",
        "DB_PORT",
        "DB_NAME",
        "DB_USER",
        "DB_PASSWORD",
        "DB_SSLMODE",
        "DB_POOL_SIZE",
        "DB_MAX_OVERFLOW",
        "DB_POOL_TIMEOUT",
        "DB_POOL_RECYCLE",
        "DB_CONNECT_TIMEOUT",
    ):
        monkeypatch.delenv(var, raising=False)
    get_cached_engine.clear()
    yield
    get_cached_engine.clear()


def test_local_postgres_configuration_and_special_password(monkeypatch):
    """Verifies local PostgreSQL config with special characters in password."""
    monkeypatch.setenv("DB_HOST", "localhost")
    monkeypatch.setenv("DB_PORT", "5432")
    monkeypatch.setenv("DB_NAME", "insightflow")
    monkeypatch.setenv("DB_USER", "postgres")
    monkeypatch.setenv("DB_PASSWORD", "p@ss:word/123#?")

    with patch("config._get_streamlit_secret", return_value=None):
        resolved = config.resolve_database_config()

    url = resolved["url"]
    assert resolved["source"] == "local_env"
    assert url.host == "localhost"
    assert url.port == 5432
    assert url.database == "insightflow"
    assert url.username == "postgres"
    assert url.password == "p@ss:word/123#?"
    assert "sslmode" not in url.query


def test_neon_database_url_configuration_and_ssl_enforcement(monkeypatch):
    """Verifies Neon URL parsing, postgres:// normalization, and SSL enforcement."""
    neon_url = (
        "postgres://neon_user:s3cr3t%40pass@ep-cool-rain-123-pooler.us-east-2.aws.neon.tech/neondb"
    )
    monkeypatch.setenv("DATABASE_URL", neon_url)

    with patch("config._get_streamlit_secret", return_value=None):
        resolved = config.resolve_database_config()

    url = resolved["url"]
    assert resolved["source"] == "env_database_url"
    assert url.drivername == "postgresql"
    assert url.host == "ep-cool-rain-123-pooler.us-east-2.aws.neon.tech"
    assert url.database == "neondb"
    assert url.username == "neon_user"
    assert url.password == "s3cr3t@pass"
    assert url.query.get("sslmode") == "require"


def test_neon_database_url_preserves_existing_query_params(monkeypatch):
    """Verifies existing Neon query parameters such as sslmode and channel_binding are preserved."""
    neon_url = (
        "postgresql://neon_user:secret@ep-demo-pooler.us-east-2.aws.neon.tech/neondb"
        "?sslmode=require&channel_binding=require"
    )
    monkeypatch.setenv("DATABASE_URL", neon_url)

    with patch("config._get_streamlit_secret", return_value=None):
        resolved = config.resolve_database_config()

    url = resolved["url"]
    assert url.query.get("sslmode") == "require"
    assert url.query.get("channel_binding") == "require"


def test_streamlit_secrets_takes_priority_over_env_and_local(monkeypatch):
    """Verifies priority: Streamlit secrets > env DATABASE_URL > local .env vars."""
    monkeypatch.setenv("DATABASE_URL", "postgresql://env_user:env_pw@env-host.neon.tech/envdb")
    monkeypatch.setenv("DB_HOST", "localhost")
    monkeypatch.setenv("DB_NAME", "insightflow")
    monkeypatch.setenv("DB_USER", "postgres")
    monkeypatch.setenv("DB_PASSWORD", "local_pw")

    secret_url = "postgresql://secret_user:secret_pw@ep-secret-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require"
    with patch("config._get_streamlit_secret", return_value=secret_url):
        resolved = config.resolve_database_config()

    assert resolved["source"] == "streamlit_secrets"
    assert resolved["url"].username == "secret_user"
    assert resolved["url"].host == "ep-secret-pooler.us-east-2.aws.neon.tech"


def test_missing_credentials_raises_sanitized_error():
    """Verifies missing credentials raises DatabaseConfigError cleanly."""
    with patch("config._get_streamlit_secret", return_value=None):
        with pytest.raises(DatabaseConfigError) as exc_info:
            config.resolve_database_config()

    msg = str(exc_info.value)
    assert "Database configuration is missing" in msg
    assert "DB_HOST" in msg


@pytest.mark.parametrize(
    "bad_url",
    [
        "mysql://user:topsecret@localhost:3306/db",
        "sqlite:///local.db",
        "not-a-connection-string",
        "postgresql://user:topsecret@/onlydb",
        "postgresql://user:topsecret@host.neon.tech/",
        "postgresql://:topsecret@host.neon.tech/neondb",
        "postgresql://user:topsecret@host.neon.tech:99999/neondb",
    ],
)
def test_invalid_connection_strings_are_rejected_without_leaking_secrets(monkeypatch, bad_url):
    """Verifies invalid DATABASE_URL values fail safely without echoing passwords."""
    monkeypatch.setenv("DATABASE_URL", bad_url)

    with patch("config._get_streamlit_secret", return_value=None):
        with pytest.raises(DatabaseConfigError) as exc_info:
            config.resolve_database_config()

    assert "topsecret" not in str(exc_info.value)
    assert bad_url not in str(exc_info.value)


def test_connection_pooling_and_timeout_settings(monkeypatch):
    """Verifies SQLAlchemy engine is created with required cloud pooling and timeout settings."""
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://neon_user:secret@ep-demo-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require",
    )

    with patch("config._get_streamlit_secret", return_value=None), patch(
        "src.database.connection.sqlalchemy_create_engine"
    ) as mock_create:
        mock_engine = MagicMock(spec=Engine)
        mock_create.return_value = mock_engine

        engine = create_engine()

        assert engine is mock_engine
        mock_create.assert_called_once()
        _, kwargs = mock_create.call_args
        assert kwargs["pool_pre_ping"] is True
        assert kwargs["pool_recycle"] == 300
        assert kwargs["pool_size"] == 3
        assert kwargs["max_overflow"] == 2
        assert kwargs["pool_timeout"] == 30
        assert kwargs["connect_args"] == {"connect_timeout": 10}


def test_database_engine_caching_across_reruns(monkeypatch):
    """Verifies get_engine reuses cached Engine instance across Streamlit reruns."""
    monkeypatch.setenv("DB_HOST", "localhost")
    monkeypatch.setenv("DB_NAME", "insightflow")
    monkeypatch.setenv("DB_USER", "postgres")
    monkeypatch.setenv("DB_PASSWORD", "local_secret")

    with patch("config._get_streamlit_secret", return_value=None), patch(
        "src.database.connection.sqlalchemy_create_engine"
    ) as mock_create:
        mock_engine = MagicMock(spec=Engine)
        mock_create.return_value = mock_engine
        conn_mod._engine = None

        engine1 = get_engine()
        engine2 = get_engine()

        assert engine1 is mock_engine
        assert engine2 is mock_engine
        mock_create.assert_called_once()


def test_test_connection_success(monkeypatch):
    """Verifies test_connection returns True when database responds to SELECT 1."""
    with patch("src.database.connection.get_engine") as mock_get:
        mock_engine = MagicMock()
        mock_conn = MagicMock()
        mock_engine.connect.return_value.__enter__.return_value = mock_conn
        mock_get.return_value = mock_engine

        result = db_test_connection()
        assert result is True
        mock_engine.connect.assert_called_once()
        mock_conn.execute.assert_called_once()


def test_test_connection_failure_clears_cache():
    """Verifies test_connection returns False and clears cache when database is unreachable."""
    with patch("src.database.connection.get_engine") as mock_get, patch.object(
        get_cached_engine, "clear"
    ) as mock_clear:
        mock_engine = MagicMock()
        mock_engine.connect.side_effect = SQLAlchemyError("Connection refused")
        mock_get.return_value = mock_engine

        result = db_test_connection()
        assert result is False
        mock_clear.assert_called_once()


def test_test_connection_missing_config_returns_false():
    """Verifies test_connection returns False gracefully when config is missing."""
    with patch("config._get_streamlit_secret", return_value=None):
        result = db_test_connection()
    assert result is False


def test_format_db_error_message_sanitizes_raw_exceptions():
    """Verifies UI error formatter never leaks raw credentials, hosts, or SQL."""
    raw_err = OperationalError(
        "SELECT * FROM users",
        {},
        Exception("password authentication failed for user 'secret_user' at ep-xyz.neon.tech"),
    )
    sanitized = format_db_error_message(raw_err)
    assert "secret_user" not in sanitized
    assert "ep-xyz.neon.tech" not in sanitized
    assert "SELECT" not in sanitized
    assert "authentication failed" in sanitized.lower()

    timeout_err = OperationalError("SELECT 1", {}, Exception("connection timed out"))
    assert "timed out" in format_db_error_message(timeout_err).lower()
