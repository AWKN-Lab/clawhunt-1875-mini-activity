"""小程序活跃面板聚合接口测试（ClawHunt #1875，S3-DASH-013）。

期望值全部手工计算，见 src/fixtures.py 文件头：
认证覆盖率 6/10 = 0.6；月活跃占比 3/5 = 0.6；资源转化 25/200 = 0.125；
活动到场 32/40 = 0.8；前 10 页首名 /pages/hall PV 980、末名 /pages/notice PV 210。

返工 M7–M9（2026-11-28）新增的 SQL 执行测试：
- SQL 执行驱动输出（改库一行，结果跟着变；换站点/月份，结果不同）；
- 月活 LEFT JOIN 保住仅线下互动企业，跨表汇总去重（每企业只出一行）；
- 表白名单守卫拒绝任何白名单外的表，不只黑名单里的表名。
"""

import copy

import pytest

from src.app import get_mini_activity
from src.fixtures import DATASET
from src.mini_activity import (
    ALLOWED_TABLES,
    METRIC_CODES,
    aggregate,
    aggregate_from_db,
    assert_no_raw_event_table,
    assert_sql_allowed,
    auth_coverage,
    build_sql,
    create_connection,
    dau_mau_trend,
    envelope,
    error_envelope,
    event_attendance,
    monthly_active_ratio,
    resource_conversion,
    top_pages,
)


def test_auth_coverage_matches_hand_calculation():
    result = auth_coverage(DATASET["contacts"])
    assert result == {"certified": 6, "total": 10, "ratio": 0.6}


def test_monthly_active_ratio_matches_hand_calculation():
    result = monthly_active_ratio(DATASET["orgs"])
    assert result == {"active": 3, "valid": 5, "ratio": 0.6}


def test_offline_only_org_counts_as_active():
    # AC2：只有线下互动、没有小程序事件的企业也计入月活跃。
    orgs = [
        {"org_id": "x", "mini_events": 0, "offline_interactions": 2},
        {"org_id": "y", "mini_events": 0, "offline_interactions": 0},
    ]
    result = monthly_active_ratio(orgs)
    assert result == {"active": 1, "valid": 2, "ratio": 0.5}


def test_mini_only_org_counts_as_active():
    orgs = [{"org_id": "x", "mini_events": 1, "offline_interactions": 0}]
    assert monthly_active_ratio(orgs)["active"] == 1


def test_inactive_org_not_counted():
    orgs = [{"org_id": "x", "mini_events": 0, "offline_interactions": 0}]
    assert monthly_active_ratio(orgs) == {"active": 0, "valid": 1, "ratio": 0.0}


def test_dau_mau_trend_values_and_order():
    trend = dau_mau_trend(DATASET["daily"])
    assert [r["dau"] for r in trend] == [12, 15, 11, 18, 20, 17, 22]
    assert [r["mau"] for r in trend] == [120, 122, 121, 125, 128, 130, 133]
    assert trend[0]["date"] == "2026-11-01"
    assert trend[-1]["date"] == "2026-11-07"


def test_resource_conversion_matches_hand_calculation():
    assert resource_conversion(200, 25) == {"visits": 200, "conversions": 25, "ratio": 0.125}


def test_event_attendance_matches_hand_calculation():
    assert event_attendance(40, 32) == {"signups": 40, "attended": 32, "ratio": 0.8}


def test_top_pages_sorted_and_limited_to_ten():
    pages = top_pages(DATASET["pages"], 10)
    assert len(pages) == 10
    assert pages[0] == {"page": "/pages/hall", "pv": 980, "uv": 410}
    assert pages[-1] == {"page": "/pages/notice", "pv": 210, "uv": 110}
    assert [p["page"] for p in pages].count("/pages/help") == 0
    assert [p["pv"] for p in pages] == sorted([p["pv"] for p in pages], reverse=True)


def test_top_pages_tie_breaks_by_uv():
    pages = [
        {"page": "/a", "pv": 100, "uv": 50},
        {"page": "/b", "pv": 100, "uv": 80},
    ]
    assert top_pages(pages, 10)[0]["page"] == "/b"


def test_sql_never_queries_raw_event_table():
    # AC3：接口执行过程中不查询原始事件表（测试断言 SQL）。
    queries = build_sql("site-1", "2026-11")
    assert set(queries) == {
        "auth_coverage",
        "monthly_active",
        "trend",
        "resource_conversion",
        "event_attendance",
        "top_pages",
    }
    for name, sql in queries.items():
        assert "raw_event" not in sql.lower(), name
        assert "event_log" not in sql.lower(), name


def test_sql_guard_rejects_raw_event_table():
    with pytest.raises(ValueError):
        assert_no_raw_event_table("SELECT * FROM raw_events WHERE site_id = 1")
    with pytest.raises(ValueError):
        assert_no_raw_event_table("SELECT * FROM event_log WHERE site_id = 1")


