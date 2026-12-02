"""失败测甲 — 盯正式写口.

未排坞位写正式测厚仍会入账（正式行必须零增）。先红，后改。
"""
from __future__ import annotations

import pytest


def _count(sql: str, params: tuple = ()) -> int:
    import db

    with db.connect() as conn:
        row = db.fetch_one(conn, sql, params)
    return int(row["n"]) if row else 0


def test_未排坞位写正式测厚_事故面先出(未排坞位写正式测厚) -> None:
    ship_id = int(未排坞位写正式测厚["ship_id"])
    apps = _count("SELECT COUNT(*) AS n FROM dock_applications WHERE ship_id = ?", (ship_id,))
    readings = _count("SELECT COUNT(*) AS n FROM thickness_readings WHERE ship_id = ?", (ship_id,))
    assert apps == 0, "事故面：浙甬运7 不应有坞位申请"
    assert readings >= 1, "事故面：浙甬运7 未排坞却已有正式测厚"


def test_未排坞禁测厚_正式行零增(未排坞位写正式测厚) -> None:
    from services.hull_thickness import record_reading

    ship_id = int(未排坞位写正式测厚["ship_id"])
    before = _count("SELECT COUNT(*) AS n FROM thickness_readings WHERE ship_id = ?", (ship_id,))
    payload = {
        "ship_id": ship_id,
        "zone_code": "D-BOT-09",
        "plate_side": "底板",
        "reading_mm": 8.1,
        "min_allow_mm": 9.0,
        "gauge_serial": "UT-5510",
    }
    with pytest.raises(ValueError) as exc:
        record_reading(payload, "dispatcher")
    assert "未排坞" in str(exc.value), "拒绝理由须指向未排坞禁测厚闸"
    after = _count("SELECT COUNT(*) AS n FROM thickness_readings WHERE ship_id = ?", (ship_id,))
    assert after == before, "占用边核验失败时正式测厚行必须零增"
