"""小程序活跃面板聚合接口（ClawHunt #1875，任务编码 S3-DASH-013）核心逻辑。

只用 Python 标准库。数据只来自 S3-TRK 日汇总表与 S2-CRM（只读），
绝不查询原始事件表。

真实执行说明（返工 M7–M9，2026-11-28）：
- M7：聚合不再读取固定 DATASET 列表。虚构数据集先装进内存 SQLite 库
  （建表、插行均按 site_id / period 打标签），build_sql 生成的 6 条 SQL
  在该库上真实执行，指标全部取自查询返回的行。换一个 site_id 或 period
  查同一库，返回的就是另一份（空）结果；改库里的一行再查，结果跟着变。
- M8：守卫是真正的表白名单约束。assert_sql_allowed 提取 SQL 里 FROM/JOIN
  出现的所有表名，只允许 ALLOWED_TABLES 里的五张表，其他表名（哪怕不在
  黑名单里，例如 customers、sqlite_master）一律拒绝；原始事件表名另有
  黑名单先行拦截并给出明确报错。
- M9：月活 SQL 用 LEFT JOIN（先按 org_id 预聚合再左连），只有线下互动、
  没有小程序事件的企业也能保住；每企业只出一行，去重靠 GROUP BY org_id，
  跨表汇总不再重复计数。top_pages 按页汇总（SUM 后再取前 10），同一页
  多日多行只计一次。

返工 M12–M13（2026-11-28 第二轮）：
- M12：接口绑定固定数据源。虚构数据集只在建库时一次写死为固定站点
  site-1 与固定月份 2026-11（见 get_fixed_connection），接口每次请求
  不再按请求参数重新标记或重写夹具数据；请求参数只用作查询过滤条件。
  换站点或换月份查，返回的就是空结果，不会把同一份数据贴上新标签。
  站点与月份隔离测试走 GET /api/dash/mini-activity 入口断言。
- M13：SQL 守卫不再是正则白名单，改成严格查询模板白名单：只有预先
  登记的 6 条 SQL 模板能执行，模板外的一律拒绝。逗号连接的表名、带引号
  的表名、原始事件表、黑名单里没有的表名都不在模板里，全部拒绝；另在
  连接上装 SQLite authorizer，读白名单外的表在执行层也被拦下。

口径（口径库编码见 METRIC_CODES）：
- auth_coverage：已认证联系人 / 会员企业联系人总数
- monthly_active_ratio：当月在小程序或线下有有效互动的会员企业 / 有效会员企业
  （线下互动来自 CRM 互动记录；只有线下互动、没有小程序事件的企业也计入）
- dau_mau_trend：日活与月活趋势（按日汇总表）
- resource_conversion：资源大厅转化率（转化 / 访问）
- event_attendance：活动报名到场率（到场 / 报名）
- top_pages：访问量前 10 的页面（PV、UV，按 PV 降序）

只用虚构测试数据，不含真实个人信息、企业信息与客户名称。
金额一律以「分」存整数（本接口不涉及金额字段）。
配置与密钥只从环境变量读取；不引入向境外发送数据的第三方 SDK。
"""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from .fixtures import DATASET, FIXED_PERIOD, FIXED_SITE_ID

ALLOWED_TABLES = frozenset(
    {
        "daily_summary",
        "crm_contacts",
        "crm_orgs",
        "crm_interactions_summary",
        "page_daily_summary",
    }
)

# 原始事件表（禁止查询）：任何 SQL 里出现这些表名即拒绝。
FORBIDDEN_TABLES = ("raw_event", "raw_events", "event_log", "event_logs", "raw_event_log")

METRIC_CODES = {
    "auth_coverage": "认证覆盖率",
    "monthly_active_ratio": "月活跃会员企业占比",
    "dau_mau_trend": "日活与月活趋势",
    "resource_conversion": "资源大厅转化率",
    "event_attendance": "活动报名到场率",
    "top_pages": "访问量前 10 的页面",
}

_PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_TABLE_RE = re.compile(r"(?:FROM|JOIN)\s+([A-Za-z_][A-Za-z0-9_]*)", flags=re.IGNORECASE)


def validate_params(site_id: str, period: str) -> None:
    if not site_id or not isinstance(site_id, str):
        raise ValueError("site_id 不能为空")
    if not _PERIOD_RE.match(period or ""):
        raise ValueError("period 须为 YYYY-MM 格式，例如 2026-11")


