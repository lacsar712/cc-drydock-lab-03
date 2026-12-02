"""收工五页依次核 03 切口 + 同事务双写联查影子对账-03 留证脚本.

顺序严格按任务书：
  1 进坞申请 /dock-intake
  2 船体测厚 /hull-thickness
  3 船名册   /ships
  4 修复工单 /repair-orders
  5 适航放行证 /seaworth-cert

另输出 GET /api/occupancy/reconcile 影子对账与关键写口 400/201 证据。
用法：/tmp/ddvenv/bin/python tests/verify_dd_f03_closure.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DRYDOCK_DATA", tempfile.mkdtemp(prefix="drydock-close-"))

from starlette.testclient import TestClient  # noqa: E402

import db  # noqa: E402
import seed  # noqa: E402
from main import app  # noqa: E402

PAGES = [
    ("1_进坞申请", "/dock-intake", "unberthed-table", "未排坞详情（禁测厚闸）"),
    ("2_船体测厚", "/hull-thickness", "unmeasurable-table", "未排坞禁测厚详情"),
    ("3_船名册", "/ships", "unberthed-table", None),
    ("4_修复工单", "/repair-orders", None, None),
    ("5_适航放行证", "/seaworth-cert", None, None),
]

# 静态壳之外的前端接线核验：页面 JS 必须把对应 API 载荷渲染进 03 切口表
JS_WIRING = {
    "1_进坞申请": ("frontend/js/pages/dock_intake.js", "unberthed-table", "thickness_gate"),
    "2_船体测厚": ("frontend/js/pages/hull_thickness.js", "unmeasurable-table", "shadow_reason"),
    "3_船名册": ("frontend/js/pages/ships.js", "unberthed-table", "thickness_gate"),
}

results: dict = {"pages": [], "api": {}, "reconcile": None, "writes": {}}

db.DB_PATH.unlink(missing_ok=True)
seed.seed_data()

client = TestClient(app)

# 登录 dispatcher
r = client.post(
    "/login",
    data={"username": "dispatcher", "password": "drydock"},
    follow_redirects=False,
)
results["login_status"] = r.status_code
assert r.status_code in (302, 303), r.text

# ---- 五页依次核验 ----
for label, path, panel_id, marker in PAGES:
    resp = client.get(path)
    html = resp.text
    entry = {
        "label": label,
        "path": path,
        "status": resp.status_code,
        "bytes": len(html),
        "浙甬运7_页面可见": "浙甬运7" in html,
    }
    if panel_id:
        entry["面板id"] = panel_id
        entry["面板存在"] = f'id="{panel_id}"' in html
    if marker:
        entry["切口文案"] = marker
        entry["文案存在"] = marker in html
    if label in JS_WIRING:
        js_rel, target_id, key_field = JS_WIRING[label]
        js_text = (ROOT / js_rel).read_text(encoding="utf-8")
        entry["js_asset"] = js_rel
        entry["js_target"] = target_id
        entry["js_target_wired"] = f'renderTable("{target_id}"' in js_text
        entry["js_key_wired"] = f"'{key_field}'" in js_text
    results["pages"].append(entry)

# ---- 03 切口 API ----
dock = client.get("/api/dock-applications").json()
th = client.get("/api/thickness").json()
ships = client.get("/api/ships").json()
wo = client.get("/api/work-orders").json()
certs = client.get("/api/certificates").json()

results["api"]["dock_unberthed_names"] = [u["ship_name"] for u in dock.get("unberthed", [])]
results["api"]["thickness_items_ship_ids"] = sorted({i["ship_id"] for i in th.get("items", [])})
results["api"]["thickness_unmeasurable"] = [
    {"ship": u["ship_name"], "zone": u["zone_code"], "gate": u["gate_state"], "reason": u["shadow_reason"]}
    for u in th.get("unmeasurable", [])
]
ship3 = next(s for s in ships.get("items", ships) if s["id"] == 3) if isinstance(ships, dict) else next(s for s in ships if s["id"] == 3)
results["api"]["ship3_thickness_gate"] = ship3.get("thickness_gate")
results["api"]["repair_orders_count"] = len(wo.get("items", wo) if isinstance(wo, dict) else wo)
results["api"]["certificates_count"] = len(certs.get("items", certs) if isinstance(certs, dict) else certs)

# 导出前端 DOM 桩渲染夹具（与本次 TestClient 同库同载荷，供 node 渲染核验）
(ROOT / "_dd_f03_frontend_fixtures.json").write_text(
    json.dumps(
        {"routes": {
            "/api/ships": ships,
            "/api/dock-applications": dock,
            "/api/thickness": th,
        }},
        ensure_ascii=False,
        indent=2,
    ),
    encoding="utf-8",
)

# ---- 同事务双写联查影子对账-03 ----
rec = client.get("/api/occupancy/reconcile").json()
results["reconcile"] = rec

# ---- 写口闸证据：浙甬运7(ship3) 未排坞写正式测厚 -> 400 零增 ----
before = client.get("/api/thickness?ship_id=3").json()
before_n = len(before.get("items", []))
r_block = client.post(
    "/api/thickness",
    json={
        "ship_id": 3,
        "zone_code": "D-CLOSURE-03",
        "plate_side": "底板",
        "reading_mm": 8.1,
        "min_allow_mm": 9.0,
        "berth_key": "7号坞位",
    },
)
after = client.get("/api/thickness?ship_id=3").json()
after_n = len(after.get("items", []))
results["writes"]["unberthed_post"] = {
    "status": r_block.status_code,
    "body": r_block.json(),
    "formal_items_before": before_n,
    "formal_items_after": after_n,
    "formal_zero_increase": before_n == after_n == 0,
}

# ---- 已排坞海岚号(ship1, 1:2:2号坞位) 同键写 -> 201 ----
r_ok = client.post(
    "/api/thickness",
    json={
        "ship_id": 1,
        "zone_code": "D-CLOSURE-OK",
        "plate_side": "底板",
        "reading_mm": 10.6,
        "min_allow_mm": 9.0,
        "berth_key": "2号坞位",
    },
)
r_ok_json = r_ok.json()
r_ok_item = r_ok_json.get("item", r_ok_json)
results["writes"]["berthed_post"] = {"status": r_ok.status_code, "gate": r_ok_item.get("gate_state"), "key": r_ok_item.get("occupancy_key")}

# ---- observer 只读角色写 -> 403 ----
client2 = TestClient(app)
client2.post("/login", data={"username": "observer", "password": "drydock"}, follow_redirects=False)
r_403 = client2.post(
    "/api/thickness",
    json={"ship_id": 3, "zone_code": "X", "plate_side": "底板", "reading_mm": 1, "min_allow_mm": 2},
)
results["writes"]["observer_post"] = {"status": r_403.status_code}

# ---- 判定 ----
def _page(label_prefix: str) -> dict:
    return next(p for p in results["pages"] if p["label"].startswith(label_prefix))


checks = {
    "五页全200": all(p["status"] == 200 for p in results["pages"]),
    "进坞页壳含未排坞表且JS接线": (
        _page("1")["面板存在"] and _page("1")["js_target_wired"] and _page("1")["js_key_wired"]
    ),
    "测厚页壳含偷写影表且JS接线": (
        _page("2")["面板存在"] and _page("2")["js_target_wired"] and _page("2")["js_key_wired"]
    ),
    "船名册壳含未排坞表且测厚闸列接线": (
        _page("3")["面板存在"] and _page("3")["js_target_wired"] and _page("3")["js_key_wired"]
    ),
    "浙甬运7在未排坞名单": "浙甬运7" in results["api"]["dock_unberthed_names"],
    "正式读集合不含ship3": results["api"]["thickness_items_ship_ids"] == [1],
    "影子对账ship3假绿标记": next((x for x in rec["items"] if x["ship_id"] == 3), {}).get("fake_green") is True,
    "未排坞写400且正式零增": results["writes"]["unberthed_post"]["status"] == 400
    and results["writes"]["unberthed_post"]["formal_zero_increase"],
    "已排坞同键写201": results["writes"]["berthed_post"]["status"] == 201,
    "observer写403": results["writes"]["observer_post"]["status"] == 403,
}
results["checks"] = checks
results["all_pass"] = all(checks.values())

print(json.dumps(results, ensure_ascii=False, indent=2))
print("\n===== 收工五页依次核 03 切口 判定 =====")
for k, v in checks.items():
    print(f"[{'PASS' if v else 'FAIL'}] {k}")
print(f"ALL_PASS={results['all_pass']}")
sys.exit(0 if results["all_pass"] else 1)
