"""FastAPI 接线（ClawHunt #1875，S3-DASH-013）。

GET /api/dash/mini-activity?site_id=&period=，返回统一响应信封。
本样品仓不强制安装 FastAPI：未安装时只暴露 get_mini_activity 纯函数，
供测试与联调用；安装 fastapi 后 app 即为可用路由。
S2-CRM 只读、S3-TRK 日汇总表先用接口桩（虚构数据集装进内存 SQLite 库，
聚合在库上真实执行 build_sql 的 SQL）代替，对接点见 README。
"""

from __future__ import annotations

from .fixtures import DATASET
from .mini_activity import aggregate, error_envelope

try:
    from fastapi import FastAPI, Query  # type: ignore

    app = FastAPI(title="mini-activity")

    @app.get("/api/dash/mini-activity")
    def mini_activity(site_id: str = Query(...), period: str = Query(...)):
        try:
            return aggregate(DATASET, site_id, period)
        except ValueError as exc:
            return error_envelope(str(exc))

except ImportError:  # pragma: no cover - 未装 fastapi 时的降级
    app = None


def get_mini_activity(site_id: str, period: str) -> dict:
    """不依赖 FastAPI 的等价入口：返回与路由相同的信封。"""
    try:
        return aggregate(DATASET, site_id, period)
    except ValueError as exc:
        return error_envelope(str(exc))