def auth_coverage(contacts: list[dict]) -> dict:
    """认证覆盖率。contacts 每项含 certified（bool）。"""
    total = len(contacts)
    certified = sum(1 for c in contacts if c["certified"])
    ratio = certified / total if total else 0.0
    return {"certified": certified, "total": total, "ratio": ratio}


def monthly_active_ratio(orgs: list[dict]) -> dict:
    """月活跃会员企业占比。orgs 每项含 mini_events、offline_interactions。

    活跃判定：当月小程序事件数 > 0 或线下互动数 > 0。注意：只有线下互动、
    没有小程序事件的企业也计入月活跃。
    """
    valid = len(orgs)
    active = sum(1 for o in orgs if o["mini_events"] > 0 or o["offline_interactions"] > 0)
    ratio = active / valid if valid else 0.0
    return {"active": active, "valid": valid, "ratio": ratio}


def dau_mau_trend(daily: list[dict]) -> list[dict]:
    """日活与月活趋势。daily 每项含 date、dau、mau，按 date 升序返回。"""
    rows = sorted(daily, key=lambda r: r["date"])
    return [{"date": r["date"], "dau": r["dau"], "mau": r["mau"]} for r in rows]


def resource_conversion(visits: int, conversions: int) -> dict:
    if visits < 0 or conversions < 0:
        raise ValueError("访问量与转化量不能为负")
    if conversions > visits:
        raise ValueError("转化量不能大于访问量")
    return {
        "visits": visits,
        "conversions": conversions,
        "ratio": conversions / visits if visits else 0.0,
    }


def event_attendance(signups: int, attended: int) -> dict:
    if signups < 0 or attended < 0:
        raise ValueError("报名与到场人数不能为负")
    if attended > signups:
        raise ValueError("到场人数不能大于报名人数")
    return {
        "signups": signups,
        "attended": attended,
        "ratio": attended / signups if signups else 0.0,
    }


def top_pages(pages: list[dict], n: int = 10) -> list[dict]:
    """访问量前 n 的页面，按 PV 降序，PV 相同按 UV 降序。"""
    rows = sorted(pages, key=lambda p: (-p["pv"], -p["uv"]))
    return [{"page": p["page"], "pv": p["pv"], "uv": p["uv"]} for p in rows[:n]]


def _referenced_tables(sql_text: str) -> set[str]:
    """提取 SQL 里 FROM / JOIN 出现的所有表名（小写）。

    只用于响应里的 sql_tables 字段展示与测试对照，不再是守卫依据：
    守卫不靠正则提表名，靠模板白名单（M13）。
    """
    return {m.lower() for m in _TABLE_RE.findall(sql_text)}


def _normalize_sql(sql_text: str) -> str:
    """模板比对用的归一化：空白全部压成一个空格，首尾去空。"""
    return " ".join(sql_text.split())


def _authorizer(action: int, param1: str | None, param2: str | None,
                db_name: str | None, trigger: str | None) -> int:
    """SQLite authorizer（M13 第二道防线）：读白名单外的表直接拒绝。

    只拦读表（SQLITE_READ）：表名不在 ALLOWED_TABLES 里即 SQLITE_DENY，
    其余动作（建表、插入、更新、事务等）一律放行。例外：sqlite_master
    必须放行——SQLite 准备任何语句时都要先读它解析表结构，拦了它连
    合法模板都执行不了；它只是元数据（表结构），不是业务数据，直接查
    它的 SQL 仍由模板白名单在执行前拦下。模板白名单是第一道
    防线（执行前拦），authorizer 是执行层兜底：哪怕有 SQL 绕过模板检查
    走到 conn.execute，读 customers、raw_events 这类表时也会被数据库
    本身拒绝。
    """
    if action == sqlite3.SQLITE_READ:
        if param1 is not None and param1.lower() not in ALLOWED_TABLES:
            if param1.lower() == "sqlite_master":
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def assert_sql_allowed(sql_text: str) -> None:
    """SQL 守卫（M13）：严格查询模板白名单。

    只有预先登记在 SQL_TEMPLATES 里的 6 条 SQL 模板能执行，模板外的一律
    拒绝——不再用正则提表名做白名单判断。以下反例全部拒绝：
    - 逗号连接的表名（FROM crm_orgs, crm_contacts ...）；
    - 带引号的表名（FROM "crm_orgs"、'crm_orgs'、[crm_orgs]、反引号）；
    - 原始事件表（raw_events、event_log 等，黑名单先行拦截并明说）；
    - 黑名单里没有的表名（customers、sqlite_master、users 等）。
    多语句（含分号）同样拒绝。
    """
    sql_lower = sql_text.lower()
    for table in FORBIDDEN_TABLES:
        if table in sql_lower:
            raise ValueError("SQL 禁止查询原始事件表 %s" % table)
    if ";" in sql_text:
        raise ValueError("SQL 只允许单条语句")
    if _normalize_sql(sql_text) not in SQL_TEMPLATES:
        raise ValueError("SQL 不在已登记查询模板内，拒绝执行")


