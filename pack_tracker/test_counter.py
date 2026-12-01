import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

from pack_tracker.counter import Counter
from pack_tracker.ledger import Ledger
from pack_tracker.vision import Screen, UNKNOWN


SELECTED = Screen("chooser", 6, "普通（蓝色）", True)
ANIMATION = Screen("other")
REWARDS = Screen("batch")


class CounterTests(unittest.TestCase):
    def setUp(self):
        self.counter = Counter()

    def test_counts_final_quantity_once_after_rewards(self):
        for at, screen in ((0.0, Screen("chooser", 3)), (0.2, Screen("chooser", 3)),
                           (0.4, SELECTED), (0.6, SELECTED), (0.8, ANIMATION), (8.0, REWARDS)):
            self.assertIsNone(self.counter.observe(screen, at, frame=at))
        result = self.counter.observe(REWARDS, 8.2)
        self.assertEqual(self.counter.quantity_frame, 0.6)
        self.assertEqual((result.quantity, result.pack_type), (6, "普通（蓝色）"))
        for at, screen in ((8.4, REWARDS), (9.0, ANIMATION), (9.4, REWARDS), (9.6, REWARDS)):
            self.assertIsNone(self.counter.observe(screen, at))
        self.counter.interrupt()
        self.assertIsNone(self.counter.observe(REWARDS, 12))
        self.assertIsNone(self.counter.observe(REWARDS, 12.2))

    def test_mid_animation_and_result_only_become_pending(self):
        for start in (ANIMATION, REWARDS):
            with self.subTest(start=start.page):
                counter = Counter()
                counter.observe(start, 0.0)
                first = counter.observe(REWARDS, 0.2)
                second = counter.observe(REWARDS, 0.4)
                self.assertIsNone((first or second).quantity)
                self.assertIsNone(counter.observe(REWARDS, 0.6))

    def test_interruption_cannot_reuse_a_previously_selected_count(self):
        self.counter.observe(SELECTED, 0.0)
        self.counter.observe(SELECTED, 0.2, frame="previous")
        self.counter.interrupt()
        self.counter.observe(ANIMATION, 0.4)
        self.counter.observe(REWARDS, 4)
        self.assertIsNone(self.counter.observe(REWARDS, 4.2).quantity)
        self.assertIsNone(self.counter.quantity_frame)

    def test_single_results_do_not_accept_a_conflicting_batch_quantity(self):
        self.counter.observe(SELECTED, 0.0)
        self.counter.observe(SELECTED, 0.2)
        self.counter.observe(ANIMATION, 0.4)
        self.counter.observe(Screen("single"), 3)
        self.assertIsNone(self.counter.observe(Screen("single"), 3.2).quantity)

    def test_one_fresh_selection_then_single_reward_counts_once(self):
        self.counter.observe(Screen("chooser", 1), 0)
        self.counter.observe(ANIMATION, .3)
        self.counter.observe(Screen("single"), 8)
        self.assertEqual(self.counter.observe(Screen("single"), 8.2).quantity, 1)
        self.assertIsNone(self.counter.observe(Screen("single"), 8.4))

    def test_result_after_a_stale_selection_has_no_confirmed_count(self):
        self.counter.observe(SELECTED, 0.0)
        self.counter.observe(SELECTED, 0.2)
        self.counter.observe(ANIMATION, 2.0)
        self.counter.observe(REWARDS, 5.0)
        self.assertIsNone(self.counter.observe(REWARDS, 5.2).quantity)

    def test_selected_numbers_without_a_result_do_not_count(self):
        for at in (0.0, 0.2, 0.4):
            self.assertIsNone(self.counter.observe(SELECTED, at))
        for at in (0.6, 2.0, 35.0):
            self.assertIsNone(self.counter.observe(ANIMATION, at))


class LedgerTests(unittest.TestCase):
    def test_old_reward_and_new_pair_survive_migration(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "history.sqlite3"
            old = sqlite3.connect(path)
            old.execute("""CREATE TABLE entries(id INTEGER PRIMARY KEY, created_at TEXT, quantity INTEGER,
                           pack_type TEXT, reason TEXT, screenshot_id TEXT)""")
            old.execute("INSERT INTO entries VALUES (1,'yesterday',1,'普通','奖励','older-id')")
            old.commit()
            old.close()
            ledger = Ledger(path)
            try:
                ledger.add(6, "普通", "已核对", b"reward", b"quantity")
                new, previous = ledger.list()
                self.assertIsNone(previous["quantity_screenshot_id"])
                self.assertEqual(previous["screenshot_id"], "older-id")
                for field, payload in (("screenshot_id", b"reward"), ("quantity_screenshot_id", b"quantity")):
                    self.assertEqual(new[field], hashlib.sha256(payload).hexdigest())
                    self.assertEqual(ledger.db.execute(
                        "SELECT webp,uploaded FROM pack_screenshots WHERE digest=?", (new[field],)
                    ).fetchone()[:], (payload, 0))
            finally:
                ledger.close()

    def test_pending_entries_can_be_completed_and_survive_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "history.sqlite3"
            ledger = Ledger(path)
            try:
                ledger.add(6, "普通（蓝色）", "结果已确认")
                ledger.add(None, UNKNOWN, "数量待补")
                pending, confirmed = ledger.list()
                self.assertIsNone(pending["quantity"])
                self.assertEqual(confirmed["quantity"], 6)
                ledger.confirm(pending["id"], 3)
                ledger.dismiss(confirmed["id"])
            finally:
                ledger.close()
            ledger = Ledger(path)
            try:
                self.assertEqual([row["quantity"] for row in ledger.list()], [3, 6])
            finally:
                ledger.close()


if __name__ == "__main__":
    unittest.main()