def test_sql_only_uses_allowed_tables():
    queries = build_sql("site-1", "2026-11")
    joined = " ".join(queries.values()).lower()
    for table in ("daily_summary", "crm_contacts", "crm_orgs",
                  "crm_interactions_summary", "page_daily_summary"):
        assert table in joined
    assert ALLOWED_TABLES == {
        "daily_summary", "crm_contacts", "crm_orgs",
        "crm_interactions_summary", "page_daily_summary",
    }


def test_aggregate_envelope_shape():
    result = aggregate(copy.deepcopy(DATASET), "site-1", "2026-11")
    assert result["code"] == 0
    assert result["message"] == "ok"
    data = result["data"]
    assert data["site_id"] == "site-1"
    assert data["period"] == "2026-11"
    assert data["auth_coverage"]["ratio"] == 0.6
    assert data["monthly_active_ratio"]["ratio"] == 0.6
    assert data["resource_conversion"]["ratio"] == 0.125
    assert data["event_attendance"]["ratio"] == 0.8
    assert len(data["top_pages"]) == 10
    assert len(data["dau_mau_trend"]) == 7


def test_metric_registry_covers_all_six_metrics():
    assert set(METRIC_CODES) == {
        "auth_coverage", "monthly_active_ratio", "dau_mau_trend",
        "resource_conversion", "event_attendance", "top_pages",
    }


def test_invalid_period_rejected():
    with pytest.raises(ValueError):
        aggregate(copy.deepcopy(DATASET), "site-1", "2026-13")
    with pytest.raises(ValueError):
        aggregate(copy.deepcopy(DATASET), "site-1", "11-2026")


def test_empty_site_id_rejected():
    with pytest.raises(ValueError):
        aggregate(copy.deepcopy(DATASET), "", "2026-11")


def test_empty_dataset_gives_zero_ratios_not_division_error():
    empty = {"contacts": [], "orgs": [], "daily": [],
             "resource": {"visits": 0, "conversions": 0},
             "events": {"signups": 0, "attended": 0}, "pages": []}
    result = aggregate(empty, "site-1", "2026-11")
    assert result["data"]["auth_coverage"]["ratio"] == 0.0
    assert result["data"]["monthly_active_ratio"]["ratio"] == 0.0
    assert result["data"]["top_pages"] == []


def test_conversion_and_attendance_reject_impossible_values():
    with pytest.raises(ValueError):
        resource_conversion(10, 11)
    with pytest.raises(ValueError):
        event_attendance(10, 11)
    with pytest.raises(ValueError):
        resource_conversion(-1, 0)


def test_envelope_helpers():
    assert envelope({"a": 1}) == {"code": 0, "message": "ok", "data": {"a": 1}}
    err = error_envelope("bad period")
    assert err["code"] == 1 and err["data"] is None


def test_app_entry_returns_same_envelope():
    result = get_mini_activity("site-1", "2026-11")
    assert result["code"] == 0
    assert result["data"]["auth_coverage"] == {"certified": 6, "total": 10, "ratio": 0.6}
    bad = get_mini_activity("site-1", "2026-13")
    assert bad["code"] == 1


# --- 返工 M7：聚合真正执行 SQL，不是读固定 DATASET ---

def test_sql_execution_drives_output_not_fixed_dataset():
    # M7：改库里的一行再查，结果跟着变，证明输出来自 SQL 执行。
    conn = create_connection(copy.deepcopy(DATASET), "site-1", "2026-11")
    try:
        before = aggregate_from_db(conn, "site-1", "2026-11")
        assert before["data"]["auth_coverage"] == {"certified": 6, "total": 10, "ratio": 0.6}
        conn.execute("UPDATE crm_contacts SET certified = 0 WHERE contact_id = 'c01'")
        conn.commit()
        after = aggregate_from_db(conn, "site-1", "2026-11")
        assert after["data"]["auth_coverage"] == {"certified": 5, "total": 10, "ratio": 0.5}
    finally:
        conn.close()


def test_different_site_or_period_returns_different_data():
    # M7：同一库，换站点或换月份查，返回另一份（空）结果，不是同一数据。
    conn = create_connection(copy.deepcopy(DATASET), "site-1", "2026-11")
    try:
        other_site = aggregate_from_db(conn, "site-2", "2026-11")
        assert other_site["data"]["auth_coverage"] == {"certified": 0, "total": 0, "ratio": 0.0}
        assert other_site["data"]["monthly_active_ratio"] == {"active": 0, "valid": 0, "ratio": 0.0}
        assert other_site["data"]["dau_mau_trend"] == []
        assert other_site["data"]["top_pages"] == []
        other_month = aggregate_from_db(conn, "site-1", "2026-10")
        assert other_month["data"]["auth_coverage"] == {"certified": 0, "total": 0, "ratio": 0.0}
        assert other_month["data"]["monthly_active_ratio"] == {"active": 0, "valid": 0, "ratio": 0.0}
    finally:
        conn.close()