def assert_no_raw_event_table(sql_text: str) -> None:
    """SQL 守卫旧名：出现原始事件表名即拒绝（现为白名单守卫的一部分）。"""
    sql_lower = sql_text.lower()
    for table in FORBIDDEN_TABLES:
        if table in sql_lower:
            raise ValueError("SQL 禁止查询原始事件表 %s" % table)


# 已登记的查询模板（M13）：全接口只允许执行这 6 条 SQL。
# 模板文本是唯一合法来源；build_sql 只返回这些模板的副本，不拼接、
# 不改写、不接受外部传入的 SQL。月活查询用 LEFT JOIN：先按 org_id
# 预聚合小程序事件与线下互动，再左连会员企业表，只有线下互动的企业
# 也能保住；每企业只出一行，不重复计数。
_SQL_TEMPLATE_TEXT: dict[str, str] = {
    "auth_coverage": (
        "SELECT COALESCE(SUM(CASE WHEN certified = 1 THEN 1 ELSE 0 END), 0) AS certified, "
        "COUNT(*) AS total FROM crm_contacts "
        "WHERE site_id = ? AND period = ? AND deleted_at IS NULL"
    ),
    "monthly_active": (
        "SELECT o.org_id, COALESCE(ds.mini_events, 0) AS mini_events, "
        "COALESCE(ci.offline_interactions, 0) AS offline_interactions "
        "FROM crm_orgs o "
        "LEFT JOIN (SELECT org_id, SUM(mini_events) AS mini_events FROM daily_summary "
        "WHERE site_id = ? AND period = ? GROUP BY org_id) ds ON ds.org_id = o.org_id "
        "LEFT JOIN (SELECT org_id, SUM(offline_interactions) AS offline_interactions "
        "FROM crm_interactions_summary WHERE site_id = ? AND period = ? GROUP BY org_id) ci "
        "ON ci.org_id = o.org_id "
        "WHERE o.site_id = ? AND o.period = ? AND o.deleted_at IS NULL"
    ),
    "trend": (
        "SELECT date, MAX(dau) AS dau, MAX(mau) AS mau FROM daily_summary "
        "WHERE site_id = ? AND period = ? GROUP BY date ORDER BY date"
    ),
    "resource_conversion": (
        "SELECT COALESCE(SUM(visits), 0) AS visits, "
        "COALESCE(SUM(conversions), 0) AS conversions "
        "FROM daily_summary WHERE site_id = ? AND period = ?"
    ),
    "event_attendance": (
        "SELECT COALESCE(SUM(signups), 0) AS signups, "
        "COALESCE(SUM(attended), 0) AS attended "
        "FROM daily_summary WHERE site_id = ? AND period = ?"
    ),
    "top_pages": (
        "SELECT page, SUM(pv) AS pv, SUM(uv) AS uv FROM page_daily_summary "
        "WHERE site_id = ? AND period = ? "
        "GROUP BY page ORDER BY SUM(pv) DESC, SUM(uv) DESC LIMIT 10"
    ),
}

# 归一化后的模板集合：assert_sql_allowed 只认集合里的成员。
SQL_TEMPLATES = frozenset(_normalize_sql(sql) for sql in _SQL_TEMPLATE_TEXT.values())


def build_sql(site_id: str, period: str) -> dict[str, str]:
    """生成聚合接口实际执行的 SQL（只查日汇总表与 CRM 只读表）。

    SQLite 方言（? 占位符），可直接在内存库上执行。返回的是已登记
    模板的副本；每条 SQL 在返回前都经过 assert_sql_allowed 模板白名单
    校验（M13），不在模板里的 SQL 根本到不了执行层。
    """
    validate_params(site_id, period)
    queries = dict(_SQL_TEMPLATE_TEXT)
    for name, sql in queries.items():
        assert_sql_allowed(sql)
    return queries


