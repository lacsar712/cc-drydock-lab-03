"""收工五页依次核 03 切口.

进坞申请 → 船体测厚 → 船名册 → 修复工单 → 适航放行证。
"""
from __future__ import annotations


def test_五页链路_03切口(未排坞位写正式测厚) -> None:
    from services.dock_intake import list_applications
    from services.hull_thickness import list_unmeasurable_details
    from services.repair_ticket import list_work_orders
    from services.seaworth_cert import list_certificates
    from services.ship_registry import list_ships, list_unberthed_ships

    ship_name = 未排坞位写正式测厚["ship_name"]
    ship_id = int(未排坞位写正式测厚["ship_id"])

    # 1 进坞申请页：未排坞详情列表可见浙甬运7
    apps = list_applications()
    assert isinstance(apps, list)
    unberthed = list_unberthed_ships()
    assert any(s["ship_name"] == ship_name for s in unberthed), "进坞页未排坞详情须可见浙甬运7"

    # 2 船体测厚页：未排坞遗留详情列表可见浙甬运7
    details = list_unmeasurable_details(ship_id)
    assert any(d.get("ship_name") == ship_name for d in details), "测厚页详情须可见浙甬运7"

    # 3 船名册页：浙甬运7 在册且带禁测闸标识
    ships = list_ships()
    row = next(s for s in ships if s["id"] == ship_id)
    assert row["ship_name"] == ship_name
    assert row["thickness_gate"] == "未排坞禁测厚"

    # 4 修复工单页仍可用
    assert isinstance(list_work_orders(), list)

    # 5 适航放行证页仍可用，草案/正式规则不回归
    certs = list_certificates(ship_id)
    assert any(c["status"] == "草案" for c in certs)
