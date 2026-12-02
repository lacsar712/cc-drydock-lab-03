"""进坞申请 service — 排坞时封存坞位占用边; 未排坞单不得被偷改状态."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one
from services.occupancy_gate import (
    OccupancyError,
    active_edge_for_ship,
    release_occupancy,
    seal_occupancy,
)
from services.ship_registry import get_ship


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


def create_application(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    ship = get_ship(int(payload["ship_id"]))
    if not ship:
        raise ValueError("船舶不存在")
    berth_key = str(payload.get("planned_berth") or "").strip()
    if not berth_key:
        raise ValueError("未排坞：缺少坞位占坑键，禁止建单")
    status = payload.get("status", "待排坞")
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        if status == "进坞中":
            conn.execute("BEGIN IMMEDIATE")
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
                berth_key,
                payload["planned_start"],
                payload["planned_end"],
                payload.get("priority", "普通"),
                status,
                actor,
                now,
            ),
        )
        if status == "进坞中":
            # 建单即进坞：同事务封存占用边，测厚写口随即可用.
            seal_occupancy(conn, int(payload["ship_id"]), aid, berth_key)
            execute(
                conn,
                "UPDATE ships SET dock_status = '坞内检修' WHERE id = ?",
                (int(payload["ship_id"]),),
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
    with connect() as conn:
        # BEGIN IMMEDIATE 取得库级写锁：排坞与测厚同刻不得双成功互盖.
        conn.execute("BEGIN IMMEDIATE")
        row = fetch_one(
            conn,
            "SELECT * FROM dock_applications WHERE id = ?",
            (app_id,),
        )
        if not row:
            raise ValueError("进坞申请不存在")
        ship_id = int(row["ship_id"])
        berth_key = row["planned_berth"]
        if new_status == "进坞中":
            if not berth_key:
                raise OccupancyError("未排坞：缺少坞位占坑键，禁止进坞")
            try:
                seal_occupancy(conn, ship_id, app_id, berth_key)
            except OccupancyError:
                conn.rollback()
                raise
        elif row["status"] == "进坞中":
            release_occupancy(conn, app_id)
        execute(
            conn,
            "UPDATE dock_applications SET status = ? WHERE id = ?",
            (new_status, app_id),
        )
        if new_status == "进坞中":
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
    with connect() as conn:
        return fetch_one(
            conn,
            """
            SELECT a.*, s.ship_name FROM dock_applications a
            JOIN ships s ON s.id = a.ship_id WHERE a.id = ?
            """,
            (app_id,),
        )


def active_berth_for_ship(ship_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        return active_edge_for_ship(conn, int(ship_id))
