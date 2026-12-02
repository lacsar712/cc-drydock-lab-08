"""争用失败测（repair_ticket）：两席同坞位并发抢坞，禁止无锁双成。

drydock-08 同坞位互斥占坑闸。
先红：两路调度同刻抢同一坞位时，若无互斥锁会静默双双成功；
修复工单侧的坞位闸读必须能对每席判定正式/争坞，两席不可能同刻正式占坑。
"""
from __future__ import annotations

import threading
import unittest

from tests import _dd08_fixture as fx


class RepairTicketBerthGateRaceTest(unittest.TestCase):
    def setUp(self) -> None:
        fx.bootstrap_isolated_db()
        self.scene = fx.build_double_green_fixture()

    def test_concurrent_same_berth_only_one_formally_enters(self) -> None:
        from services.dock_intake import advance_application
        from services.repair_ticket import berth_gate_for_ship

        barrier = threading.Barrier(2)
        outcomes: dict[str, str] = {}
        errors: dict[str, str] = {}

        def rush(side: str, app_id: int, ship_id: int, actor: str) -> None:
            barrier.wait()
            try:
                row = advance_application(app_id, "进坞中", actor)
                outcomes[side] = row["status"]
            except ValueError as exc:
                errors[side] = str(exc)
            # 每席各自读自己的坞位闸（进坞回执与坞位灯各看各的）。
            gate = berth_gate_for_ship(ship_id)
            outcomes[side + "_gate"] = gate["lamp"]

        t_a = threading.Thread(
            target=rush,
            args=("甲", self.scene["app_a"]["id"], self.scene["ship_a"]["id"], "调度甲"),
        )
        t_b = threading.Thread(
            target=rush,
            args=("乙", self.scene["app_b"]["id"], self.scene["ship_b"]["id"], "调度乙"),
        )
        t_a.start()
        t_b.start()
        t_a.join(timeout=10)
        t_b.join(timeout=10)

        winners = [side for side in ("甲", "乙") if outcomes.get(side) == "进坞中"]
        self.assertEqual(
            len(winners), 1, f"两席同坞位只准一席正式占坑，实际赢家：{winners}，错误：{errors}"
        )
        loser = "乙" if winners[0] == "甲" else "甲"
        self.assertIn(loser, errors, "败席必须收到中文占坑败绩，而非静默双成")
        self.assertTrue(
            any(token in errors[loser] for token in ("占用", "互斥", "占坑")),
            f"败席回执须中文留痕：{errors[loser]}",
        )

    def test_gate_reads_split_formal_and_contention_per_ship(self) -> None:
        from services.dock_intake import advance_application
        from services.repair_ticket import berth_gate_for_ship

        advance_application(self.scene["app_a"]["id"], "进坞中", "调度甲")
        with self.assertRaises(ValueError):
            advance_application(self.scene["app_b"]["id"], "进坞中", "调度乙")

        gate_a = berth_gate_for_ship(self.scene["ship_a"]["id"])
        gate_b = berth_gate_for_ship(self.scene["ship_b"]["id"])
        self.assertTrue(gate_a["is_formal_occupant"])
        self.assertFalse(gate_b["is_formal_occupant"], "争坞败席不得在工单侧被读成正式占用")
        self.assertTrue(gate_b["has_contention"])
        self.assertNotEqual(gate_a["lamp"], gate_b["lamp"])


if __name__ == "__main__":
    unittest.main()
