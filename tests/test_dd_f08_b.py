"""失败测乙（ship_registry）：对账不得把争坞影标成单占假绿。

drydock-08 同坞位互斥占坑闸。
先红：坞位灯总览必须把争坞旁路指纹集与正式单占分开，
旁路影不能被读成「单占绿灯」，双绿禁并成同一占用集。
"""
from __future__ import annotations

import unittest

from tests import _dd08_fixture as fx


class ShipRegistryBerthBoardTest(unittest.TestCase):
    def setUp(self) -> None:
        fx.bootstrap_isolated_db()
        self.scene = fx.build_double_green_fixture()

    def _trigger_contention(self) -> None:
        from services.dock_intake import advance_application

        advance_application(self.scene["app_a"]["id"], "进坞中", "调度甲")
        with self.assertRaises(ValueError):
            advance_application(self.scene["app_b"]["id"], "进坞中", "调度乙")

    def test_board_distinguishes_formal_occupant_from_contention_shadow(self) -> None:
        from services.ship_registry import berth_gate_board

        self._trigger_contention()
        board = {row["berth_code"]: row for row in berth_gate_board()}
        row = board[self.scene["berth"]]

        self.assertEqual(row["formal_ship_id"], self.scene["ship_a"]["id"])
        self.assertEqual(row["formal_count"], 1, "正式单占集合始终只有一席")
        self.assertGreaterEqual(row["contention_count"], 1, "争坞影必须显式可见")
        self.assertTrue(
            row["has_contention"], "有争坞败绩时坞位灯必须亮争坞态，不许假绿"
        )
        self.assertNotEqual(
            row["lamp"],
            "单占绿灯",
            "争坞影被标成单占绿灯即假绿，对账必须能识破",
        )

    def test_quiet_berth_is_green_without_shadow(self) -> None:
        from services.dock_intake import advance_application
        from services.ship_registry import berth_gate_board

        advance_application(self.scene["app_a"]["id"], "进坞中", "调度甲")
        board = {row["berth_code"]: row for row in berth_gate_board()}
        row = board[self.scene["berth"]]
        self.assertEqual(row["lamp"], "单占绿灯")
        self.assertFalse(row["has_contention"])

    def test_contention_shadow_never_merges_into_formal_set(self) -> None:
        from services.dock_intake import formal_berth_occupants
        from services.ship_registry import berth_gate_board

        self._trigger_contention()
        board = {row["berth_code"]: row for row in berth_gate_board()}
        row = board[self.scene["berth"]]
        # 正式集合 1 席；旁路影 1 条，两套数分轨，绝不合流。
        self.assertEqual(row["formal_count"], len(formal_berth_occupants(self.scene["berth"])))
        self.assertEqual(row["formal_count"], 1)
        self.assertGreaterEqual(row["contention_count"], 1)


if __name__ == "__main__":
    unittest.main()
