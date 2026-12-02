"""进坞申请 service."""
from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one
from services.ship_registry import get_ship

# drydock-08 同坞位互斥占坑闸：进坞即占坑，出坞/终态即释放。
OCCUPYING_STATUS = "进坞中"
RELEASE_STATUSES = {"已出坞", "已取消", "已撤单"}


def list_applications(ship_id: int | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        base = """
        SELECT a.*, s.ship_name, s.imo_code
        FROM dock_applications a
        JOIN ships s ON s.id = a.ship_id
        """
        if ship_id:
            return fetch_all(conn, base + " WHERE a.ship_id = ? ORDER BY a.id DESC", (ship_id,))
        return fetch_all(conn, base + " ORDER BY a.id DESC")


def formal_berth_occupants(berth_code: str) -> list[dict[str, Any]]:
    """正式单占集合：只读出账正式占用，争坞旁影永不并入。"""
    with connect() as conn:
        return fetch_all(
            conn,
            """
            SELECT * FROM berth_occupations
            WHERE berth_code = ? AND released_at IS NULL
            ORDER BY occupied_at
            """,
            (berth_code,),
        )


def list_contention_records(berth_code: str | None = None) -> list[dict[str, Any]]:
    """争坞旁路账册：占坑败绩只追加留痕，供总览/坞位灯读旁路指纹集。"""
    with connect() as conn:
        if berth_code:
            return fetch_all(
                conn,
                "SELECT * FROM berth_contention_ledger WHERE berth_code = ? ORDER BY id DESC",
                (berth_code,),
            )
        return fetch_all(conn, "SELECT * FROM berth_contention_ledger ORDER BY id DESC")


def release_berth_for_application(conn: sqlite3.Connection, app_id: int, now: str) -> None:
    """终态释放锁键，腾出坞位给后续申请（锁键记录本身保留，不回刷历史）。"""
    execute(
        conn,
        """
        UPDATE berth_occupations
        SET released_at = ?, active_key = NULL
        WHERE application_id = ? AND active_key IS NOT NULL
        """,
        (now, app_id),
    )


def _record_contention(
    conn: sqlite3.Connection,
    *,
    berth_code: str,
    application_id: int,
    ship_id: int,
    contender: str,
    reason: str,
    now: str,
) -> None:
    execute(
        conn,
        """
        INSERT INTO berth_contention_ledger
        (berth_code, application_id, ship_id, contender, reason, recorded_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (berth_code, application_id, ship_id, contender, reason, now),
    )


def create_application(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    ship = get_ship(int(payload["ship_id"]))
    if not ship:
        raise ValueError("船舶不存在")
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        aid = execute(
            conn,
            """
            INSERT INTO dock_applications
            (ship_id, apply_no, planned_berth, planned_start, planned_end,
             priority, status, applicant, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(payload["ship_id"]),
                payload["apply_no"],
                payload["planned_berth"],
                payload["planned_start"],
                payload["planned_end"],
                payload.get("priority", "普通"),
                payload.get("status", "待排坞"),
                actor,
                now,
            ),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "create", "dock_applications", aid, payload["apply_no"], now),
        )
    rows = list_applications()
    return next((r for r in rows if r["id"] == aid), {})


def advance_application(app_id: int, new_status: str, actor: str) -> dict[str, Any] | None:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    # drydock-08：占坑败绩要落旁路账册后再抛错，故手动控提交，避免被上下文回滚带走。
    with connect(commit_on_exit=False) as conn:
        app = fetch_one(conn, "SELECT * FROM dock_applications WHERE id = ?", (app_id,))
        if not app:
            conn.rollback()
            raise ValueError("进坞申请不存在")
        berth_code = app["planned_berth"]
        ship_id = int(app["ship_id"])

        if new_status in RELEASE_STATUSES:
            # 出坞/撤单：释放同事务锁键，不产生争坞影。
            execute(
                conn,
                "UPDATE dock_applications SET status = ? WHERE id = ?",
                (new_status, app_id),
            )
            release_berth_for_application(conn, app_id, now)
            execute(
                conn,
                "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
                (actor, "advance", "dock_applications", app_id, new_status, now),
            )
            conn.commit()
        elif new_status == OCCUPYING_STATUS:
            # 同坞位互斥占坑闸：单事务先查正式单占集合，再以唯一锁键兜底竞态。
            holder = fetch_one(
                conn,
                """
                SELECT * FROM berth_occupations
                WHERE berth_code = ? AND released_at IS NULL
                """,
                (berth_code,),
            )
            if holder is not None:
                reason = (
                    f"占坑失败：坞位「{berth_code}」已被申请ID {holder['application_id']}"
                    f"（船ID {holder['ship_id']}）正式占用，同坞位互斥闸禁止重复占坑"
                )
                _record_contention(
                    conn,
                    berth_code=berth_code,
                    application_id=app_id,
                    ship_id=ship_id,
                    contender=actor,
                    reason=reason,
                    now=now,
                )
                execute(
                    conn,
                    "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
                    (actor, "berth_blocked", "dock_applications", app_id, reason, now),
                )
                conn.commit()  # 败绩留痕先落盘，再向调用方抛中文回执。
                raise ValueError(reason)

            try:
                execute(
                    conn,
                    """
                    INSERT INTO berth_occupations
                    (berth_code, active_key, application_id, ship_id, occupied_by,
                     occupied_at, released_at)
                    VALUES (?, ?, ?, ?, ?, ?, NULL)
                    """,
                    (berth_code, berth_code, app_id, ship_id, actor, now),
                )
            except sqlite3.IntegrityError:
                # 两路同刻抢注：唯一锁键裁决，败席争坞影沉旁路账册。
                reason = (
                    f"占坑失败：坞位「{berth_code}」互斥锁键已被他席抢占，"
                    "同坞位双申请禁止静默双成"
                )
                _record_contention(
                    conn,
                    berth_code=berth_code,
                    application_id=app_id,
                    ship_id=ship_id,
                    contender=actor,
                    reason=reason,
                    now=now,
                )
                execute(
                    conn,
                    "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
                    (actor, "berth_blocked", "dock_applications", app_id, reason, now),
                )
                conn.commit()
                raise ValueError(reason)

            execute(
                conn,
                "UPDATE dock_applications SET status = ? WHERE id = ?",
                (new_status, app_id),
            )
            execute(
                conn,
                "UPDATE ships SET dock_status = '坞内检修' WHERE id = ?",
                (ship_id,),
            )
            execute(
                conn,
                "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
                (actor, "advance", "dock_applications", app_id, new_status, now),
            )
            conn.commit()
        else:
            execute(
                conn,
                "UPDATE dock_applications SET status = ? WHERE id = ?",
                (new_status, app_id),
            )
            execute(
                conn,
                "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
                (actor, "advance", "dock_applications", app_id, new_status, now),
            )
            conn.commit()
    with connect() as conn:
        return fetch_one(
            conn,
            """
            SELECT a.*, s.ship_name FROM dock_applications a
            JOIN ships s ON s.id = a.ship_id WHERE a.id = ?
            """,
            (app_id,),
        )