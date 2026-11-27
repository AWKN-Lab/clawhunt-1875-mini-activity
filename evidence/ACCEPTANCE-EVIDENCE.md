# 验收证据（ClawHunt #1875，S3-DASH-013）

样品仓：https://github.com/AWKN-Lab/clawhunt-1875-mini-activity

## 回归测试

命令：`python -m pytest -q tests/`

```text
..............................                                                    [100%]
30 passed in 0.10s
```

## 变异自证

命令：`python scripts/mutation_check.py <pytest 解释器>`

```text
A-phase: 30 passed in 0.05s
M1-auth-numerator: returncode=1
M1-auth-numerator: restored_sha_ok=True
M2-monthly-active-mini-only: returncode=1
M2-monthly-active-mini-only: restored_sha_ok=True
M3-sql-whitelist-disabled: returncode=1
M3-sql-whitelist-disabled: restored_sha_ok=True
M4-monthly-inner-join: returncode=1
M4-monthly-inner-join: restored_sha_ok=True
M5-monthly-sql-mini-only: returncode=1
M5-monthly-sql-mini-only: restored_sha_ok=True
C-phase: 30 passed in 0.06s
MUTATION CHECK: PASS (mutants caught 5/5)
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
