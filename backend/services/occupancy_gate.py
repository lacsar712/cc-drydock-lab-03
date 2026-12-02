"""坞位占用闸 — 未排坞禁测厚闸.

工程形态（主能力）：
- ``dock_occupancy_snapshots`` 坞检快照表托管占用闸键；快照封存后拒回刷。
- 正式测厚读口只读「已排坞可测厚集合」（占用边 + 测厚行三键同核）。
- 未排坞遗留行不进正式读集合，只作为偷写影在旁路对账中显式标红。

落点禁并存：本模块只落主能力，不落旁路双写账册。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one

GATE_MEASURABLE = "已排坞可测厚"
GATE_BLOCKED = "未排坞禁测厚"


class OccupancyError(ValueError):
    """占用边核验失败（码内 ValueError 兼容旧调用）. """


def _now() -> str:
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


def make_occupancy_key(ship_id: int, app_id: int, berth_key: str) -> str:
    return f"{int(ship_id)}:{int(app_id)}:{berth_key}"


def active_edges(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return fetch_all(
        conn,
        """
        SELECT o.*, s.ship_name, a.apply_no, a.status AS app_status
        FROM dock_occupancy_snapshots o
        JOIN ships s ON s.id = o.ship_id
        JOIN dock_applications a ON a.id = o.app_id
        WHERE o.released_at IS NULL
        ORDER BY o.id
        """,
    )


def active_edges_for_berth(berth_key: str) -> list[dict[str, Any]]:
    with connect() as conn:
        return fetch_all(
            conn,
            """
            SELECT o.* FROM dock_occupancy_snapshots o
            WHERE o.berth_key = ? AND o.released_at IS NULL
            ORDER BY o.id
            """,
            (berth_key,),
        )


def active_edge_for_berth(berth_key: str) -> dict[str, Any] | None:
    edges = active_edges_for_berth(berth_key)
    return edges[0] if edges else None


def active_edge_for_ship(conn: sqlite3.Connection, ship_id: int) -> dict[str, Any] | None:
    return fetch_one(
        conn,
        """
        SELECT * FROM dock_occupancy_snapshots
        WHERE ship_id = ? AND released_at IS NULL
        ORDER BY id DESC LIMIT 1
        """,
        (int(ship_id),),
    )


def seal_occupancy(
    conn: sqlite3.Connection,
    ship_id: int,
    app_id: int,
    berth_key: str,
) -> dict[str, Any]:
    """在调用方事务内封存一条占用边；同坞位双占直接拒. """
    existing_ship = active_edge_for_ship(conn, ship_id)
    if existing_ship and existing_ship["app_id"] != int(app_id):
        raise OccupancyError("该船已有活动坞位占用，禁止重复排坞")
    if existing_ship and existing_ship["berth_key"] != berth_key:
        raise OccupancyError("该船活动占用坞位与排坞坞位不一致，禁止改键")
    occupancy_key = make_occupancy_key(ship_id, app_id, berth_key)
    try:
        execute(
            conn,
            """
            INSERT INTO dock_occupancy_snapshots
            (ship_id, app_id, berth_key, occupancy_key, gate_state, sealed_at, released_at, replay_locked)
            VALUES (?, ?, ?, ?, ?, ?, NULL, 1)
            """,
            (int(ship_id), int(app_id), berth_key, occupancy_key, GATE_MEASURABLE, _now()),
        )
    except sqlite3.IntegrityError as exc:
        raise OccupancyError("坞位已被占用，禁止同坞位双占") from exc
    row = fetch_one(
        conn,
        "SELECT * FROM dock_occupancy_snapshots WHERE occupancy_key = ?",
        (occupancy_key,),
    )
    return row or {}


def release_occupancy(conn: sqlite3.Connection, app_id: int) -> dict[str, Any] | None:
    row = fetch_one(
        conn,
        "SELECT * FROM dock_occupancy_snapshots WHERE app_id = ? AND released_at IS NULL",
        (int(app_id),),
    )
    if not row:
        return None
    execute(
        conn,
        "UPDATE dock_occupancy_snapshots SET released_at = ?, gate_state = ? WHERE id = ?",
        (_now(), GATE_BLOCKED, row["id"]),
    )
    return row


def measurable_ship_ids() -> set[int]:
    with connect() as conn:
        rows = fetch_all(
            conn,
            "SELECT DISTINCT ship_id FROM dock_occupancy_snapshots WHERE released_at IS NULL",
        )
    return {int(r["ship_id"]) for r in rows}


def keyed_readings_for_ship(ship_id: int) -> list[dict[str, Any]]:
    with connect() as conn:
        return fetch_all(
            conn,
            """
            SELECT r.* FROM thickness_readings r
            WHERE r.ship_id = ?
            ORDER BY r.id
            """,
            (int(ship_id),),
        )


def legacy_shadow_readings(conn: sqlite3.Connection, ship_id: int) -> list[dict[str, Any]]:
    """未与任何活动占用边同键的遗留测厚行（偷写影）. """
    return fetch_all(
        conn,
        """
        SELECT r.* FROM thickness_readings r
        LEFT JOIN dock_occupancy_snapshots o
          ON o.occupancy_key = r.occupancy_key
         AND o.berth_key = r.berth_key
         AND o.ship_id = r.ship_id
         AND o.released_at IS NULL
        WHERE r.ship_id = ? AND o.id IS NULL
        ORDER BY r.id
        """,
        (int(ship_id),),
    )


def reconcile_occupancy() -> dict[int, dict[str, Any]]:
    """影子对账-03：按船给出正式可测状态与偷写影标记. """
    from services.ship_registry import list_ships

    with connect() as conn:
        edges = {int(e["ship_id"]): e for e in active_edges(conn)}
        report: dict[int, dict[str, Any]] = {}
        for ship in list_ships():
            sid = int(ship["id"])
            edge = edges.get(sid)
            shadows = legacy_shadow_readings(conn, sid)
            report[sid] = {
                "ship_id": sid,
                "ship_name": ship["ship_name"],
                "measurable": edge is not None,
                "gate_state": GATE_MEASURABLE if edge else GATE_BLOCKED,
                "occupancy_key": edge["occupancy_key"] if edge else None,
                "berth_key": edge["berth_key"] if edge else None,
                "legacy_formal_readings": len(shadows),
                "fake_green": bool(shadows) and edge is None,
                "replayable": bool(edge and not int(edge.get("replay_locked", 1))),
            }
    return report
