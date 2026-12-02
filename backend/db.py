"""SQLite connection and schema helpers for 坞检台."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

DATA_DIR = Path(os.environ.get("DRYDOCK_DATA", "/data"))
DB_PATH = DATA_DIR / "drydock.sqlite3"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS ships (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    imo_code TEXT NOT NULL UNIQUE,
    ship_name TEXT NOT NULL,
    ship_type TEXT NOT NULL,
    gross_tonnage REAL NOT NULL,
    flag_state TEXT NOT NULL,
    dock_status TEXT NOT NULL DEFAULT '在港待坞',
    last_drydock_at TEXT,
    notes TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dock_applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    apply_no TEXT NOT NULL UNIQUE,
    planned_berth TEXT NOT NULL,
    planned_start TEXT NOT NULL,
    planned_end TEXT NOT NULL,
    priority TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '待排坞',
    applicant TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS thickness_readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    zone_code TEXT NOT NULL,
    plate_side TEXT NOT NULL,
    reading_mm REAL NOT NULL,
    min_allow_mm REAL NOT NULL,
    gauge_serial TEXT,
    taken_at TEXT NOT NULL,
    measured_by TEXT NOT NULL,
    verdict TEXT NOT NULL,
    occupancy_key TEXT,
    berth_key TEXT,
    gate_state TEXT NOT NULL DEFAULT '未排坞禁测厚'
);

CREATE TABLE IF NOT EXISTS dock_occupancy_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    app_id INTEGER NOT NULL REFERENCES dock_applications(id),
    berth_key TEXT NOT NULL,
    occupancy_key TEXT NOT NULL UNIQUE,
    gate_state TEXT NOT NULL DEFAULT '已排坞可测厚',
    sealed_at TEXT NOT NULL,
    released_at TEXT,
    replay_locked INTEGER NOT NULL DEFAULT 1
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_dock_occ_active_berth
    ON dock_occupancy_snapshots(berth_key) WHERE released_at IS NULL;

CREATE TRIGGER IF NOT EXISTS trg_dock_occ_no_replay
BEFORE UPDATE OF occupancy_key, berth_key, app_id, ship_id, sealed_at
ON dock_occupancy_snapshots
WHEN OLD.replay_locked = 1
BEGIN
    SELECT RAISE(ABORT, '坞检快照已封存，拒绝回刷');
END;

CREATE TABLE IF NOT EXISTS defect_grades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    defect_code TEXT NOT NULL,
    location TEXT NOT NULL,
    grade TEXT NOT NULL,
    description TEXT NOT NULL,
    linked_reading_id INTEGER REFERENCES thickness_readings(id),
    status TEXT NOT NULL DEFAULT '待复核',
    graded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS repair_work_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    wo_no TEXT NOT NULL UNIQUE,
    defect_id INTEGER REFERENCES defect_grades(id),
    trade TEXT NOT NULL,
    scope_text TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '待派发',
    dispatcher TEXT,
    started_at TEXT,
    closed_at TEXT
);

CREATE TABLE IF NOT EXISTS seaworth_certificates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    cert_no TEXT NOT NULL UNIQUE,
    cert_kind TEXT NOT NULL,
    issued_at TEXT,
    issued_by TEXT,
    void_reason TEXT,
    superseded_by INTEGER REFERENCES seaworth_certificates(id),
    status TEXT NOT NULL DEFAULT '草案',
    remarks TEXT
);

CREATE TABLE IF NOT EXISTS detention_vault (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    vault_tag TEXT NOT NULL UNIQUE,
    reason TEXT NOT NULL,
    held_items TEXT NOT NULL,
    placed_at TEXT NOT NULL,
    released_at TEXT,
    status TEXT NOT NULL DEFAULT '扣留中'
);

CREATE TABLE IF NOT EXISTS exit_surveys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    survey_no TEXT NOT NULL UNIQUE,
    checklist_json TEXT NOT NULL,
    result TEXT NOT NULL DEFAULT '待贯验',
    surveyed_by TEXT,
    surveyed_at TEXT,
    gate_clearance TEXT NOT NULL DEFAULT '未放行'
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    entity TEXT NOT NULL,
    entity_id INTEGER,
    detail TEXT,
    created_at TEXT NOT NULL
);
"""


def ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {k: row[k] for k in row.keys()}


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    ensure_data_dir()
    conn = sqlite3.connect(str(DB_PATH), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_schema() -> None:
    with connect() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA_SQL)
        _migrate_thickness_columns(conn)


def _column_names(conn: sqlite3.Connection, table: str) -> set[str]:
    cur = conn.execute(f"PRAGMA table_info({table})")
    return {str(row["name"]) for row in cur.fetchall()}


def _migrate_thickness_columns(conn: sqlite3.Connection) -> None:
    """旧库补列；缺省闸态取「未排坞禁测厚」，避免历史行被洗成可测. """
    cols = _column_names(conn, "thickness_readings")
    additions = {
        "occupancy_key": "TEXT",
        "berth_key": "TEXT",
        "gate_state": "TEXT NOT NULL DEFAULT '未排坞禁测厚'",
    }
    for name, ddl in additions.items():
        if name not in cols:
            conn.execute(f"ALTER TABLE thickness_readings ADD COLUMN {name} {ddl}")


def fetch_all(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    cur = conn.execute(sql, params)
    return [row_to_dict(r) for r in cur.fetchall()]


def fetch_one(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> dict[str, Any] | None:
    cur = conn.execute(sql, params)
    row = cur.fetchone()
    return row_to_dict(row) if row else None


def execute(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> int:
    cur = conn.execute(sql, params)
    return int(cur.lastrowid or 0)