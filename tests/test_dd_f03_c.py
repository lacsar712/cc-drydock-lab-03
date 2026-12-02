"""争用失败测 — 同坞位锁.

排坞与测厚同刻双成功、静默互盖占用边，也红。
占用边与测厚写口必须同键；两写口走同一把坞位锁。
"""
from __future__ import annotations

import threading


def test_同坞位排坞测厚_不得静默互盖(未排坞位写正式测厚) -> None:
    from services.dock_intake import advance_application, create_application
    from services.hull_thickness import record_reading
    from services.occupancy_gate import (
        active_edge_for_berth,
        active_edges_for_berth,
        keyed_readings_for_ship,
    )

    ship_id = int(未排坞位写正式测厚["ship_id"])
    berth = "5号坞位"
    app = create_application(
        {
            "ship_id": ship_id,
            "apply_no": "DA-RACE-003",
            "planned_berth": berth,
            "planned_start": "2026-05-12 12:00:00",
            "planned_end": "2026-05-13 12:00:00",
            "priority": "高",
            "status": "待排坞",
        },
        "dispatcher",
    )
    app_id = int(app["id"])
    barrier = threading.Barrier(2)
    outcome: dict[str, object] = {}

    def do_assign() -> None:
        try:
            barrier.wait(timeout=5)
            outcome["assign"] = advance_application(app_id, "进坞中", "dispatcher")
        except Exception as exc:  # noqa: BLE001 - 争用结果需要落表
            outcome["assign_err"] = exc

    def do_measure() -> None:
        try:
            barrier.wait(timeout=5)
            outcome["measure"] = record_reading(
                {
                    "ship_id": ship_id,
                    "zone_code": "RACE-ZONE-03",
                    "plate_side": "底板",
                    "reading_mm": 10.2,
                    "min_allow_mm": 9.0,
                    "berth_key": berth,
                },
                "dispatcher",
            )
        except Exception as exc:  # noqa: BLE001
            outcome["measure_err"] = exc

    t1 = threading.Thread(target=do_assign)
    t2 = threading.Thread(target=do_measure)
    t1.start()
    t2.start()
    t1.join(timeout=30)
    t2.join(timeout=30)

    assert "assign_err" not in outcome, f"排坞写口自身应成功：{outcome.get('assign_err')}"
    edges = active_edges_for_berth(berth)
    assert len(edges) == 1, "同一坞位不得出现两条活动占用边（静默互盖）"
    edge = active_edge_for_berth(berth)
    assert edge is not None
    assert edge["ship_id"] == ship_id
    assert int(edge["app_id"]) == app_id

    keyed = [
        r for r in keyed_readings_for_ship(ship_id) if r.get("zone_code") == "RACE-ZONE-03"
    ]
    if "measure" in outcome:
        assert keyed, "测厚写口成功时必须落正式行"
        assert all(r["occupancy_key"] == edge["occupancy_key"] for r in keyed), (
            "占用边与测厚写口必须同键"
        )
        assert all(r["berth_key"] == edge["berth_key"] for r in keyed)
    else:
        assert not keyed, "未取得占用边时正式行必须零增"
        assert "未排坞" in str(outcome.get("measure_err")) or "占用" in str(
            outcome.get("measure_err")
        )
