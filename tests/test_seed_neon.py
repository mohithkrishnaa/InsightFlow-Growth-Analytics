"""
Unit Tests for scripts/seed_neon.py (Neon PostgreSQL provisioning & CSV seeding).
All tests run offline using temporary directories and mocked database connections.
"""

from pathlib import Path
from typing import Dict, List
from unittest.mock import MagicMock, patch
import pytest
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

import scripts.seed_neon as seeder
from scripts.seed_neon import (
    TABLE_SPECS,
    SeedingError,
    check_database_and_files,
    inspect_csv_files,
    main as seeder_main,
    mask_url,
    resolve_seed_connection_config,
    run_dry_run,
    seed_database,
    validate_database,
)


def _write_sample_csvs(data_dir: Path, row_multiplier: int = 1) -> None:
    """Writes valid minimal CSV files matching all 5 InsightFlow schemas."""
    data_dir.mkdir(parents=True, exist_ok=True)
    sample_rows: Dict[str, List[str]] = {
        "users.csv": [
            f"usr_{i:07d},Male,30,Graduate,Maharashtra,Mumbai,Tier 1,Salaried,50000,True,720,Google Ads,Mobile-Android,2026-01-01"
            for i in range(1, row_multiplier + 1)
        ],
        "marketing_events.csv": [
            f"mkt_{i:07d},usr_{i:07d},Google_Search_Branded,Google Ads,High_Intent,Mobile-Android,Maharashtra,12.50,2026-01-01 10:00:00"
            for i in range(1, row_multiplier + 1)
        ],
        "app_events.csv": [
            f"app_{i:07d},usr_{i:07d},ses_0000001,Android,App Open,2026-01-01 10:05:00"
            for i in range(1, row_multiplier + 1)
        ],
        "loan_events.csv": [
            f"lon_{i:07d},usr_{i:07d},100000,Approved,,14.50,2026-01-01 11:00:00"
            for i in range(1, row_multiplier + 1)
        ],
        "experiments.csv": [
            f"exp_{i:07d},usr_{i:07d},Homepage CTA,CTA,Hypothesis,signup_rate,Treatment,2026-01-01 10:06:00,Yes,Signup,2026-01-01 10:07:00,50.0,Mobile-Android,Tier 1,Medium,Completed,Pending"
            for i in range(1, row_multiplier + 1)
        ],
    }
    for spec in TABLE_SPECS:
        header = ",".join(spec.expected_columns)
        lines = [header] + sample_rows[spec.csv_filename]
        (data_dir / spec.csv_filename).write_text("\n".join(lines) + "\n", encoding="utf-8")


@pytest.fixture
def temp_workspace(tmp_path: Path):
    """Creates isolated data, schema, and indexes files for testing."""
    data_dir = tmp_path / "data" / "synthetic"
    _write_sample_csvs(data_dir, row_multiplier=2)
    schema_path = seeder.DEFAULT_SCHEMA_PATH
    indexes_path = seeder.DEFAULT_INDEXES_PATH
    return data_dir, schema_path, indexes_path


def test_csv_discovery_and_fk_insertion_order(temp_workspace):
    """Verifies CSV discovery, exact mapping, and parent-before-child FK order."""
    data_dir, _, _ = temp_workspace
    inspections = inspect_csv_files(data_dir)

    assert [item.spec.table_name for item in inspections] == [
        "users",
        "marketing_events",
        "app_events",
        "loan_events",
        "experiments",
    ]
    assert [item.spec.csv_filename for item in inspections] == [
        "users.csv",
        "marketing_events.csv",
        "app_events.csv",
        "loan_events.csv",
        "experiments.csv",
    ]
    assert all(item.row_count == 2 for item in inspections)


def test_missing_csv_detection(temp_workspace):
    """Verifies missing CSV files raise SeedingError loudly."""
    data_dir, _, _ = temp_workspace
    (data_dir / "loan_events.csv").unlink()

    with pytest.raises(SeedingError) as exc_info:
        inspect_csv_files(data_dir)
    assert "loan_events.csv" in str(exc_info.value)


def test_column_mismatch_detection(temp_workspace):
    """Verifies altered CSV headers fail loudly with column mismatch diagnostics."""
    data_dir, _, _ = temp_workspace
    bad_csv = data_dir / "app_events.csv"
    bad_csv.write_text("event_id,user_id,wrong_col\napp_1,usr_1,x\n", encoding="utf-8")

    with pytest.raises(SeedingError) as exc_info:
        inspect_csv_files(data_dir)
    assert "Column mismatch in app_events.csv" in str(exc_info.value)


