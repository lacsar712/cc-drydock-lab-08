"""船名册 service."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one


def list_ships(status: str | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        if status:
            return fetch_all(
                conn,
                "SELECT * FROM ships WHERE dock_status = ? ORDER BY ship_name",
                (status,),
            )
        return fetch_all(conn, "SELECT * FROM ships ORDER BY ship_name")


def get_ship(ship_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        return fetch_one(conn, "SELECT * FROM ships WHERE id = ?", (ship_id,))


def create_ship(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        sid = execute(
            conn,
            """
            INSERT INTO ships (imo_code, ship_name, ship_type, gross_tonnage, flag_state,
                               dock_status, last_drydock_at, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload["imo_code"],
                payload["ship_name"],
                payload["ship_type"],
                float(payload["gross_tonnage"]),
                payload["flag_state"],
                payload.get("dock_status", "在港待坞"),
                payload.get("last_drydock_at"),
                payload.get("notes", ""),
                now,
            ),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "create", "ships", sid, payload["ship_name"], now),
        )
    row = get_ship(sid)
    return row or {}


def update_ship_status(ship_id: int, dock_status: str, actor: str) -> dict[str, Any] | None:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        execute(
            conn,
            "UPDATE ships SET dock_status = ? WHERE id = ?",
            (dock_status, ship_id),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "status", "ships", ship_id, dock_status, now),
        )
    return get_ship(ship_id)


def ship_summary() -> list[dict[str, Any]]:
    with connect() as conn:
        return fetch_all(
            conn,
            """
            SELECT dock_status AS label, COUNT(*) AS cnt
            FROM ships GROUP BY dock_status ORDER BY cnt DESC
            """,
        )


def berth_gate_board() -> list[dict[str, Any]]:
    """坞位灯总览（drydock-08）。

    正式轨读 berth_occupations 单占集合；争坞轨读旁路账册指纹集。
    两套数分轨呈现：争坞影绝不被标成「单占绿灯」假绿。
    """
    with connect() as conn:
        formal_rows = fetch_all(
            conn,
            """
            SELECT berth_code, ship_id AS formal_ship_id, application_id,
                   occupied_by, occupied_at
            FROM berth_occupations
            WHERE released_at IS NULL
            ORDER BY berth_code
            """,
        )
        contention_rows = fetch_all(
            conn,
            """
            SELECT berth_code, COUNT(*) AS cnt
            FROM berth_contention_ledger
            GROUP BY berth_code
            """,
        )
        # 全部出现过的坞位（正式 + 旁路）并集，保证争坞影坞位也上灯。
        berth_codes = {r["berth_code"] for r in formal_rows}
        berth_codes.update(r["berth_code"] for r in contention_rows)
        contention_map = {r["berth_code"]: int(r["cnt"]) for r in contention_rows}
        formal_map = {r["berth_code"]: r for r in formal_rows}

        board: list[dict[str, Any]] = []
        for berth_code in sorted(berth_codes):
            formal = formal_map.get(berth_code)
            contention_count = contention_map.get(berth_code, 0)
            has_contention = contention_count > 0
            if formal and has_contention:
                lamp = "争坞黄灯"
            elif formal:
                lamp = "单占绿灯"
            elif has_contention:
                lamp = "争坞红灯"
            else:
                lamp = "空闲白灯"
            board.append(
                {
                    "berth_code": berth_code,
                    "formal_ship_id": formal["formal_ship_id"] if formal else None,
                    "formal_count": 1 if formal else 0,
                    "contention_count": contention_count,
                    "has_contention": has_contention,
                    "occupied_by": formal["occupied_by"] if formal else None,
                    "lamp": lamp,
                }
            )
        return board