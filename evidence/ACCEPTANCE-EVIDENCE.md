# 验收证据（ClawHunt #1875，S3-DASH-013）

样品仓：https://github.com/AWKN-Lab/clawhunt-1875-mini-activity

## 回归测试

命令：`python -m pytest -q tests/`

```text
........................................                                     [100%]
40 passed, 1 warning in 0.87s
```

## 变异自证

命令：`python scripts/mutation_check.py <pytest 解释器>`

```text
A-phase: 40 passed, 1 warning in 0.94s
M1-auth-numerator: returncode=1
M1-auth-numerator: restored_sha_ok=True
M2-monthly-active-mini-only: returncode=1
M2-monthly-active-mini-only: restored_sha_ok=True
M3-sql-template-whitelist-disabled: returncode=1
M3-sql-template-whitelist-disabled: restored_sha_ok=True
M4-monthly-inner-join: returncode=1
M4-monthly-inner-join: restored_sha_ok=True
M5-monthly-sql-mini-only: returncode=1
M5-monthly-sql-mini-only: restored_sha_ok=True
M6-fixed-source-retagged-per-request: returncode=1
M6-fixed-source-retagged-per-request: restored_sha_ok=True
C-phase: 40 passed, 1 warning in 0.80s
MUTATION CHECK: PASS (mutants caught 6/6)
```

## 真实 SQL 执行证据（返工 M7–M9，2026-11-28）

聚合在内存 SQLite 库上真实执行 `build_sql` 的 6 条 SQL，指标取自查询
返回的行，不读固定数据集列表：

```text
site-2: {"certified": 0, "total": 0, "ratio": 0.0} {"active": 0, "valid": 0, "ratio": 0.0}
2026-10: {"active": 0, "valid": 0, "ratio": 0.0}
after UPDATE c01: {"certified": 5, "total": 10, "ratio": 0.5}
monthly SQL has LEFT JOIN: True
INNER JOIN anywhere: False
```

- 同一库换站点（site-2）或换月份（2026-10）查，认证覆盖率与月活跃占比均为 0/0，不再返回同一数据。
- 库里把联系人 c01 改成未认证再查，认证覆盖率从 6/10 变成 5/10，输出跟着库走。
- 月活 SQL 用 LEFT JOIN，`INNER JOIN` 在 6 条 SQL 里出现 0 次；只有线下互动的企业 org-b（小程序 0、线下 2）在 SQL 执行路径上计入活跃。
- 跨表去重：企业 org-c 在日汇总与互动汇总里各多一行，月活查询仍只返回 5 行，org-c 合并为小程序 3、线下 4，只计一次，月活跃占比仍 3/5；页面 /pages/hall 多一行 PV 20，汇总后只出现一次，PV 980 + 20 = 1000。
- 表白名单：`customers`、`sqlite_master`、`users`、`raw_events` 均被 `assert_sql_allowed` 拒绝；6 条 SQL 全部通过白名单校验。

## 固定数据源与模板白名单（返工 M12–M13，2026-11-28 第二轮；M17，2026-11-28 第三轮）

- M12：虚构数据集只在建库时一次写死为 site-1 / 2026-11，`get_fixed_connection`
  只建一次，重复调用返回同一连接；接口每次请求不再按请求参数重新标记或
  重写夹具数据。站点与月份隔离测试走 `GET /api/dash/mini-activity` 路由
  入口（TestClient）断言：换站点 site-2 或换月份 2026-10 查，六项指标全
  是 0 或空；查回 site-1 / 2026-11 仍是手工值。三轮入口调用前后，固定库
  五张表的全部行逐行一致，所有行仍只属于 site-1 / 2026-11。
