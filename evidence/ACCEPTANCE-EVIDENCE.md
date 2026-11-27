# 验收证据（ClawHunt #1875，S3-DASH-013）

样品仓：https://github.com/AWKN-Lab/clawhunt-1875-mini-activity

## 回归测试

命令：`python -m pytest -q tests/`

```text
.....................                                                    [100%]
21 passed in 0.03s
```

## 变异自证

命令：`python scripts/mutation_check.py <pytest 解释器>`

```text
A-phase: 21 passed in 0.03s
M1-auth-numerator: returncode=1
M1-auth-numerator: restored_sha_ok=True
M2-monthly-active-mini-only: returncode=1
M2-monthly-active-mini-only: restored_sha_ok=True
M3-sql-guard-disabled: returncode=1
M3-sql-guard-disabled: restored_sha_ok=True
C-phase: 21 passed in 0.03s
MUTATION CHECK: PASS (mutants caught 3/3)
```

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
3. 接口执行过程中不查询原始事件表（测试断言 SQL）——`build_sql` 生成的 6 条 SQL 只查日汇总表与 CRM 只读表，`test_sql_never_queries_raw_event_table` 与 `test_sql_guard_rejects_raw_event_table` 通过。

## 一键复跑

```bash
bash setup.sh
```

三步（pytest、变异自证、MANIFEST 核验）全部通过打印 `SELFTEST: PASS`。
