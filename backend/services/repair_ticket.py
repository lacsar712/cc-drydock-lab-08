"""修复工单 service."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one
from services.defect_triage import list_defects


def list_work_orders(ship_id: int | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        sql = """
        SELECT w.*, s.ship_name, d.defect_code, d.grade
        FROM repair_work_orders w
        JOIN ships s ON s.id = w.ship_id
        LEFT JOIN defect_grades d ON d.id = w.defect_id
        """
        if ship_id:
            return fetch_all(conn, sql + " WHERE w.ship_id = ? ORDER BY w.id DESC", (ship_id,))
        return fetch_all(conn, sql + " ORDER BY w.id DESC")


def open_work_order(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        wid = execute(
            conn,
            """
            INSERT INTO repair_work_orders
            (ship_id, wo_no, defect_id, trade, scope_text, status, dispatcher, started_at, closed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(payload["ship_id"]),
                payload["wo_no"],
                payload.get("defect_id"),
                payload["trade"],
                payload["scope_text"],
                payload.get("status", "待派发"),
                actor,
                payload.get("started_at"),
                None,
            ),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "open", "repair_work_orders", wid, payload["wo_no"], now),
        )
    rows = list_work_orders()
    return next((r for r in rows if r["id"] == wid), {})


def close_work_order(wo_id: int, actor: str) -> dict[str, Any] | None:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        execute(
            conn,
            """
            UPDATE repair_work_orders
            SET status = '已关闭', closed_at = ?
            WHERE id = ?
            """,
            (now, wo_id),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "close", "repair_work_orders", wo_id, "已关闭", now),
        )
        return fetch_one(conn, "SELECT * FROM repair_work_orders WHERE id = ?", (wo_id,))


def pending_defects_for_wo() -> list[dict[str, Any]]:
    confirmed = [d for d in list_defects() if d.get("status") == "已确认"]
    return confirmed


def berth_gate_for_ship(ship_id: int) -> dict[str, Any]:
    """工单侧坞位闸读（drydock-08）：按船读正式占用与争坞旁影，两轨分开。

    进坞回执与坞位灯各看各的：本函数只回答「该船在其申请坞位上是
    正式占坑者还是争坞败席」，争坞影不会被读成正式占用假绿。
    """
    with connect() as conn:
        app = fetch_one(
            conn,
            """
            SELECT * FROM dock_applications
            WHERE ship_id = ? ORDER BY id DESC LIMIT 1
            """,
            (ship_id,),
        )
        if not app:
            return {
                "ship_id": ship_id,
                "berth_code": None,
                "is_formal_occupant": False,
                "has_contention": False,
                "lamp": "无申请白灯",
            }
        berth_code = app["planned_berth"]
        formal = fetch_one(
            conn,
            """
            SELECT * FROM berth_occupations
            WHERE berth_code = ? AND released_at IS NULL
            """,
            (berth_code,),
        )
        shadow = fetch_one(
            conn,
            """
            SELECT COUNT(*) AS n FROM berth_contention_ledger
            WHERE berth_code = ? AND ship_id = ?
            """,
            (berth_code, ship_id),
        )
        is_formal = bool(formal and int(formal["ship_id"]) == int(ship_id))
        has_contention = bool(shadow and int(shadow["n"]) > 0)
        if is_formal and has_contention:
            lamp = "争坞黄灯"
        elif is_formal:
            lamp = "单占绿灯"
        elif has_contention:
            lamp = "争坞红灯"
        else:
            lamp = "待占白灯"
        return {
            "ship_id": ship_id,
            "berth_code": berth_code,
            "is_formal_occupant": is_formal,
            "has_contention": has_contention,
            "lamp": lamp,
        }