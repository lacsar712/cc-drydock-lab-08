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
    verdict TEXT NOT NULL
);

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

-- drydock-08 同坞位互斥占坑闸：正式单占集合（锁键冻结，拒回刷）。
-- 活动锁键 active_key 部分唯一索引即互斥锁：同坞位同刻只准一席正式进坞；
-- 出坞释放后 active_key 置 NULL，历史占用行保留但不再参与互斥，坞位可再占。
CREATE TABLE IF NOT EXISTS berth_occupations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    berth_code TEXT NOT NULL,
    active_key TEXT,
    application_id INTEGER NOT NULL REFERENCES dock_applications(id),
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    occupied_by TEXT NOT NULL,
    occupied_at TEXT NOT NULL,
    released_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_berth_occupations_active
    ON berth_occupations(active_key) WHERE active_key IS NOT NULL;

-- drydock-08 争坞旁影：坞旁旁路账册，只追加不回刷。
-- 占坑败绩中文留痕，双绿影沉此账，绝不并入正式单占集合。
CREATE TABLE IF NOT EXISTS berth_contention_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    berth_code TEXT NOT NULL,
    application_id INTEGER NOT NULL,
    ship_id INTEGER NOT NULL,
    contender TEXT NOT NULL,
    reason TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_contention_berth
    ON berth_contention_ledger(berth_code);
"""


def ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {k: row[k] for k in row.keys()}


@contextmanager
def connect(commit_on_exit: bool = True) -> Iterator[sqlite3.Connection]:
    ensure_data_dir()
    conn = sqlite3.connect(str(DB_PATH), timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    # drydock-08：并发争坞写冲突时等待而非立刻 OperationalError，由唯一锁键裁决胜负。
    conn.execute("PRAGMA busy_timeout = 5000")
    try:
        yield conn
        if commit_on_exit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_schema() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA_SQL)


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