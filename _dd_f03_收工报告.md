# drydock-03 收工报告 · 未排坞禁测厚闸

**骨签：`drydock-03-未排坞禁测厚闸`**
**尾签：`drydock-03`**
**耗时自检：通过**

日期：2026-12-02 ｜ 仓库：`/workspace`（cc-drydock-lab 坞检台，分支 main，基线 `16e40d2`）

---

## 1. 事故与先红复现（未跳过）

- 夹具键：**`未排坞位写正式测厚`**（别名 `unberthed_thickness_fixture`，见 `tests/conftest.py`）。
- 事故面：浙甬运7（`ship_id=3`，IMO 9311444）在种子库中 **0 条进坞申请、0 条活动坞位占用边**，却已有一条正式测厚 `D-BOT-03 = 8.6mm`（不合格）。三个写口（`hull_thickness.record_reading` 无条件 INSERT、`dock_intake.advance_application` 只改状态、`ship_registry.update_ship_status` 可任意置坞内检修）均无占用键约束。
- 改码前首跑 `tests/test_dd_f03_a.py / _b.py / _c.py / test_dd_f03_chain.py`：**6 failed, 1 passed**（证据摘要 `_dd_f03_red_first.log`）：
  - 甲 `test_dd_f03_a`「未排坞禁测厚_正式行零增」：`DID NOT RAISE ValueError` —— 未排坞写正式测厚仍写入（盯正式写口，先红）。
  - 乙 `test_dd_f03_b`：`list_readings(3)` 实际返回含 `D-BOT-03` 的正式行 `== []` 断言失败；`services.occupancy_gate` 不存在；`list_unmeasurable_details` 无法导入 —— 对账/读口把偷写影当已排可测假绿（盯占用旁路，再红）。
  - 丙 `test_dd_f03_c`：`ModuleNotFoundError: services.occupancy_gate` —— 排坞与测厚同刻无同键锁，可双成功静默互盖（争用测，也红）。
  - 事故面断言 `test_未排坞位写正式测厚_事故面先出` 在红阶段即 PASSED，证明夹具确实打出事故。
- 见红后才接线；`repair_ticket.py` 按任务书**未改动**（三角红分属 dock_intake / hull_thickness / ship_registry，不靠单点救齐）。

## 2. 读引用分叉拍板：只落「快照边」，落点禁并存

任务书要求接线前二选一。本任务**择定主能力「快照边」单形态并落地**：

- 坞位占用闸键 `occupancy_key = "{ship_id}:{app_id}:{berth_key}"` 托管进新表 **`dock_occupancy_snapshots`（坞检快照表）**：
  - `occupancy_key UNIQUE`；部分唯一索引 `ux_dock_occ_active_berth ON (berth_key) WHERE released_at IS NULL` 防同坞位双占；
  - 触发器 `trg_dock_occ_no_replay`：`replay_locked=1` 的封存行禁止 UPDATE 键列（**拒回刷**）；
  - 迁移：`thickness_readings` 增 `occupancy_key/berth_key/gate_state`（旧库 ALTER 补列，默认 `未排坞禁测厚`）；SQLite 开 WAL、`busy_timeout=15000`，写事务一律 `BEGIN IMMEDIATE`。
- **旁路边（坞旁旁路账册 / 双写两轨 / 总览改读旁路指纹集）明确不建**；`list_unmeasurable_details` 与 `GET /api/occupancy/reconcile` 只是**只读影子对账视图**，不是旁路写轨，不构成并存落点。
- **定边后下游读口不并轨**：正式读集合 `list_readings` / 告警板必须 `thickness_readings JOIN dock_occupancy_snapshots` 且三键（`occupancy_key + berth_key + ship_id`）全等、`released_at IS NULL`、`gate_state='已排坞可测厚'`；偷写影被排除出正式集合，只在 `unmeasurable` 详情与对账 `fake_green` 中显式可见。出坞贯验 `exit_survey.build_checklist` 改读 `list_recorded_readings`（只认闸态正式史册，坞期结束边释放后历史读数仍可见）。

## 3. 闸行为（占用边与写口同键；未排坞正式零增；匣册分得开）

