"""船名册 service — 坞位状态与测厚闸态保持一致."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one
from services.occupancy_gate import GATE_BLOCKED, GATE_MEASURABLE


def _gate_state_for(conn, ship_id: int) -> str:
    edge = fetch_one(
        conn,
        """
        SELECT id FROM dock_occupancy_snapshots
        WHERE ship_id = ? AND released_at IS NULL LIMIT 1
        """,
        (int(ship_id),),
    )
    return GATE_MEASURABLE if edge else GATE_BLOCKED


def list_ships(status: str | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        if status:
            rows = fetch_all(
                conn,
                "SELECT * FROM ships WHERE dock_status = ? ORDER BY ship_name",
                (status,),
            )
        else:
            rows = fetch_all(conn, "SELECT * FROM ships ORDER BY ship_name")
        for row in rows:
            row["thickness_gate"] = _gate_state_for(conn, int(row["id"]))
        return rows


def get_ship(ship_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        row = fetch_one(conn, "SELECT * FROM ships WHERE id = ?", (ship_id,))
        if row:
            row["thickness_gate"] = _gate_state_for(conn, int(row["id"]))
        return row


def list_unberthed_ships() -> list[dict[str, Any]]:
    """未排坞详情：无活动占用边的船，供进坞页可见. """
    with connect() as conn:
        rows = fetch_all(
            conn,
            """
            SELECT s.* FROM ships s
            LEFT JOIN dock_occupancy_snapshots o
              ON o.ship_id = s.id AND o.released_at IS NULL
            WHERE o.id IS NULL
            ORDER BY s.ship_name
            """,
        )
    for row in rows:
        row["thickness_gate"] = GATE_BLOCKED
    return rows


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
        if dock_status == "坞内检修":
            edge = fetch_one(
                conn,
                """
                SELECT id FROM dock_occupancy_snapshots
                WHERE ship_id = ? AND released_at IS NULL LIMIT 1
                """,
                (int(ship_id),),
            )
            if not edge:
                raise ValueError("未排坞禁测厚：无活动坞位占用边，不得改为坞内检修")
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
