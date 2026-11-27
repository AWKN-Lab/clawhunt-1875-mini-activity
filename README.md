# clawhunt-1875-mini-activity

ClawHunt #1875 样品仓（任务编码 S3-DASH-013）：会员空间平台 · 小程序活跃面板的聚合接口。

实现 `GET /api/dash/mini-activity?site_id=&period=`：返回认证覆盖率、月活跃会员企业占比、日活与月活趋势、资源大厅转化率、活动报名到场率、访问量前 10 的页面（PV、UV）。数据来自 S3-TRK 日汇总表与 S2-CRM（只读），不直接扫描原始事件表；按口径库编码取数；使用统一响应信封、权限依赖与缓存（缓存与权限依赖在联调阶段接平台统一实现，本样品先实现口径计算、SQL 守卫与信封）。

只用虚构测试数据，不含任何真实个人信息、企业信息与客户名称。

## 一键自测

```bash
bash setup.sh
```

三步：pytest 回归、变异自证（5 个变异全部被测试抓住）、MANIFEST 核验，全部通过打印 `SELFTEST: PASS`。

## 真实执行（返工 M7–M9，2026-11-28）

虚构数据集不再由聚合代码直接读列表：先装进内存 SQLite 库（五张表与
`ALLOWED_TABLES` 一一对应，行按 `site_id` / `period` 打标签），`build_sql`
生成的 6 条 SQL 在库上真实执行，指标全部取自查询返回的行。实测：同一库
换站点（site-2）或换月份（2026-10）查，认证覆盖率与月活跃占比均为
0/0；库里把联系人 c01 改成未认证再查，认证覆盖率从 6/10 变成 5/10。
月活 SQL 用 LEFT JOIN（先按 `org_id` 预聚合再左连），只有线下互动、
没有小程序事件的企业也保住；每企业只出一行，跨表多行不重复计数。

## 直接运行聚合

```bash
python3 -c "from src.app import get_mini_activity; import json; print(json.dumps(get_mini_activity('site-1', '2026-11'), ensure_ascii=False, indent=2))"
```

安装 FastAPI 后可用路由：`src/app.py` 的 `app` 提供 `GET /api/dash/mini-activity`。

## 指标口径（口径库编码见 src/mini_activity.py 的 METRIC_CODES）

- 认证覆盖率：已认证联系人 / 会员企业联系人总数。虚构数据：6/10 = 0.6。
- 月活跃会员企业占比：当月在小程序或线下有有效互动的会员企业 / 有效会员企业，线下互动来自 CRM 互动记录。虚构数据：3/5 = 0.6；只有线下互动、没有小程序事件的企业也计入。
- 日活与月活趋势：按日汇总表逐日 dau、mau。
- 资源大厅转化率：转化 / 访问。虚构数据：25/200 = 0.125。
- 活动报名到场率：到场 / 报名。虚构数据：32/40 = 0.8。
- 访问量前 10 的页面：按 PV 降序，PV 相同按 UV 降序。虚构数据首名 /pages/hall PV 980，末名 /pages/notice PV 210。

## SQL 守卫（表白名单，返工 M8）

`assert_sql_allowed` 是真正的表白名单约束：提取 SQL 里 `FROM` / `JOIN`
出现的所有表名，只允许 `daily_summary`、`crm_contacts`、`crm_orgs`、
`crm_interactions_summary`、`page_daily_summary` 五张表；白名单外的任何
表名（哪怕不在黑名单里，例如 `customers`、`sqlite_master`）一律拒绝，
原始事件表名（`raw_event`、`raw_events`、`event_log` 等）另由黑名单先行
拦截。`build_sql` 生成的每条 SQL 在返回前都过白名单校验，执行前再校验
一次。测试 `test_sql_guard_rejects_non_whitelisted_table` 与
`test_sql_guard_rejects_raw_event_table` 覆盖此条。

## 对接点（依赖工单先用接口桩或 mock）

- S3-TRK（埋点与采集）：日汇总表 `daily_summary`、`page_daily_summary` 先用 `data/fictional-dataset.json` 装进内存 SQLite 库代替，联调时换真实表。
- S2-CRM（CRM 核心对象，只读）：`crm_contacts`、`crm_orgs`、`crm_interactions_summary` 先用虚构数据集装库代替，联调时换真实只读连接。
- 统一响应信封：`{"code": 0, "message": "ok", "data": {...}}`；参数错误返回 `code 1`。
- 权限依赖与缓存：接平台统一实现，本样品预留信封与参数校验位置。

## 验收标准对照

1. 虚构数据集上认证覆盖率与月活跃占比与手工计算一致（测试）——`test_auth_coverage_matches_hand_calculation`、`test_monthly_active_ratio_matches_hand_calculation` 通过，均为手工值 0.6。
2. 只有线下互动、没有小程序事件的企业也计入月活跃（测试）——`test_offline_only_org_counts_as_active` 通过。
3. 接口执行过程中不查询原始事件表（测试断言 SQL）——`test_sql_never_queries_raw_event_table`、`test_sql_guard_rejects_raw_event_table` 与 `test_sql_guard_rejects_non_whitelisted_table` 通过；白名单外的表一律拒绝。

## 技术约定

后端 Python 3.11+（本样品只用标准库，FastAPI 为可选接线），业务表含统一公共字段，配置与密钥只从环境变量读取，不引入向境外发送数据的第三方 SDK。
