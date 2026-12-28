"""
Neon PostgreSQL Provisioning & Synthetic Data Loading CLI for InsightFlow.

Supports:
  --check     Verify connectivity, CSV integrity, schema compatibility, and table emptiness.
  --dry-run   Display planned operations, CSV-to-table mappings, row counts, and load order.
  --seed      Apply schema, stream CSVs via COPY FROM STDIN, create indexes, ANALYZE, and validate.
  --validate  Validate imported PostgreSQL tables against source CSV files and constraints.

Safety guarantees:
  - Never runs DROP DATABASE, DROP TABLE, TRUNCATE, or overwrites existing data.
  - Never modifies local CSV datasets or prints credentials / full connection URLs.
"""

import argparse
import csv
from dataclasses import dataclass
import logging
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from sqlalchemy import create_engine as sqlalchemy_create_engine
from sqlalchemy.engine import Engine, URL
from sqlalchemy.exc import SQLAlchemyError

# Ensure project root is importable when invoked as `python scripts/seed_neon.py`
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import config  # noqa: E402
from config import DatabaseConfigError  # noqa: E402

logger = logging.getLogger("InsightFlowSeeder")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
    logger.addHandler(_handler)
    logger.setLevel(logging.INFO)

DEFAULT_DATA_DIR = PROJECT_ROOT / "data" / "synthetic"
DEFAULT_SCHEMA_PATH = PROJECT_ROOT / "sql" / "schema.sql"
DEFAULT_INDEXES_PATH = PROJECT_ROOT / "sql" / "indexes.sql"


@dataclass(frozen=True)
class TableSpec:
    """Metadata and validation specification for one InsightFlow warehouse table."""

    table_name: str
    csv_filename: str
    expected_columns: Tuple[str, ...]
    primary_key_columns: Tuple[str, ...]
    required_not_null_columns: Tuple[str, ...]
    foreign_keys: Tuple[Tuple[str, str, str], ...]  # (col, ref_table, ref_col)


# Ordered strictly by foreign-key dependency: parent `users` first, then child tables.
TABLE_SPECS: Tuple[TableSpec, ...] = (
    TableSpec(
        table_name="users",
        csv_filename="users.csv",
        expected_columns=(
            "user_id",
            "gender",
            "age",
            "education_level",
            "state",
            "city",
            "city_tier",
            "occupation",
            "monthly_income",
            "has_credit_history",
            "cibil_score",
            "acquisition_channel",
            "device",
            "registration_date",
        ),
        primary_key_columns=("user_id",),
        required_not_null_columns=("user_id", "gender", "age", "has_credit_history"),
        foreign_keys=(),
    ),
    TableSpec(
        table_name="marketing_events",
        csv_filename="marketing_events.csv",
        expected_columns=(
            "event_id",
            "user_id",
            "campaign",
            "channel",
            "ad_group",
            "device",
            "state",
            "cost",
            "timestamp",
        ),
        primary_key_columns=("event_id",),
        required_not_null_columns=("event_id", "user_id"),
        foreign_keys=(("user_id", "users", "user_id"),),
    ),
    TableSpec(
        table_name="app_events",
        csv_filename="app_events.csv",
        expected_columns=(
            "event_id",
            "user_id",
            "session_id",
            "platform",
            "event_name",
            "timestamp",
        ),
        primary_key_columns=("event_id",),
        required_not_null_columns=("event_id", "user_id"),
        foreign_keys=(("user_id", "users", "user_id"),),
    ),
    TableSpec(
        table_name="loan_events",
        csv_filename="loan_events.csv",
        expected_columns=(
            "event_id",
            "user_id",
            "loan_amount",
            "approval_status",
            "rejection_reason",
            "interest_rate",
            "timestamp",
        ),
        primary_key_columns=("event_id",),
        required_not_null_columns=("event_id", "user_id"),
        foreign_keys=(("user_id", "users", "user_id"),),
    ),
    TableSpec(
        table_name="experiments",
        csv_filename="experiments.csv",
        expected_columns=(
            "experiment_id",
            "user_id",
            "experiment_name",
            "experiment_type",
            "hypothesis",
            "success_metric",
            "variant",
            "exposure_timestamp",
            "converted",
            "conversion_event",
            "conversion_timestamp",
            "revenue_generated",
            "device",
            "city_tier",
            "income_segment",
            "experiment_status",
            "statistical_significance",
        ),
        primary_key_columns=("experiment_id", "user_id"),
        required_not_null_columns=("experiment_id", "user_id"),
        foreign_keys=(("user_id", "users", "user_id"),),
    ),
)