# 每条 SQL 的参数（与 build_sql 的 ? 占位符一一对应）。
_QUERY_PARAMS: dict[str, Any] = {
    "auth_coverage": lambda site_id, period: (site_id, period),
    "monthly_active": lambda site_id, period: (site_id, period, site_id, period, site_id, period),
    "trend": lambda site_id, period: (site_id, period),
    "resource_conversion": lambda site_id, period: (site_id, period),
    "event_attendance": lambda site_id, period: (site_id, period),
    "top_pages": lambda site_id, period: (site_id, period),
}


def create_connection(dataset: dict, site_id: str, period: str) -> sqlite3.Connection:
    """把虚构数据集装进内存 SQLite 库，行按 site_id / period 打标签。

    这是建库时的一次性步骤（M12）：虚构数据集只在这里按给定的 site_id /
    period 写死进库。接口入口绝不每次请求调它重新标记数据，固定数据源
    只由 get_fixed_connection 建一次。测试要造变体库（改一行、空库）时
    直接调它建自己的库，不走接口入口。
    库上装 SQLite authorizer（M13）：读白名单外的表在执行层也被拒绝。

    装库规则（与手工计算一致）：
    - crm_orgs / crm_contacts：按数据集原样装，deleted_at 为空。
    - daily_summary 趋势行：每天一行（org_id 为空），dau / mau 原样；
      资源与活动总量只放在当月第 1 天那行，其余行记 0，SUM 后总量不变。
    - daily_summary 企业行：小程序事件数 > 0 的企业各补一行（当月第 1 天），
      dau / mau / 访问量等记 0，不污染趋势与总量；趋势查询用 MAX(dau)
      按日取数，企业行不影响趋势值。
    - crm_interactions_summary：每企业一行，线下互动数原样。
    - page_daily_summary：每页一行，pv / uv 原样。
    """
    validate_params(site_id, period)
    # check_same_thread=False：FastAPI TestClient 在工作线程里跑路由，
    # 固定连接在主线程建好后要在该线程里读；接口只读库不写库，跨线程
    # 读是安全的。测试自造的变体库同样单线程使用。
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.set_authorizer(_authorizer)
    conn.executescript(
        """
        CREATE TABLE crm_orgs (
            org_id TEXT PRIMARY KEY, site_id TEXT, period TEXT, deleted_at TEXT);
        CREATE TABLE crm_contacts (
            contact_id TEXT PRIMARY KEY, org_id TEXT, site_id TEXT, period TEXT,
            certified INTEGER, deleted_at TEXT);
        CREATE TABLE daily_summary (
            site_id TEXT, period TEXT, date TEXT, org_id TEXT,
            mini_events INTEGER, dau INTEGER, mau INTEGER,
            visits INTEGER, conversions INTEGER, signups INTEGER, attended INTEGER);
        CREATE TABLE crm_interactions_summary (
            org_id TEXT, site_id TEXT, period TEXT, offline_interactions INTEGER);
        CREATE TABLE page_daily_summary (
            page TEXT, site_id TEXT, period TEXT, date TEXT,
            pv INTEGER, uv INTEGER);
        """
    )
    for org in dataset["orgs"]:
        conn.execute(
            "INSERT INTO crm_orgs VALUES (?, ?, ?, NULL)",
            (org["org_id"], site_id, period),
        )
    for contact in dataset["contacts"]:
        conn.execute(
            "INSERT INTO crm_contacts VALUES (?, ?, ?, ?, ?, NULL)",
            (contact["contact_id"], contact["org_id"], site_id, period,
             1 if contact["certified"] else 0),
        )
    daily = dataset["daily"]
    for index, day in enumerate(daily):
        first = index == 0
        conn.execute(
            "INSERT INTO daily_summary VALUES (?, ?, ?, NULL, 0, ?, ?, ?, ?, ?, ?)",
            (site_id, period, day["date"], day["dau"], day["mau"],
             dataset["resource"]["visits"] if first else 0,
             dataset["resource"]["conversions"] if first else 0,
             dataset["events"]["signups"] if first else 0,
             dataset["events"]["attended"] if first else 0),
        )
    for org in dataset["orgs"]:
        if org["mini_events"] > 0:
            conn.execute(
                "INSERT INTO daily_summary VALUES (?, ?, ?, ?, ?, 0, 0, 0, 0, 0, 0)",
                (site_id, period, period + "-01", org["org_id"], org["mini_events"]),
            )
        conn.execute(
            "INSERT INTO crm_interactions_summary VALUES (?, ?, ?, ?)",
            (org["org_id"], site_id, period, org["offline_interactions"]),
        )
    for page in dataset["pages"]:
        conn.execute(
            "INSERT INTO page_daily_summary VALUES (?, ?, ?, ?, ?, ?)",
            (page["page"], site_id, period, period + "-01", page["pv"], page["uv"]),
        )
    conn.commit()
    return conn


