"""失败测乙 — 盯占用旁路.

对账把偷写影标成「已排坞可测厚」假绿；正式读集合不得吞下未排坞行。
"""
from __future__ import annotations


def test_未排坞偷写影_不进正式可测集合(未排坞位写正式测厚) -> None:
    from services.hull_thickness import list_readings

    ship_id = int(未排坞位写正式测厚["ship_id"])
    formal = list_readings(ship_id)
    assert formal == [], "偷写影被当成了已排坞可测厚（假绿）：正式读集合必须只读占用边命中的行"


def test_对账不得把偷写影标假绿(未排坞位写正式测厚) -> None:
    from services.occupancy_gate import measurable_ship_ids, reconcile_occupancy

    ship_id = int(未排坞位写正式测厚["ship_id"])
    assert ship_id not in measurable_ship_ids(), "无占用边的船不得进入已排坞可测集合"
    report = reconcile_occupancy()
    entry = report[ship_id]
    assert entry["measurable"] is False
    assert entry["gate_state"] == "未排坞禁测厚"
    assert entry["fake_green"] is True, "对账须显式标出偷写影，而非洗成可测"
    assert entry["legacy_formal_readings"] >= 1
    assert entry["replayable"] is False, "浙甬运7 未排坞闸键在快照表内拒回刷"


def test_未排坞详情_浙甬运7可见(未排坞位写正式测厚) -> None:
    from services.hull_thickness import list_unmeasurable_details

    ship_id = int(未排坞位写正式测厚["ship_id"])
    details = list_unmeasurable_details(ship_id)
    assert details, "测厚页详情列表须可见浙甬运7 未排坞遗留行"
    assert any(d.get("ship_name") == 未排坞位写正式测厚["ship_name"] for d in details)
    assert all(d.get("gate_state") == "未排坞禁测厚" for d in details)