class SeedingError(RuntimeError):
    """Raised when preflight checks, bulk import, or validation fail."""


@dataclass
class CsvInspection:
    """Result of streaming CSV discovery and schema verification."""

    spec: TableSpec
    file_path: Path
    file_size_bytes: int
    columns: Tuple[str, ...]
    row_count: int


class _ProgressFileWrapper:
    """Streams a CSV file to psycopg2 COPY while logging periodic byte progress."""

    def __init__(self, file_obj: Any, total_bytes: int, label: str) -> None:
        self._file = file_obj
        self._total = max(total_bytes, 1)
        self._read_bytes = 0
        self._label = label
        self._next_milestone = 25

    def read(self, size: int = -1) -> str:
        chunk = self._file.read(size)
        if chunk:
            self._read_bytes += len(chunk.encode("utf-8"))
            pct = min(100, int((self._read_bytes / self._total) * 100))
            while pct >= self._next_milestone and self._next_milestone <= 100:
                logger.info("  COPY %-18s %3d%%", self._label, self._next_milestone)
                self._next_milestone += 25
        return chunk


def mask_url(url: URL) -> str:
    """Returns a PostgreSQL connection URL with the password masked."""
    return url.render_as_string(hide_password=True)


def resolve_seed_connection_config() -> Dict[str, Any]:
    """
    Resolves database connection settings for bulk seeding.

    Prefers explicit direct Neon URL environment variables (`NEON_DIRECT_URL` or
    `DIRECT_DATABASE_URL`) before falling back to `config.resolve_database_config()`.
    """
    for env_key in ("NEON_DIRECT_URL", "DIRECT_DATABASE_URL"):
        direct_url = os.getenv(env_key)
        if direct_url and direct_url.strip():
            parsed = config._parse_and_validate_database_url(direct_url)
            return {
                "url": parsed,
                "source": env_key.lower(),
                "connect_timeout": config._parse_int_env("DB_CONNECT_TIMEOUT", 15, min_value=1, max_value=120),
                "is_pooled_host": "-pooler." in (parsed.host or "").lower(),
            }

    resolved = config.resolve_database_config()
    parsed = resolved["url"]
    return {
        "url": parsed,
        "source": resolved["source"],
        "connect_timeout": resolved["connect_timeout"],
        "is_pooled_host": "-pooler." in (parsed.host or "").lower(),
    }


def create_seed_engine(conn_cfg: Dict[str, Any]) -> Engine:
    """Creates a minimal-footprint SQLAlchemy Engine dedicated to CLI seeding/validation."""
    return sqlalchemy_create_engine(
        conn_cfg["url"],
        pool_size=1,
        max_overflow=0,
        pool_pre_ping=True,
        pool_recycle=300,
        connect_args={"connect_timeout": conn_cfg["connect_timeout"]},
    )


def inspect_csv_files(data_dir: Path = DEFAULT_DATA_DIR) -> List[CsvInspection]:
    """
    Discovers and validates every expected CSV in `data_dir` in streaming O(1) memory.
    Fails loudly if any expected CSV is missing, unreadable, empty, or has mismatched columns.
    """
    if not data_dir.exists() or not data_dir.is_dir():
        raise SeedingError(f"Synthetic data directory not found: {data_dir}")

    inspections: List[CsvInspection] = []
    for spec in TABLE_SPECS:
        csv_path = data_dir / spec.csv_filename
        if not csv_path.exists() or not csv_path.is_file():
            raise SeedingError(f"Required CSV file is missing: {csv_path}")

        file_size = csv_path.stat().st_size
        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.reader(handle)
            try:
                header = tuple(col.strip() for col in next(reader))
            except StopIteration:
                raise SeedingError(f"CSV file is empty (missing header): {csv_path}") from None

            if header != spec.expected_columns:
                missing_cols = [c for c in spec.expected_columns if c not in header]
                extra_cols = [c for c in header if c not in spec.expected_columns]
                raise SeedingError(
                    f"Column mismatch in {spec.csv_filename} for table '{spec.table_name}'. "
                    f"Missing={missing_cols}, Extra={extra_cols}, "
                    f"Expected={list(spec.expected_columns)}, Found={list(header)}"
                )

            row_count = sum(1 for _ in reader)

        if row_count == 0:
            raise SeedingError(f"CSV file contains 0 data rows: {csv_path}")

        inspections.append(
            CsvInspection(
                spec=spec,
                file_path=csv_path,
                file_size_bytes=file_size,
                columns=header,
                row_count=row_count,
            )
        )

    return inspections


