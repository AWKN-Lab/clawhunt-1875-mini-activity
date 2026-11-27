"""小程序活跃面板聚合接口（ClawHunt #1875，任务编码 S3-DASH-013）核心逻辑。

只用 Python 标准库。数据只来自 S3-TRK 日汇总表与 S2-CRM（只读），
绝不查询原始事件表：build_sql 生成的每条 SQL 都经过
assert_no_raw_event_table 校验，表白名单见 ALLOWED_TABLES。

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
from typing import Any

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


def assert_no_raw_event_table(sql_text: str) -> None:
    """SQL 守卫：出现原始事件表名即拒绝。"""
    sql_lower = sql_text.lower()
    for table in FORBIDDEN_TABLES:
        if table in sql_lower:
            raise ValueError("SQL 禁止查询原始事件表 %s" % table)


def build_sql(site_id: str, period: str) -> dict[str, str]:
    """生成聚合接口实际执行的 SQL（只查日汇总表与 CRM 只读表）。

    每条 SQL 在返回前都经过 assert_no_raw_event_table 校验。
    """
    validate_params(site_id, period)
    queries = {
        "auth_coverage": (
            "SELECT COUNT(*) FILTER (WHERE certified) AS certified, COUNT(*) AS total "
            "FROM crm_contacts WHERE site_id = %(site_id)s AND deleted_at IS NULL"
        ),
        "monthly_active": (
            "SELECT org_id, SUM(mini_events) AS mini_events, "
            "SUM(offline_interactions) AS offline_interactions "
            "FROM daily_summary JOIN crm_interactions_summary USING (org_id) "
            "JOIN crm_orgs USING (org_id) "
            "WHERE site_id = %(site_id)s AND period = %(period)s "
            "AND crm_orgs.deleted_at IS NULL GROUP BY org_id"
        ),
        "trend": (
            "SELECT date, dau, mau FROM daily_summary "
            "WHERE site_id = %(site_id)s AND period = %(period)s ORDER BY date"
        ),
        "resource_conversion": (
            "SELECT SUM(visits) AS visits, SUM(conversions) AS conversions "
            "FROM daily_summary WHERE site_id = %(site_id)s AND period = %(period)s"
        ),
        "event_attendance": (
            "SELECT SUM(signups) AS signups, SUM(attended) AS attended "
            "FROM daily_summary WHERE site_id = %(site_id)s AND period = %(period)s"
        ),
        "top_pages": (
            "SELECT page, SUM(pv) AS pv, SUM(uv) AS uv FROM page_daily_summary "
            "WHERE site_id = %(site_id)s AND period = %(period)s "
            "GROUP BY page ORDER BY pv DESC LIMIT 10"
        ),
    }
    for name, sql in queries.items():
        assert_no_raw_event_table(sql)
    return queries


def envelope(data: dict) -> dict:
    """统一响应信封。"""
    return {"code": 0, "message": "ok", "data": data}


def error_envelope(message: str) -> dict:
    return {"code": 1, "message": message, "data": None}


def aggregate(dataset: dict, site_id: str, period: str) -> dict:
    """对虚构数据集做聚合，返回统一信封。

    dataset 结构见 data/fictional-dataset.json 与 src/fixtures.py。
    """
    validate_params(site_id, period)
    queries = build_sql(site_id, period)
    data = {
        "site_id": site_id,
        "period": period,
        "auth_coverage": auth_coverage(dataset["contacts"]),
        "monthly_active_ratio": monthly_active_ratio(dataset["orgs"]),
        "dau_mau_trend": dau_mau_trend(dataset["daily"]),
        "resource_conversion": resource_conversion(
            dataset["resource"]["visits"], dataset["resource"]["conversions"]
        ),
        "event_attendance": event_attendance(
            dataset["events"]["signups"], dataset["events"]["attended"]
        ),
        "top_pages": top_pages(dataset["pages"], 10),
        "sql_tables": sorted({t for sql in queries.values() for t in ALLOWED_TABLES if t in sql}),
    }
    return envelope(data)
