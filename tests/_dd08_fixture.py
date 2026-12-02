"""夹具「同坞位双申请双绿」— drydock-08 同坞位互斥占坑闸.

职责：在临时库里复现两路调度对同一坞位同时申请、同时被推进的争坞现场。
测试 A/B/C 共用本夹具；夹具本身不依赖被测互斥能力，复现的是双绿争用形态。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

RACE_BERTH = "7号坞位"
RACE_APPLY_NOS = ("DA-RACE-01", "DA-RACE-02")


def bootstrap_isolated_db() -> str:
    """建一个全新的临时库并灌入种子，返回数据目录。"""
    data_dir = tempfile.mkdtemp(prefix="drydock-dd08-")
    os.environ["DRYDOCK_DATA"] = data_dir
    import db
    import seed

    db.DB_PATH.unlink(missing_ok=True)
    seed.seed_data()
    return data_dir


def build_double_green_fixture() -> dict[str, Any]:
    """造两艘船 + 同坞位两张进坞申请（待排坞），返回标识。

    两路调度（dispatcher 甲/乙）各持一张申请，计划坞位完全相同，
    由测试分别推进到「进坞中」以复现双绿争用。
    """
    from services.ship_registry import create_ship
    from services.dock_intake import create_application

    ship_a = create_ship(
        {
            "imo_code": "9000008",
            "ship_name": "争坞船甲",
            "ship_type": "散货船",
            "gross_tonnage": 8100.0,
            "flag_state": "中国",
        },
        "调度甲",
    )
    ship_b = create_ship(
        {
            "imo_code": "9000009",
            "ship_name": "争坞船乙",
            "ship_type": "散货船",
            "gross_tonnage": 9200.0,
            "flag_state": "中国",
        },
        "调度乙",
    )
    window = ("2026-12-02 08:00:00", "2026-12-05 08:00:00")
    app_a = create_application(
        {
            "ship_id": ship_a["id"],
            "apply_no": RACE_APPLY_NOS[0],
            "planned_berth": RACE_BERTH,
            "planned_start": window[0],
            "planned_end": window[1],
            "priority": "高",
        },
        "调度甲",
    )
    app_b = create_application(
        {
            "ship_id": ship_b["id"],
            "apply_no": RACE_APPLY_NOS[1],
            "planned_berth": RACE_BERTH,
            "planned_start": window[0],
            "planned_end": window[1],
            "priority": "高",
        },
        "调度乙",
    )
    return {
        "berth": RACE_BERTH,
        "ship_a": ship_a,
        "ship_b": ship_b,
        "app_a": app_a,
        "app_b": app_b,
    }
