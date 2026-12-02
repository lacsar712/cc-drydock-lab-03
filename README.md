# cc-drydock-lab · 坞检台

**领域**：其他垂类 · 其他（船舶坞修适航）  
**题号前缀**：`drydock-*`  
**端口**：12920  
**栈**：Starlette + Uvicorn + SQLite；多 HTML 真翻页 + 左侧钢蓝导航轨

## 主链（中文 UI）

船名册 → 进坞申请 → 船体测厚 → 缺陷分级 → 修复工单 → 适航放行证（草案/正式，正式签发作废草案）→ 扣留匣 → 出坞贯验

## 账号

| 用户名 | 密码 | 权限 |
|--------|------|------|
| dispatcher | drydock | 写库 |
| observer | drydock | 只读 |

## 启动

```powershell
cd claude-workspace/cc-drydock-lab
docker compose up -d --build
```

登录：http://127.0.0.1:12920/login

## 自检

```powershell
cd claude-workspace/scripts
python _baseline_thickness.py cc-drydock-lab
python _smoke_lab_access.py --dir ../cc-drydock-lab
```

## 外部设备占位

- `GET/POST /api/stubs/ultrasonic-gauge` → 501
- `GET/POST /api/stubs/dock-gate-plc` → 501

## 目录

- `backend/` Starlette 路由、services、seed、db
- `frontend/` 多页 HTML + `js/pages/*.js`
- `tests/` 主链与 seed 单测

## drydock-03 · 未排坞禁测厚闸（骨签 `drydock-03-未排坞禁测厚闸`）

**事故夹具**：键 `未排坞位写正式测厚`（Unicode 别名 `unberthed_thickness_fixture`）——浙甬运7（ship_id=3）无任何进坞申请/活动坞位占用边，种子却写入正式测厚 `D-BOT-03`。

**工程形态拍板（落点禁并存，只落快照边）**：

- 选定**快照边**：坞位占用闸键 `occupancy_key = "{ship_id}:{app_id}:{berth_key}"` 托管进 `dock_occupancy_snapshots`（坞检快照表）；部分唯一索引 `ux_dock_occ_active_berth(berth_key) WHERE released_at IS NULL` 防同坞位双占；触发器 `trg_dock_occ_no_replay` 对 `replay_locked=1` 封存行拒绝回刷键列。
- **不建旁路边/旁路账册/双写两轨**；`list_unmeasurable_details` 与 `/api/occupancy/reconcile` 只是只读影子对账视图，不是旁路写轨。定边后下游读口不并轨：正式读集合 `list_readings` 必须测厚行三键（`occupancy_key+berth_key+ship_id`）JOIN 活动边且 `gate_state='已排坞可测厚'`；偷写影只进 `unmeasurable` 详情与对账 `fake_green` 标记。
- **同键核验**：`record_reading` 在 `BEGIN IMMEDIATE` 库级写锁内取船活动边，无边即抛 `OccupancyError("未排坞禁测厚…")`（正式行零增），载荷 `berth_key` 与边不符同样拒写；测厚行冗余三键与闸态。排坞 `advance_application("进坞中")` 同事务 `seal_occupancy`，与测厚写口共用同一把 SQLite 写锁，同刻争用不得双成功互盖。
- 三处假绿分别在 `services/dock_intake.py`（缺坞位键拒建单、进坞封边）、`services/hull_thickness.py`（正式读三键同核 + 影子详情）、`services/ship_registry.py`（`thickness_gate` + `list_unberthed_ships`）修复；`services/repair_ticket.py` 按任务书未改。出坞贯验改读 `list_recorded_readings`（只认闸态正式史册，坞期结束仍可见）。

**可见性**：浙甬运7 在进坞申请页 `#unberthed-table`、船体测厚页 `#unmeasurable-table`（D-BOT-03 / 未排坞禁测厚 / 占用边三键核验未命中）、船名册页主表「测厚闸」列与 `#unberthed-table` 均可见；`GET /api/occupancy/reconcile` 输出逐船 `measurable/gate_state/fake_green/replayable`。

**复现与验收脚本**：

```bash
/tmp/ddvenv/bin/python -m pytest tests/test_dd_f03_a.py tests/test_dd_f03_b.py tests/test_dd_f03_c.py tests/test_dd_f03_chain.py tests/test_dd_f03_d.py -q
/tmp/ddvenv/bin/python -m pytest tests/ -q            # 连跑三轮均 14 passed
/tmp/ddvenv/bin/python tests/race_dd_berth_th_03.py 111   # P6 压迫 >110 轮同坞位锁
/tmp/ddvenv/bin/python tests/verify_dd_f03_closure.py    # 五页依次核 03 切口 + 影子对账 + 写口闸
node tests/verify_dd_f03_frontend_render.js              # DOM 桩实跑三页 JS，断言浙甬运7上屏
```

留证日志：`_dd_f03_red_first.log`（先红 6 failed/1 passed）、`_dd_f03_pytest_3rounds.log`、`_dd_f03_race_p6_111.log`、`_dd_f03_closure_verify.log`、`_dd_f03_frontend_render.log`。

尾签：`drydock-03`。耗时自检：通过。