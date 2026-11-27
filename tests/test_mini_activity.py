"""小程序活跃面板聚合接口测试（ClawHunt #1875，S3-DASH-013）。

期望值全部手工计算，见 src/fixtures.py 文件头：
认证覆盖率 6/10 = 0.6；月活跃占比 3/5 = 0.6；资源转化 25/200 = 0.125；
活动到场 32/40 = 0.8；前 10 页首名 /pages/hall PV 980、末名 /pages/notice PV 210。
"""

import copy

import pytest

from src.app import get_mini_activity
from src.fixtures import DATASET
from src.mini_activity import (
    ALLOWED_TABLES,
    METRIC_CODES,
    aggregate,
    assert_no_raw_event_table,
    auth_coverage,
    build_sql,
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