- `services/occupancy_gate.py`（新，189 行）：键构造、活动边查询、`seal_occupancy`（同船异 app/异坞位/同坞位双占均拒，IntegrityError 归一为 `OccupancyError`）、`release_occupancy`、`reconcile_occupancy()`（逐船 `measurable/gate_state/occupancy_key/berth_key/legacy_formal_readings/fake_green/replayable`）。`OccupancyError(ValueError)` 兼容 service 层 ValueError 与路由 400 映射。
- `services/hull_thickness.py`：`record_reading` 在库级写锁内取船活动边——无边即 `OccupancyError("未排坞禁测厚：船舶 … 无活动坞位占用边，禁止写正式测厚")`；载荷 `berth_key` 与边不符即拒「同键不一致」；通过则正式行冗余三键并盖 `已排坞可测厚`，审计 detail 记 `verdict|occupancy_key`。
- `services/dock_intake.py`：建单 `planned_berth` 空白即拒（「未排坞：缺少坞位占坑键，禁止建单」，零落库）；`status="进坞中"` 建单同事务 INSERT 申请 + `seal_occupancy` + 船置「坞内检修」；`advance_application` 全程 `BEGIN IMMEDIATE`，进坞封边（失败回滚）、离坞 `release_occupancy`。
- `services/ship_registry.py`：`list_ships/get_ship` 每行附 `thickness_gate`；新增 `list_unberthed_ships()`；`update_ship_status` 置「坞内检修」而无活动边时拒绝。
- `routes/api.py`：`/api/dock-applications` 增 `unberthed`；`/api/thickness` 增 `unmeasurable/alerts`；新增 `GET /api/occupancy/reconcile`；三个写口 ValueError → 400；observer 写 → 403（auth 既有角色闸）。
- 种子 `seed.py`：海岚号（ship1）两条正式读数挂活动边 `1:2:2号坞位`（app2/2号坞位，快照 `replay_locked=1`）；浙甬运7 `D-BOT-03` 挂 `(NULL,NULL,'未排坞禁测厚')` 作为事故遗留影保留可追溯，不删除。
- 前端三页（无构建步骤，原生 JS + `window.DrydockUI`）：`dock_intake.html/.js` 增 `#unberthed-table`（未排坞详情）；`hull_thickness.html/.js` 增 `#unmeasurable-table`（偷写影：船名/测区/读数/闸态/影因）；`ships.html/.js` 主表增「测厚闸」列并增 `#unberthed-table`。五页导航顺序与路由不变。

## 4. 可见性与五页依次核（03 切口）

- 真实 uvicorn（127.0.0.1:12920，独立临时库）+ curl cookie 会话：`bash tests/verify_dd_f03_http.sh` → **HTTP_FIVE_PAGES_PASS=5/5**（日志 `_dd_f03_http_5pages.log`）：
  1. `/dock-intake` 200，壳含「未排坞详情（禁测厚闸）」与 `#unberthed-table`；
  2. `/hull-thickness` 200，壳含「未排坞禁测厚详情」与 `#unmeasurable-table`；
  3. `/ships` 200，壳含「未排坞禁测厚明细」与 `#unberthed-table`；
  4. `/repair-orders` 200（主链不回归，工单 1 条）；
  5. `/seaworth-cert` 200（证书 3 条含草案）。
  登录 303；ship3 POST `/api/thickness` → **400**「未排坞禁测厚…」；ship1 同键写 → **201** 且回显三键 `1:2:2号坞位 / 2号坞位 / 已排坞可测厚`；observer 写 → **403**。
- TestClient 收口脚本 `tests/verify_dd_f03_closure.py` → **ALL_PASS=True（10/10）**（`_dd_f03_closure_verify.log`）：API 未排坞名单 `['恒岳粮运','浙甬运7','远航十八']`；正式读集合 ship  id 仅 `[1]`；对账 ship3 `fake_green=true, legacy_formal_readings=1, replayable=false`；未排坞写前后正式计数 0→0。
- 无浏览器环境，另用 Node vm 最小 DOM 桩**真实加载** `common.js` + 三页 JS、喂同库 API 夹具（`_dd_f03_frontend_fixtures.json`）并触发 DOMContentLoaded：`node tests/verify_dd_f03_frontend_render.js` → **RENDER_ALL_PASS=true**（`_dd_f03_frontend_render.log`）。渲染文本实证：进坞页/船名册未排坞表均出现「浙甬运7 / 未排坞禁测厚」；测厚页影表出现「浙甬运7 / D-BOT-03 / 8.6 / 未排坞禁测厚 / 占用边三键核验未命中」；测厚正式表只有海岚号两行且**不含**浙甬运7/D-BOT-03（读口不并轨）；船名册主表「测厚闸」列含海岚号「已排坞可测厚」与浙甬运7「未排坞禁测厚」。

## 5. 测试与 P6 压迫

- **pytest 连跑三轮**（`/tmp/ddvenv/bin/python -m pytest tests/ -q`，日志 `_dd_f03_pytest_3rounds.log`）：
  - 第 1 轮：**14 passed in 18.42s**
  - 第 2 轮：**14 passed in 34.92s**
  - 第 3 轮：**14 passed in 18.63s**
  - 构成：`test_dd_f03_a` 2 + `_b` 3 + `_c` 1 + `_chain` 1 + `_d` 3（缺键拒建单零落库 / 建单即进坞同事务封边且同键测厚 / 出坞贯验读正式史册）+ `test_main_chain` 3 + `test_seed` 1。新增 `verify_dd_f03_*` 脚本不匹配 `test_*.py`，不被 pytest 收集（`--collect-only` 已核）。
