"""失败测甲（dock_intake）：同坞位双申请双绿时禁止两申请正式都成。

drydock-08 同坞位互斥占坑闸 · 骨签 drydock-08-同坞位互斥占坑闸
先红：当前无互斥锁，两路调度同坞位双申请会静默双成。
"""
from __future__ import annotations

import unittest

from tests import _dd08_fixture as fx


class DockIntakeBerthMutexTest(unittest.TestCase):
    def setUp(self) -> None:
        fx.bootstrap_isolated_db()
        self.scene = fx.build_double_green_fixture()

    def test_same_berth_second_application_cannot_formally_enter(self) -> None:
        from services.dock_intake import advance_application

        berth = self.scene["berth"]
        first = advance_application(self.scene["app_a"]["id"], "进坞中", "调度甲")
        self.assertEqual(first["status"], "进坞中", "首张申请应正常进坞占坑")

        # 第二路同坞位申请再推进，必须被互斥闸拦下，而不是静默双成。
        with self.assertRaises(ValueError) as ctx:
            advance_application(self.scene["app_b"]["id"], "进坞中", "调度乙")
        message = str(ctx.exception)
        self.assertIn(berth, message)
        self.assertTrue(
            any(token in message for token in ("占用", "互斥", "占坑")),
            f"占坑败绩须中文留痕，实际信息：{message}",
        )

    def test_only_one_formal_occupation_after_double_apply(self) -> None:
        from services.dock_intake import advance_application, formal_berth_occupants

        advance_application(self.scene["app_a"]["id"], "进坞中", "调度甲")
        with self.assertRaises(ValueError):
            advance_application(self.scene["app_b"]["id"], "进坞中", "调度乙")

        occupants = formal_berth_occupants(self.scene["berth"])
        self.assertEqual(
            len(occupants), 1, "同坞位正式单占集合只能有一席，双绿禁并成同一占用集"
        )
        self.assertEqual(occupants[0]["ship_id"], self.scene["ship_a"]["id"])

    def test_loser_failure_is_recorded_in_chinese(self) -> None:
        from services.dock_intake import advance_application, list_contention_records

        advance_application(self.scene["app_a"]["id"], "进坞中", "调度甲")
        with self.assertRaises(ValueError):
            advance_application(self.scene["app_b"]["id"], "进坞中", "调度乙")

        records = list_contention_records(self.scene["berth"])
        self.assertTrue(records, "占坑败绩必须进争坞旁路账册留痕")
        loser = records[0]
        self.assertEqual(loser["berth_code"], self.scene["berth"])
        self.assertEqual(loser["ship_id"], self.scene["ship_b"]["id"])
        self.assertTrue(
            any(token in loser["reason"] for token in ("占用", "互斥", "占坑")),
            f"旁路账册败绩须中文留痕，实际：{loser['reason']}",
        )


if __name__ == "__main__":
    unittest.main()