def split_sql_statements(sql_text: str) -> List[str]:
    """Splits a SQL script into non-empty statements, stripping line comments."""
    cleaned_lines = [line for line in sql_text.splitlines() if not line.strip().startswith("--")]
    joined = "\n".join(cleaned_lines)
    return [stmt.strip() for stmt in joined.split(";") if stmt.strip()]


def parse_create_table_statements(schema_sql: str) -> Dict[str, str]:
    """Extracts CREATE TABLE statements keyed by table name from schema.sql."""
    tables: Dict[str, str] = {}
    for stmt in split_sql_statements(schema_sql):
        match = re.match(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([a-zA-Z_][a-zA-Z0-9_]*)", stmt, re.I)
        if match:
            tables[match.group(1).lower()] = stmt
    return tables


def parse_create_index_statements(indexes_sql: str) -> List[Tuple[str, str]]:
    """Extracts (index_name, statement) pairs from indexes.sql."""
    indexes: List[Tuple[str, str]] = []
    for stmt in split_sql_statements(indexes_sql):
        match = re.match(
            r"CREATE\s+(?:UNIQUE\s+)?INDEX\s+(?:IF\s+NOT\s+EXISTS\s+)?([a-zA-Z_][a-zA-Z0-9_]*)",
            stmt,
            re.I,
        )
        if match:
            indexes.append((match.group(1).lower(), stmt))
    return indexes


def _fetch_existing_tables(cursor: Any) -> set:
    cursor.execute(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = 'public' AND table_type = 'BASE TABLE';"
    )
    return {row[0].lower() for row in cursor.fetchall()}


def _fetch_table_columns(cursor: Any, table_name: str) -> Tuple[str, ...]:
    cursor.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = %s ORDER BY ordinal_position;",
        (table_name,),
    )
    return tuple(row[0].lower() for row in cursor.fetchall())


def _fetch_existing_indexes(cursor: Any) -> set:
    cursor.execute("SELECT indexname FROM pg_indexes WHERE schemaname = 'public';")
    return {row[0].lower() for row in cursor.fetchall()}


def _fetch_table_row_count(cursor: Any, table_name: str) -> int:
    cursor.execute(f"SELECT COUNT(*) FROM {table_name};")
    return int(cursor.fetchone()[0])


def _verify_constraints(cursor: Any) -> Dict[str, int]:
    """Counts PK, FK, and CHECK constraints across the five InsightFlow tables."""
    table_names = tuple(spec.table_name for spec in TABLE_SPECS)
    cursor.execute(
        """
        SELECT c.contype, COUNT(*)
        FROM pg_constraint c
        JOIN pg_class t ON c.conrelid = t.oid
        JOIN pg_namespace n ON t.relnamespace = n.oid
        WHERE n.nspname = 'public'
          AND t.relname = ANY(%s)
          AND c.contype IN ('p', 'f', 'c')
        GROUP BY c.contype;
        """,
        (list(table_names),),
    )
    counts = {"p": 0, "f": 0, "c": 0}
    for contype, cnt in cursor.fetchall():
        counts[contype] = int(cnt)
    return counts


def _classify_db_error(exc: Exception) -> str:
    """Produces a sanitized diagnostic message for Neon/PostgreSQL failures."""
    msg = str(exc).lower()
    if "quota" in msg or "disk full" in msg or "exceeded" in msg or "space" in msg:
        return (
            "Database storage or compute quota limit reached. Free space or upgrade Neon tier "
            "before retrying (no destructive workarounds were attempted)."
        )
    if "timeout" in msg or "timed out" in msg:
        return "Database connection or query timed out. Verify Neon compute availability and network access."
    if "password authentication" in msg or "authentication" in msg:
        return "Database authentication failed. Check the configured credentials."
    if "ssl" in msg:
        return "SSL connection failed. Ensure `?sslmode=require` is enabled for Neon."
    return f"PostgreSQL error ({type(exc).__name__}). Check database connectivity and logs."