- M13：SQL 守卫改成严格查询模板白名单，只有登记的 6 条模板能执行。
  反例全部被拒绝：逗号连接的表名（`FROM crm_orgs, crm_contacts`）、带引号
  的表名（双引号、单引号、方括号、反引号）、原始事件表（`raw_event`、
  `raw_events`、`event_log`、`event_logs`、`raw_event_log`）、黑名单里没有
  的表名（`customers`、`sqlite_master`、`users`、`orders`、`org_members`）、
  模板上多加一个条件、多语句。连接上另装 SQLite authorizer：直接
  `conn.execute("SELECT * FROM customers")` 等在执行层被数据库拒绝，
  已登记的 6 条模板仍可正常执行（`sqlite_master` 须放行供 SQLite 准备
  语句时解析表结构，直接查它仍由模板白名单拦）。M17：authorizer 对
  系统元数据表 `sqlite_master` 存在例外——执行层放行它读元数据解析表
  结构，直接查询由模板白名单在执行前拦截；测试
  `test_authorizer_allows_sqlite_master_but_template_guard_blocks_direct_query`
  成对断言这两层分工：执行层 `SELECT name FROM sqlite_master` 能读到
  五张业务表名，守卫层对同一张表的直接查询拒绝。

## 聚合接口实际输出

命令：`get_mini_activity('site-1', '2026-11')`（与路由返回同一信封）

```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "site_id": "site-1",
    "period": "2026-11",
    "auth_coverage": {"certified": 6, "total": 10, "ratio": 0.6},
    "monthly_active_ratio": {"active": 3, "valid": 5, "ratio": 0.6},
    "dau_mau_trend": [
      {"date": "2026-11-01", "dau": 12, "mau": 120},
      {"date": "2026-11-02", "dau": 15, "mau": 122},
      {"date": "2026-11-03", "dau": 11, "mau": 121},
      {"date": "2026-11-04", "dau": 18, "mau": 125},
      {"date": "2026-11-05", "dau": 20, "mau": 128},
      {"date": "2026-11-06", "dau": 17, "mau": 130},
      {"date": "2026-11-07", "dau": 22, "mau": 133}
    ],
    "resource_conversion": {"visits": 200, "conversions": 25, "ratio": 0.125},
    "event_attendance": {"signups": 40, "attended": 32, "ratio": 0.8},
    "top_pages": [
      {"page": "/pages/hall", "pv": 980, "uv": 410},
      {"page": "/pages/event", "pv": 860, "uv": 390},
      {"page": "/pages/member", "pv": 720, "uv": 350},
      {"page": "/pages/resource", "pv": 640, "uv": 300},
      {"page": "/pages/news", "pv": 520, "uv": 280},
      {"page": "/pages/course", "pv": 430, "uv": 210},
      {"page": "/pages/booking", "pv": 380, "uv": 190},
      {"page": "/pages/profile", "pv": 310, "uv": 160},
      {"page": "/pages/message", "pv": 260, "uv": 140},
      {"page": "/pages/notice", "pv": 210, "uv": 110}
    ]
  }
}
```

## AC 逐条对照

1. 虚构数据集上认证覆盖率与月活跃占比与手工计算一致（测试）——认证覆盖率 6/10 = 0.6、月活跃占比 3/5 = 0.6，手工值与聚合输出一致，`test_auth_coverage_matches_hand_calculation` 与 `test_monthly_active_ratio_matches_hand_calculation` 通过。
2. 只有线下互动、没有小程序事件的企业也计入月活跃（测试）——虚构企业 org-b（小程序 0、线下 2）计入活跃，`test_offline_only_org_counts_as_active` 通过。
3. 接口执行过程中不查询原始事件表（测试断言 SQL）——`build_sql` 生成的 6 条 SQL 只查日汇总表与 CRM 只读表，`test_sql_never_queries_raw_event_table`、`test_sql_guard_rejects_raw_event_table` 与 `test_sql_guard_rejects_non_whitelisted_table` 通过；白名单外的表一律拒绝。

## 一键复跑

```bash
bash setup.sh
```

三步（pytest、变异自证、MANIFEST 核验）全部通过打印 `SELFTEST: PASS`。
