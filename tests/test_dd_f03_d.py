"""补测 — 占坑键缺失与史册读口.

- 缺坞位占坑键不得建单；
- 建单即进坞时同事务封存占用边，测厚写口可用；
- 出坞贯验改读正式史册，不因坞期结束而丢读数。
"""
from __future__ import annotations

import pytest


def _count(sql: str, params: tuple = ()) -> int:
    import db

    with db.connect() as conn:
        row = db.fetch_one(conn, sql, params)
    return int(row["n"]) if row else 0


def test_缺坞位占坑键_禁止建单(未排坞位写正式测厚) -> None:
    from services.dock_intake import create_application

    with pytest.raises(ValueError) as exc:
        create_application(
            {
                "ship_id": int(未排坞位写正式测厚["ship_id"]),
                "apply_no": "DA-NO-BERTH",
                "planned_berth": "   ",
                "planned_start": "2026-05-12 12:00:00",
                "planned_end": "2026-05-13 12:00:00",
            },
            "dispatcher",
        )
    assert "未排坞" in str(exc.value)
    assert _count("SELECT COUNT(*) AS n FROM dock_applications WHERE apply_no = 'DA-NO-BERTH'") == 0


def test_建单即进坞_同事务封存占用边(未排坞位写正式测厚) -> None:
    from services.dock_intake import create_application
    from services.hull_thickness import record_reading
    from services.occupancy_gate import active_edge_for_berth

    ship_id = int(未排坞位写正式测厚["ship_id"])
    berth = "6号坞位"
    app = create_application(
        {
            "ship_id": ship_id,
            "apply_no": "DA-DIRECT-006",
            "planned_berth": berth,
            "planned_start": "2026-05-12 12:00:00",
            "planned_end": "2026-05-13 12:00:00",
            "status": "进坞中",
        },
        "dispatcher",
    )
    edge = active_edge_for_berth(berth)
    assert edge is not None, "建单即进坞必须封存占用边"
    assert int(edge["app_id"]) == int(app["id"])
    row = record_reading(
        {
            "ship_id": ship_id,
            "zone_code": "D-DIRECT-01",
            "plate_side": "底板",
            "reading_mm": 9.4,
            "min_allow_mm": 9.0,
        },
        "dispatcher",
    )
    assert row["occupancy_key"] == edge["occupancy_key"]
    assert row["berth_key"] == edge["berth_key"]
    assert row["gate_state"] == "已排坞可测厚"


def test_出坞贯验_读正式史册(未排坞位写正式测厚) -> None:
    from services.exit_survey import build_checklist, complete_survey, create_survey
    from services.hull_thickness import list_recorded_readings

    ship_id = int(未排坞位写正式测厚["ship_id"])
    recorded = list_recorded_readings(ship_id)
    assert recorded == [], "未排坞闸态行不得进入正式史册"
    checklist = build_checklist(ship_id)
    survey = create_survey({"ship_id": ship_id, "survey_no": "EX-F03-TEST"}, "dispatcher")
    done = complete_survey(int(survey["id"]), "dispatcher")
    assert checklist["thickness_ok"] is True, "无正式史册不得误判为不合格"
    assert done["result"] in {"通过", "不通过"}