def test_dry_run_displays_plan_without_db_connection(temp_workspace):
    """Verifies --dry-run inspects CSVs and never opens a database connection."""
    data_dir, schema_path, indexes_path = temp_workspace

    with patch("scripts.seed_neon.create_seed_engine") as mock_engine_factory:
        plan = run_dry_run(data_dir=data_dir, schema_path=schema_path, indexes_path=indexes_path)

    mock_engine_factory.assert_not_called()
    assert plan["mode"] == "dry-run"
    assert plan["total_source_rows"] == 10
    assert [p["table_name"] for p in plan["plan"]] == [
        "users",
        "marketing_events",
        "app_events",
        "loan_events",
        "experiments",
    ]
    assert len(plan["planned_indexes"]) == 11


def test_empty_target_database_check(temp_workspace):
    """Verifies --check reports ready_for_seed=True when target database is empty."""
    data_dir, schema_path, indexes_path = temp_workspace
    conn_cfg = {
        "url": make_url("postgresql://u:secret_pw@ep-test.us-east-2.aws.neon.tech/neondb?sslmode=require"),
        "source": "neon_direct_url",
        "connect_timeout": 15,
        "is_pooled_host": False,
    }

    mock_cursor = MagicMock()
    mock_cursor.__enter__.return_value = mock_cursor
    mock_cursor.fetchone.return_value = (1, "PostgreSQL 17.0")
    mock_cursor.fetchall.side_effect = [
        [],  # existing tables (none yet)
        [],  # existing indexes (none yet)
    ]

    mock_raw_conn = MagicMock()
    mock_raw_conn.cursor.return_value = mock_cursor
    mock_engine = MagicMock()
    mock_engine.raw_connection.return_value = mock_raw_conn

    report = check_database_and_files(
        data_dir=data_dir,
        schema_path=schema_path,
        indexes_path=indexes_path,
        conn_cfg=conn_cfg,
        engine_factory=lambda _: mock_engine,
    )

    assert report["connection_ok"] is True
    assert report["ready_for_seed"] is True
    assert "secret_pw" not in report["masked_target"]
    assert "***" in report["masked_target"]


def test_existing_data_safety_check_blocks_seed(temp_workspace):
    """Verifies --seed refuses to run when any target table already has rows."""
    data_dir, schema_path, indexes_path = temp_workspace
    conn_cfg = {
        "url": make_url("postgresql://u:secret_pw@ep-test.us-east-2.aws.neon.tech/neondb?sslmode=require"),
        "source": "neon_direct_url",
        "connect_timeout": 15,
        "is_pooled_host": False,
    }

    executed_sql: List[str] = []
    mock_cursor = MagicMock()
    mock_cursor.__enter__.return_value = mock_cursor

    def record_exec(sql, params=None):
        executed_sql.append(sql)

    mock_cursor.execute.side_effect = record_exec
    mock_cursor.fetchall.return_value = [("users",), ("marketing_events",)]
    mock_cursor.fetchone.side_effect = [(100,), (0,)]

    mock_raw_conn = MagicMock()
    mock_raw_conn.cursor.return_value = mock_cursor
    mock_engine = MagicMock()
    mock_engine.raw_connection.return_value = mock_raw_conn

    with pytest.raises(SeedingError) as exc_info:
        seed_database(
            data_dir=data_dir,
            schema_path=schema_path,
            indexes_path=indexes_path,
            conn_cfg=conn_cfg,
            engine_factory=lambda _: mock_engine,
        )

    assert "Refusing to seed: target tables already contain data" in str(exc_info.value)
    assert "users (100 rows)" in str(exc_info.value)
    mock_cursor.copy_expert.assert_not_called()
    joined_sql = "\n".join(executed_sql).upper()
    assert "DROP " not in joined_sql
    assert "TRUNCATE " not in joined_sql