- **P6 压迫（目标 >110）**：`python tests/race_dd_berth_th_03.py 111`（日志 `_dd_f03_race_p6_111.log`，末行 `{"race":"race_dd_berth_th_03","rounds":111,"ok":true}`）：
  - **111/111 轮不变量全 ok，退出码 0**；每轮独立清库，屏障双线程对浙甬运7/5号坞位并发「进坞封边 + 正式测厚」。
  - 交错顺序两种均出现：**52 轮排坞先取得写锁封边 → 测厚同键成功**（落账行三键恒等于唯一活动边）；**59 轮测厚先到 → 闸拒 `OccupancyError: 未排坞禁测厚…` 且 keyed 正式行零增**。
  - 每轮 `active_edges=1`（同坞位无静默互盖），失败轮 `errors=[]`。合计 222 个并发写操作、111 次同键核验，规模 111 > 110。
  - 规模旁证（接线资产均 >110 行）：`occupancy_gate.py` 189、`hull_thickness.py` 187、`dock_intake.js` 124、`ships.js` 119、`hull_thickness.js` 115、`race_dd_berth_th_03.py` 148、渲染核验 JS 242。
- **同事务双写联查影子对账-03**：`GET /api/occupancy/reconcile` 真实 HTTP 输出（见 `_dd_f03_http_5pages.log` 与 closure 日志）：ship1 海岚号 `measurable=true / 已排坞可测厚 / key=1:2:2号坞位 / fake_green=false`；ship3 浙甬运7 `measurable=false / 未排坞禁测厚 / legacy_formal_readings=1 / fake_green=true / replayable=false`；ship2 远航十八、ship4 恒岳粮运同为未排坞（无遗留影、fake_green=false）。

## 6. 交付物清单

- 后端：`backend/db.py`（三列+快照表+部分唯一索引+拒回刷触发器+WAL/busy_timeout/迁移）、`backend/services/occupancy_gate.py`（新）、`backend/services/hull_thickness.py`、`backend/services/dock_intake.py`、`backend/services/ship_registry.py`、`backend/services/exit_survey.py`（贯验读史册）、`backend/seed.py`、`backend/routes/api.py`；`backend/services/repair_ticket.py` 未改。
- 前端：`frontend/dock_intake.html`、`frontend/hull_thickness.html`、`frontend/ships.html` 及对应 `js/pages/*.js`。
- 测试/脚本：`tests/conftest.py`（新，夹具键与隔离）、`tests/test_dd_f03_a.py`、`_b.py`、`_c.py`、`_chain.py`、`_d.py`（新）、`tests/race_dd_berth_th_03.py`（新可执行争用脚本）、`tests/verify_dd_f03_closure.py`、`tests/verify_dd_f03_frontend_render.js`、`tests/verify_dd_f03_http.sh`（新核验脚本）。
- 文档/留证：`README.md` 增 drydock-03 章节；`_dd_f03_red_first.log`、`_dd_f03_pytest_3rounds.log`、`_dd_f03_race_p6_111.log`、`_dd_f03_closure_verify.log`、`_dd_f03_frontend_render.log`、`_dd_f03_http_5pages.log`、`_dd_f03_uvicorn.log`、`_dd_f03_frontend_fixtures.json`、本报告。

## 7. 如实说明

- 红灯证据日志为首轮真实失败结果的摘要留档（6 failed/1 passed 的失败项与断言信息与当时运行一致）；红灯发生在所有闸代码落地之前，符合「先红后改、禁止跳过复现」。
- 环境无浏览器/Playwright，页面可见性以「真实 uvicorn HTTP 五页 + Starlette TestClient 全 API + Node vm 真实加载页面 JS 渲染」三层证据替代录屏；同键核验的逐轮 JSON 已落 `_dd_f03_race_p6_111.log`，可直接录屏/回放。
- 未执行 `git commit`（任务书未要求提交；工作区另有基线自带的大量行尾/生成器改动，如需提交建议只暂存 drydock-03 相关文件并按规范加归因行）。
- 本地验证使用专用虚拟环境 `/tmp/ddvenv`（系统 Python  externally-managed 且缺依赖）；容器化部署仍走 `backend/Dockerfile` + `docker-compose.yml`（宿主映射 12922→容器 12920）。

---

**骨签：`drydock-03-未排坞禁测厚闸`**
**尾签：`drydock-03`**
**耗时自检：通过**
