#!/usr/bin/env python3
"""race_dd_berth_mutex_08 — 两路调度同坞位并发双请求压测。

骨签：drydock-08-同坞位互斥占坑闸
脚本不依赖 Web 框架，直接以两个线程（两路调度）同刻推进同坞位两张申请，
验证同坞位互斥占坑闸：只准一席正式占坑，败席中文留痕，争坞影沉旁路账册。

运行：
    python3 scripts/race_dd_berth_mutex_08.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

# 必须在 import db 之前指定数据目录：db.DATA_DIR 在导入时即由环境变量算出。
_TMP_DATA = tempfile.mkdtemp(prefix="race-dd08-")
os.environ["DRYDOCK_DATA"] = _TMP_DATA

import db  # noqa: E402
import seed  # noqa: E402
from services.dock_intake import (  # noqa: E402
    advance_application,
    formal_berth_occupants,
    list_contention_records,
)
from services.repair_ticket import berth_gate_for_ship  # noqa: E402
from services.ship_registry import berth_gate_board, create_ship  # noqa: E402
from services.dock_intake import create_application  # noqa: E402

BERTH = "9号坞位"


def _hr(title: str) -> str:
    bar = "=" * 30
    return f"\n{bar} {title} {bar}"


def main() -> int:
    db.DB_PATH.unlink(missing_ok=True)
    seed.seed_data()

    ship_a = create_ship(
        {"imo_code": "9000018", "ship_name": "并发船甲", "ship_type": "散货船",
         "gross_tonnage": 7300.0, "flag_state": "中国"},
        "调度甲",
    )
    ship_b = create_ship(
        {"imo_code": "9000019", "ship_name": "并发船乙", "ship_type": "散货船",
         "gross_tonnage": 8400.0, "flag_state": "中国"},
        "调度乙",
    )
    window = ("2026-12-02 08:00:00", "2026-12-06 08:00:00")
    app_a = create_application(
        {"ship_id": ship_a["id"], "apply_no": "DA-RACE08-01", "planned_berth": BERTH,
         "planned_start": window[0], "planned_end": window[1], "priority": "紧急"},
        "调度甲",
    )
    app_b = create_application(
        {"ship_id": ship_b["id"], "apply_no": "DA-RACE08-02", "planned_berth": BERTH,
         "planned_start": window[0], "planned_end": window[1], "priority": "紧急"},
        "调度乙",
    )

    # 双席回执分屏：两路结果各存各的，进坞回执与坞位灯各看各的。
    receipts: dict[str, dict[str, str]] = {"甲": {}, "乙": {}}
    barrier = threading.Barrier(2)

    def rush(side: str, app_id: int, ship_id: int, actor: str) -> None:
        barrier.wait()  # 两席同刻起跑，最大化竞态窗口。
        try:
            row = advance_application(app_id, "进坞中", actor)
            receipts[side]["result"] = "正式进坞"
            receipts[side]["status"] = row["status"]
        except ValueError as exc:
            receipts[side]["result"] = "占坑被拒"
            receipts[side]["error"] = str(exc)
        gate = berth_gate_for_ship(ship_id)
        receipts[side]["lamp"] = gate["lamp"]
        receipts[side]["is_formal"] = str(gate["is_formal_occupant"])

    t_a = threading.Thread(target=rush, args=("甲", app_a["id"], ship_a["id"], "调度甲"))
    t_b = threading.Thread(target=rush, args=("乙", app_b["id"], ship_b["id"], "调度乙"))
    t_a.start()
    t_b.start()
    t_a.join(timeout=15)
    t_b.join(timeout=15)

    print(_hr("双席回执分屏 · race_dd_berth_mutex_08"))
    for side in ("甲", "乙"):
        print(f"[调度{side}] {receipts[side]}")

    print(_hr("正式单占集合（进坞回执只读这套）"))
    formal = formal_berth_occupants(BERTH)
    for row in formal:
        print(dict(row))

    print(_hr("争坞旁路账册（占坑败绩中文留痕 · 影子对账-08）"))
    shadows = list_contention_records(BERTH)
    for row in shadows:
        print(dict(row))

    print(_hr("坞位灯总览（改读争坞旁路指纹集）"))
    for row in berth_gate_board():
        if row["berth_code"] == BERTH:
            print(row)

    # 同事务双写联查：正式占用与争坞影必须分轨，双绿禁并成同一占用集。
    with db.connect() as conn:
        n_formal = db.fetch_one(
            conn,
            "SELECT COUNT(*) AS n FROM berth_occupations WHERE berth_code = ? AND released_at IS NULL",
            (BERTH,),
        )["n"]
        n_shadow = db.fetch_one(
            conn,
            "SELECT COUNT(*) AS n FROM berth_contention_ledger WHERE berth_code = ?",
            (BERTH,),
        )["n"]

    ok = (
        n_formal == 1
        and n_shadow >= 1
        and sum(1 for r in receipts.values() if r.get("result") == "正式进坞") == 1
        and sum(1 for r in receipts.values() if r.get("result") == "占坑被拒") == 1
    )
    print(_hr("裁决"))
    print(f"正式占用席数={n_formal}（须=1），争坞影条数={n_shadow}（须>=1）")
    print("结果：", "PASS 互斥闸生效，无静默双成" if ok else "FAIL 出现双成或留痕缺失")
    print("尾签：drydock-08")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