def test_row_count_validation_pass_and_mismatch(temp_workspace):
    """Verifies --validate passes when counts/PK/FK/nulls match and fails on mismatch."""
    data_dir, _, indexes_path = temp_workspace
    conn_cfg = {
        "url": make_url("postgresql://u:secret_pw@ep-test.us-east-2.aws.neon.tech/neondb?sslmode=require"),
        "source": "neon_direct_url",
        "connect_timeout": 15,
        "is_pooled_host": False,
    }

    all_tables = [(s.table_name,) for s in TABLE_SPECS]
    all_indexes = [(name,) for name, _ in seeder.parse_create_index_statements(indexes_path.read_text(encoding="utf-8"))]
    analyze_rows = [(s.table_name, "2026-12-28") for s in TABLE_SPECS]

    # Case 1: Exact match -> PASS
    # Per table: count, pk_dup, (fk_orphan for child tables), required not-nulls
    fetchone_pass = [
        (2,), (0,), (0,), (0,), (0,), (0,),                      # users (4 required cols)
        (2,), (0,), (0,), (0,), (0,),                            # marketing_events (1 fk, 2 req)
        (2,), (0,), (0,), (0,), (0,),                            # app_events
        (2,), (0,), (0,), (0,), (0,),                            # loan_events
        (2,), (0,), (0,), (0,), (0,),                            # experiments
    ]
    mock_cursor = MagicMock()
    mock_cursor.__enter__.return_value = mock_cursor
    mock_cursor.fetchall.side_effect = [all_tables, all_indexes, analyze_rows]
    mock_cursor.fetchone.side_effect = fetchone_pass

    mock_raw_conn = MagicMock()
    mock_raw_conn.cursor.return_value = mock_cursor
    mock_engine = MagicMock()
    mock_engine.raw_connection.return_value = mock_raw_conn

    pass_report = validate_database(
        data_dir=data_dir,
        indexes_path=indexes_path,
        conn_cfg=conn_cfg,
        engine_factory=lambda _: mock_engine,
    )
    assert pass_report["valid"] is True
    assert pass_report["total_source_rows"] == 10
    assert pass_report["total_imported_rows"] == 10

    # Case 2: Row count mismatch in app_events (1 vs 2) -> FAIL
    fetchone_fail = [
        (2,), (0,), (0,), (0,), (0,), (0,),
        (2,), (0,), (0,), (0,), (0,),
        (1,), (0,), (0,), (0,), (0,),                            # mismatch here
        (2,), (0,), (0,), (0,), (0,),
        (2,), (0,), (0,), (0,), (0,),
    ]
    mock_cursor.fetchall.side_effect = [all_tables, all_indexes, analyze_rows]
    mock_cursor.fetchone.side_effect = fetchone_fail

    fail_report = validate_database(
        data_dir=data_dir,
        indexes_path=indexes_path,
        conn_cfg=conn_cfg,
        engine_factory=lambda _: mock_engine,
    )
    assert fail_report["valid"] is False
    app_row = [t for t in fail_report["tables"] if t["table"] == "app_events"][0]
    assert app_row["row_diff"] == -1
    assert app_row["status"] == "FAIL"


def test_seed_database_error_triggers_rollback_and_sanitizes_secret(temp_workspace):
    """Verifies COPY failure rolls back active transaction and never leaks secrets."""
    data_dir, schema_path, indexes_path = temp_workspace
    conn_cfg = {
        "url": make_url("postgresql://u:ultra_secret_pw@ep-test.us-east-2.aws.neon.tech/neondb?sslmode=require"),
        "source": "neon_direct_url",
        "connect_timeout": 15,
        "is_pooled_host": False,
    }

    mock_cursor = MagicMock()
    mock_cursor.__enter__.return_value = mock_cursor
    mock_cursor.fetchall.side_effect = [
        [],                                          # initial tables (none)
        [(s.table_name,) for s in TABLE_SPECS],      # tables after schema apply
        [("p", 5), ("f", 4), ("c", 2)],              # constraints verified
    ]
    mock_cursor.copy_expert.side_effect = OperationalError(
        "COPY users", {}, Exception("disk full / quota exceeded for password ultra_secret_pw")
    )

    mock_raw_conn = MagicMock()
    mock_raw_conn.cursor.return_value = mock_cursor
    mock_engine = MagicMock()
    mock_engine.raw_connection.return_value = mock_raw_conn

    with pytest.raises(SeedingError) as exc_info:
        seed_database(
            data_dir=data_dir,
            schema_path=schema_path,
            indexes_path=indexes_path,
            conn_cfg=conn_cfg,
            engine_factory=lambda _: mock_engine,
        )

    msg = str(exc_info.value)
    assert "Transaction rolled back cleanly" in msg
    assert "quota limit" in msg.lower()
    assert "ultra_secret_pw" not in msg
    mock_raw_conn.rollback.assert_called_once()
    mock_raw_conn.commit.assert_not_called()


def test_secret_masking_and_direct_url_preference(monkeypatch):
    """Verifies mask_url hides passwords and NEON_DIRECT_URL overrides pooled DATABASE_URL."""
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://pool_user:pool_secret@ep-demo-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require",
    )
    monkeypatch.setenv(
        "NEON_DIRECT_URL",
        "postgresql://direct_user:direct_secret@ep-demo.us-east-2.aws.neon.tech/neondb?sslmode=require",
    )

    resolved = resolve_seed_connection_config()
    masked = mask_url(resolved["url"])

    assert resolved["source"] == "neon_direct_url"
    assert resolved["is_pooled_host"] is False
    assert "direct_secret" not in masked
    assert "***" in masked


def test_cli_dry_run_exits_zero(temp_workspace):
    """Verifies CLI --dry-run runs cleanly end-to-end on valid CSVs."""
    data_dir, schema_path, indexes_path = temp_workspace
    with patch("scripts.seed_neon.DEFAULT_DATA_DIR", data_dir), patch(
        "scripts.seed_neon.DEFAULT_SCHEMA_PATH", schema_path
    ), patch("scripts.seed_neon.DEFAULT_INDEXES_PATH", indexes_path):
        exit_code = seeder_main(["--dry-run"])
    assert exit_code == 0
