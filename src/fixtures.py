"""虚构数据集（ClawHunt #1875，S3-DASH-013）。

手工计算（用于测试对照）：
- 联系人 10 人，已认证 6 人 → 认证覆盖率 6/10 = 0.6
- 会员企业 5 家：A（小程序 3，线下 0）活跃；B（小程序 0，线下 2）活跃
  （只有线下互动、没有小程序事件也计入）；C（1，1）活跃；D（0，0）不活跃；
  E（0，0）不活跃 → 月活跃占比 3/5 = 0.6
- 资源大厅：访问 200，转化 25 → 25/200 = 0.125
- 活动：报名 40，到场 32 → 32/40 = 0.8
- 页面 12 个，按 PV 降序取前 10：第 1 名 /pages/hall PV 980，第 10 名
  /pages/notice PV 210；第 11 名 /pages/help PV 180 与第 12 名
  /pages/about PV 95 不进前 10。
- 日活趋势 7 天：dau [12, 15, 11, 18, 20, 17, 22]；月活 mau
  [120, 122, 121, 125, 128, 130, 133]。

全部为虚构数据，不含真实个人信息、企业信息与客户名称。
"""

from __future__ import annotations

# 接口绑定的固定数据源（M12）：虚构数据集只属于这一个站点与月份。
# 建库时一次写死为 site-1 / 2026-11；接口只按 site_id 与 period 查库，
# 绝不按请求参数重新标记或重写夹具数据。换站点或换月份查，查到的就是
# 另一份（空）结果，不会把同一份数据重新贴上新标签再返回。
FIXED_SITE_ID = "site-1"
FIXED_PERIOD = "2026-11"

DATASET = {
    "contacts": [
        {"contact_id": "c01", "org_id": "org-a", "certified": True},
        {"contact_id": "c02", "org_id": "org-a", "certified": True},
        {"contact_id": "c03", "org_id": "org-b", "certified": True},
        {"contact_id": "c04", "org_id": "org-b", "certified": False},
        {"contact_id": "c05", "org_id": "org-c", "certified": True},
        {"contact_id": "c06", "org_id": "org-c", "certified": False},
        {"contact_id": "c07", "org_id": "org-d", "certified": True},
        {"contact_id": "c08", "org_id": "org-d", "certified": False},
        {"contact_id": "c09", "org_id": "org-e", "certified": True},
        {"contact_id": "c10", "org_id": "org-e", "certified": False},
    ],
    "orgs": [
        {"org_id": "org-a", "mini_events": 3, "offline_interactions": 0},
        {"org_id": "org-b", "mini_events": 0, "offline_interactions": 2},
        {"org_id": "org-c", "mini_events": 1, "offline_interactions": 1},
        {"org_id": "org-d", "mini_events": 0, "offline_interactions": 0},
        {"org_id": "org-e", "mini_events": 0, "offline_interactions": 0},
    ],
    "daily": [
        {"date": "2026-11-01", "dau": 12, "mau": 120},
        {"date": "2026-11-02", "dau": 15, "mau": 122},
        {"date": "2026-11-03", "dau": 11, "mau": 121},
        {"date": "2026-11-04", "dau": 18, "mau": 125},
        {"date": "2026-11-05", "dau": 20, "mau": 128},
        {"date": "2026-11-06", "dau": 17, "mau": 130},
        {"date": "2026-11-07", "dau": 22, "mau": 133},
    ],
    "resource": {"visits": 200, "conversions": 25},
    "events": {"signups": 40, "attended": 32},
    "pages": [
        {"page": "/pages/hall", "pv": 980, "uv": 410},
        {"page": "/pages/event", "pv": 860, "uv": 390},
        {"page": "/pages/member", "pv": 720, "uv": 350},
        {"page": "/pages/resource", "pv": 640, "uv": 300},
        {"page": "/pages/news", "pv": 520, "uv": 280},
        {"page": "/pages/course", "pv": 430, "uv": 210},
        {"page": "/pages/booking", "pv": 380, "uv": 190},
        {"page": "/pages/profile", "pv": 310, "uv": 160},
        {"page": "/pages/message", "pv": 260, "uv": 140},
        {"page": "/pages/notice", "pv": 210, "uv": 110},
        {"page": "/pages/help", "pv": 180, "uv": 95},
        {"page": "/pages/about", "pv": 95, "uv": 60},
    ],
}
