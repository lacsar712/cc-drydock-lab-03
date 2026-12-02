"""船体测厚 service — 正式写口受未排坞禁测厚闸约束."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one
from services.occupancy_gate import (
    GATE_BLOCKED,
    GATE_MEASURABLE,
    OccupancyError,
    active_edge_for_ship,
)


def verdict_for(reading_mm: float, min_allow_mm: float) -> str:
    if reading_mm < min_allow_mm - 0.5:
        return "不合格"
    if reading_mm < min_allow_mm:
        return "临界"
    return "合格"


def _joined_readings(conn, where: str = "", params: tuple = ()) -> list[dict[str, Any]]:
    """正式读集合：测厚行必须与活动占用边三键同核. """
    sql = f"""
        SELECT r.*, s.ship_name, s.imo_code,
               o.occupancy_key AS edge_occupancy_key,
               o.berth_key AS edge_berth_key
        FROM thickness_readings r
        JOIN ships s ON s.id = r.ship_id
        JOIN dock_occupancy_snapshots o
          ON o.occupancy_key = r.occupancy_key
         AND o.berth_key = r.berth_key
         AND o.ship_id = r.ship_id
         AND o.released_at IS NULL
        WHERE r.gate_state = ?
        {where}
        ORDER BY r.taken_at DESC
    """
    return fetch_all(conn, sql, (GATE_MEASURABLE,) + params)


def list_recorded_readings(ship_id: int | None = None) -> list[dict[str, Any]]:
    """正式测厚史册：只收已排坞闸态下写入的行，供下游贯验复核.

    与正式读集合不同：史册不再要求占用边仍活动，坞期结束后仍可见。
    """
    with connect() as conn:
        sql = """
        SELECT r.*, s.ship_name, s.imo_code
        FROM thickness_readings r
        JOIN ships s ON s.id = r.ship_id
        WHERE r.gate_state = ?
        """
        if ship_id:
            return fetch_all(
                conn,
                sql + " AND r.ship_id = ? ORDER BY r.taken_at DESC",
                (GATE_MEASURABLE, int(ship_id)),
            )
        return fetch_all(conn, sql + " ORDER BY r.taken_at DESC", (GATE_MEASURABLE,))


def list_readings(ship_id: int | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        if ship_id:
            return _joined_readings(conn, "AND r.ship_id = ?", (int(ship_id),))
        return _joined_readings(conn)


def list_unmeasurable_details(ship_id: int | None = None) -> list[dict[str, Any]]:
    """未排坞禁测厚详情：把偷写影显式列出，供测厚页可见. """
    with connect() as conn:
        sql = """
        SELECT r.id, r.ship_id, s.ship_name, r.zone_code, r.plate_side,
               r.reading_mm, r.min_allow_mm, r.taken_at, r.measured_by,
               r.occupancy_key, r.berth_key,
               CASE WHEN r.gate_state = '已排坞可测厚' THEN '未排坞禁测厚'
                    ELSE r.gate_state END AS gate_state,
               '占用边三键核验未命中' AS shadow_reason
        FROM thickness_readings r
        JOIN ships s ON s.id = r.ship_id
        LEFT JOIN dock_occupancy_snapshots o
          ON o.occupancy_key = r.occupancy_key
         AND o.berth_key = r.berth_key
         AND o.ship_id = r.ship_id
         AND o.released_at IS NULL
        WHERE o.id IS NULL
        """
        if ship_id:
            return fetch_all(conn, sql + " AND r.ship_id = ? ORDER BY r.id", (int(ship_id),))
        return fetch_all(conn, sql + " ORDER BY r.id")


def record_reading(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    reading_mm = float(payload["reading_mm"])
    min_allow = float(payload["min_allow_mm"])
    verdict = verdict_for(reading_mm, min_allow)
    ship_id = int(payload["ship_id"])
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        # 与排坞写口共用同一把坞位锁（库级写锁）.
        conn.execute("BEGIN IMMEDIATE")
        edge = active_edge_for_ship(conn, ship_id)
        if not edge:
            raise OccupancyError(
                f"未排坞禁测厚：船舶 {ship_id} 无活动坞位占用边，禁止写正式测厚"
            )
        requested_berth = payload.get("berth_key") or edge["berth_key"]
        if str(requested_berth) != str(edge["berth_key"]):
            raise OccupancyError(
                "占用边与测厚写口坞位键不一致，禁止写入正式测厚"
            )
        rid = execute(
            conn,
            """
            INSERT INTO thickness_readings
            (ship_id, zone_code, plate_side, reading_mm, min_allow_mm, gauge_serial,
             taken_at, measured_by, verdict, occupancy_key, berth_key, gate_state)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ship_id,
                payload["zone_code"],
                payload["plate_side"],
                reading_mm,
                min_allow,
                payload.get("gauge_serial", ""),
                payload.get("taken_at", now),
                actor,
                verdict,
                edge["occupancy_key"],
                edge["berth_key"],
                GATE_MEASURABLE,
            ),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (
                actor,
                "reading",
                "thickness_readings",
                rid,
                f"{verdict}|{edge['occupancy_key']}",
                now,
            ),
        )
    with connect() as conn:
        return fetch_one(
            conn,
            "SELECT * FROM thickness_readings WHERE id = ?",
            (rid,),
        ) or {}


def thickness_alert_board() -> list[dict[str, Any]]:
    with connect() as conn:
        return fetch_all(
            conn,
            """
            SELECT s.ship_name, r.zone_code, r.reading_mm, r.min_allow_mm, r.verdict
            FROM thickness_readings r
            JOIN ships s ON s.id = r.ship_id
            JOIN dock_occupancy_snapshots o
              ON o.occupancy_key = r.occupancy_key
             AND o.berth_key = r.berth_key
             AND o.ship_id = r.ship_id
             AND o.released_at IS NULL
            WHERE r.verdict != '合格' AND r.gate_state = ?
            ORDER BY r.taken_at DESC
            """,
            (GATE_MEASURABLE,),
        )


__all__ = [
    "GATE_BLOCKED",
    "GATE_MEASURABLE",
    "list_readings",
    "list_recorded_readings",
    "list_unmeasurable_details",
    "record_reading",
    "thickness_alert_board",
    "verdict_for",
]