def check_database_and_files(
    data_dir: Path = DEFAULT_DATA_DIR,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
    indexes_path: Path = DEFAULT_INDEXES_PATH,
    conn_cfg: Optional[Dict[str, Any]] = None,
    engine_factory: Callable[[Dict[str, Any]], Engine] = create_seed_engine,
) -> Dict[str, Any]:
    """
    Executes `--check`: verifies CSVs, schema/index files, DB connectivity, and target table status.
    Makes zero modifications to the database.
    """
    inspections = inspect_csv_files(data_dir)
    if not schema_path.exists():
        raise SeedingError(f"Schema file not found: {schema_path}")
    if not indexes_path.exists():
        raise SeedingError(f"Indexes file not found: {indexes_path}")

    cfg = conn_cfg or resolve_seed_connection_config()
    if cfg["is_pooled_host"]:
        logger.warning(
            "Connected endpoint appears to be a Neon pooled host (-pooler). "
            "Prefer a direct Neon connection string (NEON_DIRECT_URL) for bulk COPY operations."
        )

    logger.info("Testing database connectivity (source=%s, target=%s)...", cfg["source"], mask_url(cfg["url"]))
    engine = engine_factory(cfg)
    raw_conn = None
    try:
        raw_conn = engine.raw_connection()
        with raw_conn.cursor() as cur:
            cur.execute("SELECT 1, version();")
            _, pg_version = cur.fetchone()
            existing_tables = _fetch_existing_tables(cur)
            existing_indexes = _fetch_existing_indexes(cur)

            table_statuses: List[Dict[str, Any]] = []
            for item in inspections:
                tbl = item.spec.table_name
                exists = tbl in existing_tables
                row_count = _fetch_table_row_count(cur, tbl) if exists else 0
                db_cols = _fetch_table_columns(cur, tbl) if exists else ()
                cols_match = (db_cols == item.spec.expected_columns) if exists else True
                if exists and not cols_match:
                    raise SeedingError(
                        f"Existing table '{tbl}' columns {list(db_cols)} do not match "
                        f"expected schema {list(item.spec.expected_columns)}."
                    )
                table_statuses.append(
                    {
                        "table": tbl,
                        "csv": item.spec.csv_filename,
                        "csv_rows": item.row_count,
                        "exists": exists,
                        "db_rows": row_count,
                        "columns_compatible": cols_match,
                    }
                )

            constraints = _verify_constraints(cur) if all(s["exists"] for s in table_statuses) else {}
    except SeedingError:
        raise
    except (SQLAlchemyError, Exception) as exc:
        raise SeedingError(_classify_db_error(exc)) from None
    finally:
        if raw_conn is not None:
            raw_conn.close()
        engine.dispose()

    non_empty = [s for s in table_statuses if s["db_rows"] > 0]
    return {
        "connection_ok": True,
        "source": cfg["source"],
        "masked_target": mask_url(cfg["url"]),
        "is_pooled_host": cfg["is_pooled_host"],
        "pg_version": pg_version,
        "table_statuses": table_statuses,
        "existing_indexes_count": len(existing_indexes),
        "constraints": constraints,
        "ready_for_seed": len(non_empty) == 0,
        "non_empty_tables": [s["table"] for s in non_empty],
    }


def run_dry_run(
    data_dir: Path = DEFAULT_DATA_DIR,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
    indexes_path: Path = DEFAULT_INDEXES_PATH,
) -> Dict[str, Any]:
    """
    Executes `--dry-run`: inspects CSVs and SQL DDL and prints the exact import plan
    without connecting destructively or modifying any database state.
    """
    inspections = inspect_csv_files(data_dir)
    if not schema_path.exists():
        raise SeedingError(f"Schema file not found: {schema_path}")
    if not indexes_path.exists():
        raise SeedingError(f"Indexes file not found: {indexes_path}")

    indexes = parse_create_index_statements(indexes_path.read_text(encoding="utf-8"))
    total_rows = sum(item.row_count for item in inspections)
    total_bytes = sum(item.file_size_bytes for item in inspections)

    plan = []
    for order, item in enumerate(inspections, start=1):
        plan.append(
            {
                "order": order,
                "csv_filename": item.spec.csv_filename,
                "table_name": item.spec.table_name,
                "expected_rows": item.row_count,
                "size_mb": round(item.file_size_bytes / (1024 * 1024), 2),
                "columns": len(item.columns),
                "foreign_keys": [fk[1] for fk in item.spec.foreign_keys],
            }
        )

    return {
        "mode": "dry-run",
        "schema_file": str(schema_path),
        "indexes_file": str(indexes_path),
        "planned_indexes": [idx[0] for idx in indexes],
        "plan": plan,
        "total_source_rows": total_rows,
        "total_size_mb": round(total_bytes / (1024 * 1024), 2),
    }