def test_hand_calculation_matches_sql_execution():
    # M7 + 手工对照：SQL 执行结果与手工值逐项一致。
    conn = create_connection(copy.deepcopy(DATASET), "site-1", "2026-11")
    try:
        result = aggregate_from_db(conn, "site-1", "2026-11")["data"]
    finally:
        conn.close()
    assert result["auth_coverage"] == {"certified": 6, "total": 10, "ratio": 0.6}
    assert result["monthly_active_ratio"] == {"active": 3, "valid": 5, "ratio": 0.6}
    assert result["resource_conversion"] == {"visits": 200, "conversions": 25, "ratio": 0.125}
    assert result["event_attendance"] == {"signups": 40, "attended": 32, "ratio": 0.8}
    assert result["top_pages"][0] == {"page": "/pages/hall", "pv": 980, "uv": 410}
    assert result["top_pages"][-1] == {"page": "/pages/notice", "pv": 210, "uv": 110}


# --- 返工 M8：真正的表白名单约束 ---

def test_sql_guard_rejects_non_whitelisted_table():
    # M8：黑名单里没有的表名也要拒绝，白名单外一律不许查。
    with pytest.raises(ValueError):
        assert_sql_allowed("SELECT * FROM customers WHERE site_id = 'site-1'")
    with pytest.raises(ValueError):
        assert_sql_allowed("SELECT * FROM sqlite_master")
    with pytest.raises(ValueError):
        assert_sql_allowed("SELECT * FROM users JOIN crm_orgs USING (org_id)")
    with pytest.raises(ValueError):
        assert_sql_allowed("SELECT * FROM raw_events WHERE site_id = 'site-1'")


def test_sql_guard_allows_only_whitelisted_tables():
    for sql in build_sql("site-1", "2026-11").values():
        assert_sql_allowed(sql)


# --- 返工 M9：月活 LEFT JOIN + 跨表汇总去重 ---

def test_sql_uses_left_join_not_inner_join():
    # M9：月活 SQL 必须是 LEFT JOIN，任何一条 SQL 都不得用 INNER JOIN。
    queries = build_sql("site-1", "2026-11")
    assert "LEFT JOIN" in queries["monthly_active"]
    for name, sql in queries.items():
        assert "INNER JOIN" not in sql.upper(), name


def test_monthly_active_sql_counts_offline_only_org():
    # M9 + AC2：SQL 执行路径上，只有线下互动、没有小程序事件的企业也计入。
    conn = create_connection(copy.deepcopy(DATASET), "site-1", "2026-11")
    try:
        result = aggregate_from_db(conn, "site-1", "2026-11")["data"]
        assert result["monthly_active_ratio"] == {"active": 3, "valid": 5, "ratio": 0.6}
        rows = conn.execute(
            build_sql("site-1", "2026-11")["monthly_active"],
            ("site-1", "2026-11", "site-1", "2026-11", "site-1", "2026-11"),
        ).fetchall()
        by_org = {row["org_id"]: dict(row) for row in rows}
        assert by_org["org-b"] == {
            "org_id": "org-b", "mini_events": 0, "offline_interactions": 2,
        }
    finally:
        conn.close()


def test_monthly_active_sql_dedupes_across_tables():
    # M9：同一企业在日汇总与互动汇总里各多一行，仍只计一次，不重复计数。
    conn = create_connection(copy.deepcopy(DATASET), "site-1", "2026-11")
    try:
        conn.execute(
            "INSERT INTO daily_summary VALUES ('site-1', '2026-11', '2026-11-02', "
            "'org-c', 2, 0, 0, 0, 0, 0, 0)"
        )
        conn.execute(
            "INSERT INTO crm_interactions_summary VALUES ('org-c', 'site-1', '2026-11', 3)"
        )
        conn.commit()
        rows = conn.execute(
            build_sql("site-1", "2026-11")["monthly_active"],
            ("site-1", "2026-11", "site-1", "2026-11", "site-1", "2026-11"),
        ).fetchall()
        by_org = {row["org_id"]: dict(row) for row in rows}
        assert len(rows) == 5
        assert by_org["org-c"] == {
            "org_id": "org-c", "mini_events": 3, "offline_interactions": 4,
        }
        result = aggregate_from_db(conn, "site-1", "2026-11")["data"]
        assert result["monthly_active_ratio"] == {"active": 3, "valid": 5, "ratio": 0.6}
    finally:
        conn.close()


def test_top_pages_sql_aggregates_same_page_once():
    # M9：同一页多日多行，汇总后只出现一次，PV 按行求和，不重复计数。
    conn = create_connection(copy.deepcopy(DATASET), "site-1", "2026-11")
    try:
        conn.execute(
            "INSERT INTO page_daily_summary VALUES ('/pages/hall', 'site-1', "
            "'2026-11', '2026-11-02', 20, 5)"
        )
        conn.commit()
        result = aggregate_from_db(conn, "site-1", "2026-11")["data"]
        hall = [p for p in result["top_pages"] if p["page"] == "/pages/hall"]
        assert hall == [{"page": "/pages/hall", "pv": 1000, "uv": 415}]
        assert len(result["top_pages"]) == 10
    finally:
        conn.close()