def aggregate_from_db(conn: sqlite3.Connection, site_id: str, period: str) -> dict:
    """在给定 SQLite 库上真实执行 build_sql 的 6 条 SQL，做聚合，返回信封。

    指标全部取自查询返回的行，不读任何固定数据集列表。
    """
    validate_params(site_id, period)
    queries = build_sql(site_id, period)
    results: dict[str, list[dict]] = {}
    for name, sql in queries.items():
        assert_sql_allowed(sql)
        rows = conn.execute(sql, _QUERY_PARAMS[name](site_id, period)).fetchall()
        results[name] = [dict(row) for row in rows]

    auth_row = results["auth_coverage"][0]
    auth = {
        "certified": auth_row["certified"],
        "total": auth_row["total"],
        "ratio": auth_row["certified"] / auth_row["total"] if auth_row["total"] else 0.0,
    }
    monthly_rows = results["monthly_active"]
    valid = len(monthly_rows)
    active = sum(1 for row in monthly_rows if row["mini_events"] > 0 or row["offline_interactions"] > 0)
    monthly = {
        "active": active,
        "valid": valid,
        "ratio": active / valid if valid else 0.0,
    }
    trend = [
        {"date": row["date"], "dau": row["dau"], "mau": row["mau"]}
        for row in results["trend"]
    ]
    resource_row = results["resource_conversion"][0]
    resource = resource_conversion(resource_row["visits"], resource_row["conversions"])
    event_row = results["event_attendance"][0]
    attendance = event_attendance(event_row["signups"], event_row["attended"])
    pages = top_pages(
        [{"page": row["page"], "pv": row["pv"], "uv": row["uv"]} for row in results["top_pages"]],
        10,
    )
    data = {
        "site_id": site_id,
        "period": period,
        "auth_coverage": auth,
        "monthly_active_ratio": monthly,
        "dau_mau_trend": trend,
        "resource_conversion": resource,
        "event_attendance": attendance,
        "top_pages": pages,
        "sql_tables": sorted(
            {t for sql in queries.values() for t in _referenced_tables(sql)}
        ),
    }
    return envelope(data)


def envelope(data: dict) -> dict:
    """统一响应信封。"""
    return {"code": 0, "message": "ok", "data": data}


def error_envelope(message: str) -> dict:
    return {"code": 1, "message": message, "data": None}


def aggregate(
    site_id: str, period: str, conn: sqlite3.Connection | None = None
) -> dict:
    """对固定数据源做聚合，返回统一信封（M12）。

    接口绑定固定数据源：默认用 get_fixed_connection() 建好一次的库
    （虚构数据集在建库时一次写死为 site-1 / 2026-11），请求参数只用作
    查询过滤条件，绝不按请求重新标记或重写夹具数据。换站点或换月份查，
    返回的就是空结果。传入 conn 时直接在该库上执行（不建库、不关闭），
    供测试造变体库用；接口入口不传 conn。
    """
    validate_params(site_id, period)
    if conn is None:
        conn = get_fixed_connection()
    # 固定连接由模块持有、永不关闭；传入的 conn 归调用方所有，同样不关闭。
    return aggregate_from_db(conn, site_id, period)


_FIXED_CONN: sqlite3.Connection | None = None


def get_fixed_connection() -> sqlite3.Connection:
    """返回接口绑定的固定数据源连接（M12），只建一次。

    虚构数据集在建库时一次写死为 FIXED_SITE_ID / FIXED_PERIOD，此后
    任何请求都不再重建、不再重标。同一对象重复返回，是“接口不改写
    数据源”的实现锚点：测试断言重复调用返回同一连接，且库内容不变。
    """
    global _FIXED_CONN
    if _FIXED_CONN is None:
        _FIXED_CONN = create_connection(DATASET, FIXED_SITE_ID, FIXED_PERIOD)
    return _FIXED_CONN