def validate_database(
    data_dir: Path = DEFAULT_DATA_DIR,
    indexes_path: Path = DEFAULT_INDEXES_PATH,
    conn_cfg: Optional[Dict[str, Any]] = None,
    engine_factory: Callable[[Dict[str, Any]], Engine] = create_seed_engine,
) -> Dict[str, Any]:
    """
    Executes `--validate`: checks row counts, PK uniqueness, FK integrity,
    required NOT NULL fields, indexes, and ANALYZE statistics against source CSVs.
    """
    inspections = inspect_csv_files(data_dir)
    if not indexes_path.exists():
        raise SeedingError(f"Indexes file not found: {indexes_path}")
    expected_indexes = [name for name, _ in parse_create_index_statements(indexes_path.read_text(encoding="utf-8"))]

    cfg = conn_cfg or resolve_seed_connection_config()
    engine = engine_factory(cfg)
    raw_conn = None
    table_reports: List[Dict[str, Any]] = []
    all_valid = True

    try:
        raw_conn = engine.raw_connection()
        with raw_conn.cursor() as cur:
            cur.execute("SELECT 1;")
            existing_tables = _fetch_existing_tables(cur)
            existing_indexes = _fetch_existing_indexes(cur)

            for item in inspections:
                spec = item.spec
                tbl = spec.table_name
                if tbl not in existing_tables:
                    all_valid = False
                    table_reports.append(
                        {
                            "table": tbl,
                            "csv": spec.csv_filename,
                            "expected_rows": item.row_count,
                            "actual_rows": 0,
                            "row_diff": -item.row_count,
                            "pk_unique": False,
                            "fk_valid": False,
                            "nulls_valid": False,
                            "status": "MISSING_TABLE",
                        }
                    )
                    continue

                actual_rows = _fetch_table_row_count(cur, tbl)
                row_diff = actual_rows - item.row_count

                # Primary-key uniqueness check
                pk_cols_sql = ", ".join(spec.primary_key_columns)
                cur.execute(
                    f"SELECT COUNT(*) FROM (SELECT 1 FROM {tbl} GROUP BY {pk_cols_sql} HAVING COUNT(*) > 1) dup;"
                )
                pk_duplicates = int(cur.fetchone()[0])
                pk_unique = pk_duplicates == 0

                # Foreign-key integrity check
                fk_orphans = 0
                for col, ref_tbl, ref_col in spec.foreign_keys:
                    cur.execute(
                        f"SELECT COUNT(*) FROM {tbl} c "
                        f"LEFT JOIN {ref_tbl} p ON c.{col} = p.{ref_col} "
                        f"WHERE c.{col} IS NOT NULL AND p.{ref_col} IS NULL;"
                    )
                    fk_orphans += int(cur.fetchone()[0])
                fk_valid = fk_orphans == 0

                # Required NOT NULL field checks
                null_violations = 0
                for req_col in spec.required_not_null_columns:
                    cur.execute(f"SELECT COUNT(*) FROM {tbl} WHERE {req_col} IS NULL;")
                    null_violations += int(cur.fetchone()[0])
                nulls_valid = null_violations == 0

                row_ok = row_diff == 0 and pk_unique and fk_valid and nulls_valid
                if not row_ok:
                    all_valid = False

                table_reports.append(
                    {
                        "table": tbl,
                        "csv": spec.csv_filename,
                        "expected_rows": item.row_count,
                        "actual_rows": actual_rows,
                        "row_diff": row_diff,
                        "pk_unique": pk_unique,
                        "fk_valid": fk_valid,
                        "nulls_valid": nulls_valid,
                        "status": "PASS" if row_ok else "FAIL",
                    }
                )

            missing_indexes = [idx for idx in expected_indexes if idx not in existing_indexes]
            if missing_indexes:
                all_valid = False

            cur.execute(
                "SELECT relname, last_analyze FROM pg_stat_user_tables "
                "WHERE schemaname = 'public' AND relname = ANY(%s);",
                ([s.table_name for s in TABLE_SPECS],),
            )
            analyze_stats = {row[0]: row[1] is not None for row in cur.fetchall()}
    except SeedingError:
        raise
    except (SQLAlchemyError, Exception) as exc:
        raise SeedingError(_classify_db_error(exc)) from None
    finally:
        if raw_conn is not None:
            raw_conn.close()
        engine.dispose()

    return {
        "connection_ok": True,
        "valid": all_valid,
        "tables": table_reports,
        "total_source_rows": sum(r["expected_rows"] for r in table_reports),
        "total_imported_rows": sum(r["actual_rows"] for r in table_reports),
        "missing_indexes": missing_indexes,
        "indexes_ok": len(missing_indexes) == 0,
        "analyze_stats": analyze_stats,
    }


