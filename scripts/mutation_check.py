#!/usr/bin/env python3
"""变异自证：证明测试真能抓住回归，不是恒绿。

A 相：原样跑 pytest 全过。
B 相：依次注入 6 个变异（每次只改一处，跑完立即恢复并核对 SHA256）：
  M1 认证覆盖率分子改成联系人总数，预期
     test_auth_coverage_matches_hand_calculation 失败；
  M2 月活跃判定只认小程序事件，预期
     test_offline_only_org_counts_as_active 失败；
  M3 SQL 模板白名单关掉，预期
     test_sql_guard_rejects_non_whitelisted_table 失败；
  M4 月活 SQL 的 LEFT JOIN 改成 INNER JOIN，预期
     test_monthly_active_sql_counts_offline_only_org 失败；
  M5 SQL 执行层月活跃判定只认小程序事件，预期
     test_monthly_active_sql_counts_offline_only_org 失败；
  M6 接口每次按请求重标固定数据（改回上一轮 M12 缺陷），预期
     test_interface_isolation_via_http_route 失败。
任一相不符合预期即 exit 1；全部符合打印 MUTATION CHECK: PASS。
用法：python3 scripts/mutation_check.py [pytest解释器]
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "src" / "mini_activity.py"

MUTANTS = [
    (
        "M1-auth-numerator",
        '    certified = sum(1 for c in contacts if c["certified"])',
        '    certified = len(contacts)  # MUTATED: numerator is total',
        ["tests/test_mini_activity.py::test_auth_coverage_matches_hand_calculation"],
    ),
    (
        "M2-monthly-active-mini-only",
        '    active = sum(1 for o in orgs if o["mini_events"] > 0 or o["offline_interactions"] > 0)',
        '    active = sum(1 for o in orgs if o["mini_events"] > 0)  # MUTATED: offline ignored',
        ["tests/test_mini_activity.py::test_offline_only_org_counts_as_active"],
    ),
    (
        "M3-sql-template-whitelist-disabled",
        "    if _normalize_sql(sql_text) not in SQL_TEMPLATES:",
        "    if False:  # MUTATED: template whitelist disabled",
        ["tests/test_mini_activity.py::test_sql_guard_rejects_non_whitelisted_table"],
    ),
    (
        "M4-monthly-inner-join",
        "LEFT JOIN (SELECT org_id, SUM(mini_events) AS mini_events FROM daily_summary ",
        "INNER JOIN (SELECT org_id, SUM(mini_events) AS mini_events FROM daily_summary ",
        ["tests/test_mini_activity.py::test_monthly_active_sql_counts_offline_only_org"],
    ),
    (
        "M5-monthly-sql-mini-only",
        '    active = sum(1 for row in monthly_rows if row["mini_events"] > 0 or row["offline_interactions"] > 0)',
        '    active = sum(1 for row in monthly_rows if row["mini_events"] > 0)  # MUTATED: offline ignored in SQL layer',
        ["tests/test_mini_activity.py::test_monthly_active_sql_counts_offline_only_org"],
    ),
    (
        "M6-fixed-source-retagged-per-request",
        "        conn = get_fixed_connection()",
        "        conn = create_connection(DATASET, site_id, period)  # MUTATED: re-tag per request",
        ["tests/test_mini_activity.py::test_interface_isolation_via_http_route"],
    ),
]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(py: str, args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [py, "-m", "pytest", "-q", *args],
        cwd=ROOT, capture_output=True, text=True, timeout=600,
    )


def main() -> int:
    py = sys.argv[1] if len(sys.argv) > 1 else sys.executable
    original = TARGET.read_text(encoding="utf-8")
    sha_before = sha(TARGET)

    a = run(py, ["tests/"])
    last = a.stdout.strip().splitlines()[-1] if a.stdout.strip() else ""
    print("A-phase:", last)
    if a.returncode != 0:
        print("MUTATION CHECK: FAIL (A phase did not pass)")
        print(a.stdout[-2000:], a.stderr[-2000:])
        return 1

    caught = 0
    for name, anchor, mutated, tests in MUTANTS:
        assert anchor in original, "mutation anchor not found: %s" % name
        TARGET.write_text(original.replace(anchor, mutated, 1), encoding="utf-8")
        try:
            b = run(py, tests)
            print("%s: returncode=%d" % (name, b.returncode))
            if b.returncode == 0:
                print("MUTATION CHECK: FAIL (%s not caught)" % name)
                print(b.stdout[-2000:])
                return 1
            caught += 1
        finally:
            TARGET.write_text(original, encoding="utf-8")
        ok = sha(TARGET) == sha_before
        print("%s: restored_sha_ok=%s" % (name, ok))
        if not ok:
            print("MUTATION CHECK: FAIL (source not restored after %s)" % name)
            return 1

    c = run(py, ["tests/"])
    last = c.stdout.strip().splitlines()[-1] if c.stdout.strip() else ""
    print("C-phase:", last)
    if c.returncode != 0:
        print("MUTATION CHECK: FAIL (C phase did not pass)")
        return 1
    print("MUTATION CHECK: PASS (mutants caught %d/%d)" % (caught, len(MUTANTS)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
