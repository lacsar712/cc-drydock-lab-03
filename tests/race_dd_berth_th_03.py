"""争用脚本 race_dd_berth_th_03 — 打同坞位锁.

用法：
    python tests/race_dd_berth_th_03.py [轮数]

同一坞位上并发「排坞进坞」与「正式测厚」双请求，验证：
- 同坞位活动占用边恒为一条（不得静默互盖）；
- 测厚行若落账则三键与占用边同核；
- 未取得占用边时正式行零增。

任一轮不一致即以非零码退出，可直接用于录屏/CI。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("DRYDOCK_DATA", tempfile.mkdtemp(prefix="drydock-race-"))

RACE_BERTH = "5号坞位"


def _reset() -> None:
    import db
    import seed

    db.DB_PATH.unlink(missing_ok=True)
    seed.seed_data()


def one_round(round_no: int) -> dict[str, Any]:
    from services.dock_intake import advance_application, create_application
    from services.hull_thickness import record_reading
    from services.occupancy_gate import (
        active_edges_for_berth,
        keyed_readings_for_ship,
    )

    ship_id = 3  # 浙甬运7：事故船
    app = create_application(
        {
            "ship_id": ship_id,
            "apply_no": f"DA-RACE-{round_no:03d}",
            "planned_berth": RACE_BERTH,
            "planned_start": "2026-05-12 12:00:00",
            "planned_end": "2026-05-13 12:00:00",
            "priority": "高",
            "status": "待排坞",
        },
        "dispatcher",
    )
    app_id = int(app["id"])
    zone = f"RACE-ZONE-{round_no:03d}"
    barrier = threading.Barrier(2)
    outcome: dict[str, Any] = {}

    def do_assign() -> None:
        try:
            barrier.wait(timeout=10)
            outcome["assign"] = advance_application(app_id, "进坞中", "dispatcher")
        except Exception as exc:  # noqa: BLE001
            outcome["assign_err"] = f"{type(exc).__name__}: {exc}"

    def do_measure() -> None:
        try:
            barrier.wait(timeout=10)
            outcome["measure"] = record_reading(
                {
                    "ship_id": ship_id,
                    "zone_code": zone,
                    "plate_side": "底板",
                    "reading_mm": 10.2,
                    "min_allow_mm": 9.0,
                    "berth_key": RACE_BERTH,
                },
                "dispatcher",
            )
        except Exception as exc:  # noqa: BLE001
            outcome["measure_err"] = f"{type(exc).__name__}: {exc}"

    threads = [threading.Thread(target=do_assign), threading.Thread(target=do_measure)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    edges = active_edges_for_berth(RACE_BERTH)
    keyed = [r for r in keyed_readings_for_ship(ship_id) if r.get("zone_code") == zone]
    errors: list[str] = []
    if "assign_err" in outcome:
        errors.append(f"排坞写口失败：{outcome['assign_err']}")
    if len(edges) != 1:
        errors.append(f"同坞位活动占用边应为 1，实得 {len(edges)}（静默互盖）")
    edge = edges[0] if edges else None
    if "measure" in outcome:
        if not keyed:
            errors.append("测厚写口成功但正式行未落账")
        elif edge:
            for row in keyed:
                if row.get("occupancy_key") != edge["occupancy_key"]:
                    errors.append("占用边与测厚写口 occupancy_key 不同键")
                if row.get("berth_key") != edge["berth_key"]:
                    errors.append("占用边与测厚写口 berth_key 不同键")
    else:
        if keyed:
            errors.append("未取得占用边却正式行有增（未排坞禁测厚闸失效）")

    return {
        "round": round_no,
        "ship_id": ship_id,
        "berth": RACE_BERTH,
        "assign_ok": "assign" in outcome,
        "measure_ok": "measure" in outcome,
        "measure_err": outcome.get("measure_err"),
        "active_edges": len(edges),
        "occupancy_key": edge["occupancy_key"] if edge else None,
        "berth_key": edge["berth_key"] if edge else None,
        "keyed_readings": [
            {"zone_code": r["zone_code"], "occupancy_key": r.get("occupancy_key")}
            for r in keyed
        ],
        "errors": errors,
        "ok": not errors,
    }


def main() -> int:
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    all_ok = True
    for i in range(1, rounds + 1):
        _reset()  # 每轮清库，避免上一轮占用边串场
        result = one_round(i)
        all_ok = all_ok and result["ok"]
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    print(json.dumps({"race": "race_dd_berth_th_03", "rounds": rounds, "ok": all_ok}, ensure_ascii=False))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