def seed_database(
    data_dir: Path = DEFAULT_DATA_DIR,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
    indexes_path: Path = DEFAULT_INDEXES_PATH,
    conn_cfg: Optional[Dict[str, Any]] = None,
    engine_factory: Callable[[Dict[str, Any]], Engine] = create_seed_engine,
) -> Dict[str, Any]:
    """
    Executes `--seed`:
      1. Inspects CSVs and verifies target tables are empty (refuses duplicate imports).
      2. Applies missing tables from `sql/schema.sql` and verifies constraints.
      3. Streams all CSVs via `COPY FROM STDIN` in FK dependency order inside one transaction.
      4. Applies missing indexes from `sql/indexes.sql`.
      5. Runs `ANALYZE` on all imported tables.
      6. Validates imported data against source CSVs.
    """
    start_time = time.time()
    inspections = inspect_csv_files(data_dir)
    if not schema_path.exists():
        raise SeedingError(f"Schema file not found: {schema_path}")
    if not indexes_path.exists():
        raise SeedingError(f"Indexes file not found: {indexes_path}")

    schema_tables = parse_create_table_statements(schema_path.read_text(encoding="utf-8"))
    index_stmts = parse_create_index_statements(indexes_path.read_text(encoding="utf-8"))

    cfg = conn_cfg or resolve_seed_connection_config()
    if cfg["is_pooled_host"]:
        logger.warning(
            "Target uses a Neon pooled (-pooler) endpoint. Direct connection (NEON_DIRECT_URL) "
            "is strongly recommended for bulk COPY imports."
        )

    logger.info("Connecting to PostgreSQL (source=%s, target=%s)...", cfg["source"], mask_url(cfg["url"]))
    engine = engine_factory(cfg)
    raw_conn = None
    in_data_tx = False
    current_step = "connection_test"

    try:
        raw_conn = engine.raw_connection()
        raw_conn.autocommit = False

        # Step 1 & 2: Connection check + safety check on existing data
        with raw_conn.cursor() as cur:
            cur.execute("SELECT 1;")
            existing_tables = _fetch_existing_tables(cur)
            populated = []
            for item in inspections:
                tbl = item.spec.table_name
                if tbl in existing_tables:
                    cnt = _fetch_table_row_count(cur, tbl)
                    if cnt > 0:
                        populated.append(f"{tbl} ({cnt:,} rows)")

            if populated:
                raise SeedingError(
                    "Refusing to seed: target tables already contain data: "
                    f"{', '.join(populated)}. No tables were dropped, truncated, or modified."
                )

            # Step 3: Apply schema for any missing tables in FK order
            current_step = "apply_schema"
            for spec in TABLE_SPECS:
                if spec.table_name not in existing_tables:
                    stmt = schema_tables.get(spec.table_name)
                    if not stmt:
                        raise SeedingError(f"CREATE TABLE definition for '{spec.table_name}' not found in {schema_path}.")
                    logger.info("Creating table '%s'...", spec.table_name)
                    cur.execute(stmt)

            # Verify expected tables and constraints exist
            current_step = "verify_schema_constraints"
            after_tables = _fetch_existing_tables(cur)
            missing_tables = [s.table_name for s in TABLE_SPECS if s.table_name not in after_tables]
            if missing_tables:
                raise SeedingError(f"Schema verification failed; missing tables: {missing_tables}")

            constraints = _verify_constraints(cur)
            if constraints.get("p", 0) < 5 or constraints.get("f", 0) < 4:
                raise SeedingError(f"Expected PK/FK constraints missing after schema apply: {constraints}")

            # Step 4: Bulk COPY FROM STDIN in FK dependency order
            in_data_tx = True
            for item in inspections:
                spec = item.spec
                current_step = f"copy_{spec.table_name}"
                col_list = ", ".join(item.columns)
                copy_sql = (
                    f"COPY {spec.table_name} ({col_list}) "
                    "FROM STDIN WITH (FORMAT csv, HEADER true, NULL '');"
                )
                logger.info(
                    "Streaming %s (%s rows, %.2f MB) into '%s'...",
                    spec.csv_filename,
                    f"{item.row_count:,}",
                    item.file_size_bytes / (1024 * 1024),
                    spec.table_name,
                )
                with item.file_path.open("r", encoding="utf-8", newline="") as csv_handle:
                    stream = _ProgressFileWrapper(csv_handle, item.file_size_bytes, spec.table_name)
                    cur.copy_expert(copy_sql, stream)

        raw_conn.commit()
        in_data_tx = False
        logger.info("All 5 CSV datasets committed successfully.")

        # Step 5: Apply indexes after bulk load
        current_step = "apply_indexes"
        created_indexes: List[str] = []
        with raw_conn.cursor() as cur:
            existing_indexes = _fetch_existing_indexes(cur)
            for idx_name, idx_stmt in index_stmts:
                if idx_name not in existing_indexes:
                    logger.info("Creating index '%s'...", idx_name)
                    cur.execute(idx_stmt)
                    created_indexes.append(idx_name)
        raw_conn.commit()

        # Step 6: Run ANALYZE on imported tables
        current_step = "analyze_tables"
        raw_conn.autocommit = True
        with raw_conn.cursor() as cur:
            for spec in TABLE_SPECS:
                logger.info("Running ANALYZE on '%s'...", spec.table_name)
                cur.execute(f"ANALYZE {spec.table_name};")
        analyze_status = "COMPLETE"

    except SeedingError:
        if raw_conn is not None and in_data_tx:
            raw_conn.rollback()
            logger.error("Operation failed at step '%s'. Active data transaction rolled back cleanly.", current_step)
        raise
    except (SQLAlchemyError, Exception) as exc:
        rolled_back = False
        if raw_conn is not None:
            try:
                raw_conn.rollback()
                rolled_back = True
            except Exception:
                rolled_back = False
        diag = _classify_db_error(exc)
        rb_msg = "Transaction rolled back cleanly." if rolled_back else "Transaction rollback status uncertain."
        raise SeedingError(f"Seeding failed at step '{current_step}': {diag} ({rb_msg})") from None
    finally:
        if raw_conn is not None:
            raw_conn.close()
        engine.dispose()

    # Step 7: Post-import validation
    validation = validate_database(
        data_dir=data_dir,
        indexes_path=indexes_path,
        conn_cfg=cfg,
        engine_factory=engine_factory,
    )
    duration = round(time.time() - start_time, 2)
    validation["duration_seconds"] = duration
    validation["created_indexes"] = created_indexes
    validation["analyze_status"] = analyze_status

    if not validation["valid"]:
        raise SeedingError("Post-import validation failed. See validation report for details.")

    return validation


def print_check_report(report: Dict[str, Any]) -> None:
    print("\n=== InsightFlow Neon Preflight Check ===")
    print(f"Connection Status : OK ({report['source']})")
    print(f"Target Endpoint   : {report['masked_target']}")
    print(f"Pooled Host Warn  : {'YES (prefer NEON_DIRECT_URL for COPY)' if report['is_pooled_host'] else 'NO'}")
    print(f"Existing Indexes  : {report['existing_indexes_count']}")
    print(f"Ready to Seed     : {'YES' if report['ready_for_seed'] else 'NO (non-empty: ' + ', '.join(report['non_empty_tables']) + ')'}")
    print("\nTable Status:")
    print(f"{'Table':<18} {'CSV Source':<22} {'CSV Rows':>10} {'Exists':>8} {'DB Rows':>10}")
    print("-" * 74)
    for row in report["table_statuses"]:
        print(
            f"{row['table']:<18} {row['csv']:<22} {row['csv_rows']:>10,} "
            f"{str(row['exists']):>8} {row['db_rows']:>10,}"
        )


def print_dry_run_report(plan: Dict[str, Any]) -> None:
    print("\n=== InsightFlow Seeding Dry-Run Plan (No Database Changes) ===")
    print(f"Schema DDL        : {plan['schema_file']}")
    print(f"Indexes DDL       : {plan['indexes_file']} ({len(plan['planned_indexes'])} indexes)")
    print(f"Total Source Rows : {plan['total_source_rows']:,}")
    print(f"Total CSV Size    : {plan['total_size_mb']:.2f} MB")
    print("\nPlanned Insertion Order (Foreign-Key Safe):")
    print(f"{'#':<3} {'CSV File':<22} {'Target Table':<18} {'Rows':>10} {'Size (MB)':>10} {'Cols':>6} {'Depends On'}")
    print("-" * 86)
    for item in plan["plan"]:
        deps = ", ".join(item["foreign_keys"]) if item["foreign_keys"] else "-"
        print(
            f"{item['order']:<3} {item['csv_filename']:<22} {item['table_name']:<18} "
            f"{item['expected_rows']:>10,} {item['size_mb']:>10.2f} {item['columns']:>6} {deps}"
        )


def print_validation_report(report: Dict[str, Any], header: str = "InsightFlow Validation Report") -> None:
    print(f"\n=== {header} ===")
    print(f"Database Connection : {'OK' if report['connection_ok'] else 'FAILED'}")
    print(f"Index Creation      : {'OK' if report['indexes_ok'] else 'MISSING ' + ', '.join(report['missing_indexes'])}")
    analyze_all = all(report.get("analyze_stats", {}).values()) if report.get("analyze_stats") else False
    print(f"ANALYZE Status      : {report.get('analyze_status', 'COMPLETE' if analyze_all else 'INCOMPLETE')}")
    if "duration_seconds" in report:
        print(f"Total Duration      : {report['duration_seconds']:.2f}s")
    print(f"Total Source Rows   : {report['total_source_rows']:,}")
    print(f"Total Imported Rows : {report['total_imported_rows']:,}")
    print(f"Overall Status      : {'PASS' if report['valid'] else 'FAIL'}")
    print("\nPer-Table Validation:")
    print(
        f"{'Table':<18} {'CSV Source':<22} {'Expected':>10} {'Actual':>10} {'Diff':>8} "
        f"{'PK':>5} {'FK':>5} {'Nulls':>6} {'Status'}"
    )
    print("-" * 102)
    for row in report["tables"]:
        print(
            f"{row['table']:<18} {row['csv']:<22} {row['expected_rows']:>10,} {row['actual_rows']:>10,} "
            f"{row['row_diff']:>+8,} {str(row['pk_unique']):>5} {str(row['fk_valid']):>5} "
            f"{str(row['nulls_valid']):>6} {row['status']}"
        )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Provision Neon PostgreSQL schema, bulk-load synthetic CSVs, and validate InsightFlow data."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="Verify DB connectivity, CSVs, schema, and empty state.")
    group.add_argument("--dry-run", action="store_true", help="Display planned import order, mappings, and counts.")
    group.add_argument("--seed", action="store_true", help="Execute schema creation, COPY import, indexes, and validation.")
    group.add_argument("--validate", action="store_true", help="Validate imported PostgreSQL data against CSVs.")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if not (args.check or args.dry_run or args.seed or args.validate):
        parser.print_help()
        return 0

    try:
        if args.dry_run:
            plan = run_dry_run()
            print_dry_run_report(plan)
            return 0
        if args.check:
            report = check_database_and_files()
            print_check_report(report)
            return 0
        if args.seed:
            report = seed_database()
            print_validation_report(report, header="InsightFlow Neon Import & Validation Report")
            return 0 if report["valid"] else 1
        if args.validate:
            report = validate_database()
            print_validation_report(report, header="InsightFlow Neon Validation Report")
            return 0 if report["valid"] else 1
    except (SeedingError, DatabaseConfigError) as exc:
        logger.error("FAILED: %s", exc)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
