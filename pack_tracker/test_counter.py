import hashlib
import sqlite3
import sys
import tempfile
import tkinter as tk
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, call, patch

import cv2
import numpy as np

from pack_tracker.counter import Counter, Entry
from pack_tracker.ledger import Ledger, SPARK_TYPES, is_spark_pack, normalize_pack_type
from pack_tracker.replay import CHOOSER_INTERVAL, PROBE_INTERVAL, SAMPLE_INTERVAL, CaptureSession, run_replay
from pack_tracker.vision import Button, LineReader, PackScreenDetector, Screen, UNKNOWN, crop_pixels, find_button


BLUE = "稀有"
CLIENT = Path(__file__).resolve().parents[1] / "client"
SELECTED = Screen("chooser", 6, BLUE, True)
ACTIVITY = "《Apex Legends》| 哥斯拉"
TRADITIONAL_ACTIVITY = "《Apex 英雄》| 哥吉拉"
ENGLISH_ACTIVITY = "Apex Legends | Godzilla"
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
        self.assertEqual((result.quantity, result.pack_type), (6, BLUE))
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

    def test_latest_selection_replaces_the_previous_one(self):
        self.counter.observe(Screen("chooser", 6, BLUE), 0, "6")
        self.counter.observe(Screen("chooser", 33, BLUE), .2, "33")
        self.counter.observe(Screen("chooser", 33, BLUE, True), .4, "held")
        self.counter.observe(ANIMATION, .6)
        self.counter.observe(REWARDS, 8)
        self.assertEqual(self.counter.observe(REWARDS, 8.2).quantity, 33)
        self.assertEqual(self.counter.quantity_frame, "33")

    def test_cancel_in_lobby_or_store_clears_the_selection(self):
        self.counter.observe(Screen("chooser", 6, BLUE), 0)
        self.counter.observe(Screen("chooser", 33, BLUE), .2)
        self.counter.observe(Screen("chooser", 33, BLUE, True), .4)
        for at, screen in ((.6, Screen("outside")), (1, ANIMATION), (2, Screen("outside"))):
            self.assertIsNone(self.counter.observe(screen, at))
        self.assertIsNone(self.counter.transition)
        self.assertIsNone(self.counter.quantity_frame)
        self.counter.observe(REWARDS, 8)
        self.assertIsNone(self.counter.observe(REWARDS, 8.2).quantity)

    def test_activity_holds_keep_the_amount_and_original_selection_frame(self):
        self.counter.observe(Screen("chooser", 2), 0, "开启 2 个")
        self.counter.observe(Screen("chooser", pack_type=ACTIVITY, holding=True), .17, "按住打开")
        self.counter.observe(Screen("chooser"), .34, "鼠标遮挡")
        self.counter.observe(Screen("chooser", pack_type=ACTIVITY, holding=True), .51)
        self.counter.observe(Screen("chooser", pack_type=ACTIVITY, holding=True), 1.04)
        self.counter.observe(ANIMATION, 1.2)
        self.counter.observe(REWARDS, 9)
        result = self.counter.observe(REWARDS, 9.2)
        self.assertEqual((result.quantity, result.pack_type), (2, ACTIVITY))
        self.assertEqual(self.counter.quantity_frame, "开启 2 个")

    def test_three_quick_identical_batches_each_count_once(self):
        results = []
        for start in (0, 10, 20):
            self.counter.observe(Screen("chooser", 50, BLUE), start, "开启 50 个")
            self.counter.observe(Screen("chooser", holding=True), start + .4)
            self.counter.observe(ANIMATION, start + .57)
            self.assertIsNone(self.counter.observe(REWARDS, start + 7))
            results.append(self.counter.observe(REWARDS, start + 7.17))
            self.assertIsNone(self.counter.observe(REWARDS, start + 7.34))
        self.assertEqual([(result.quantity, result.pack_type) for result in results], [(50, BLUE)] * 3)

    def test_unread_selection_change_disallows_reuse_during_hold(self):
        self.counter.observe(Screen("chooser", 6, BLUE), 0)
        self.counter.observe(Screen("chooser", selection_changed=True), .17)
        self.counter.observe(Screen("chooser", holding=True), .34)
        self.counter.observe(ANIMATION, .51)
        self.counter.observe(REWARDS, 7)
        self.assertIsNone(self.counter.observe(REWARDS, 7.17).quantity)

    def test_unresolved_upgrade_disagreement_becomes_pending(self):
        self.counter.observe(Screen("chooser", 6, BLUE), 0)
        self.counter.observe(Screen("chooser", 33, BLUE, True), .17)
        self.counter.observe(Screen("chooser", holding=True), .34)
        self.counter.observe(ANIMATION, .51)
        self.counter.observe(REWARDS, 7)
        self.assertIsNone(self.counter.observe(REWARDS, 7.17).quantity)


class VisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cv2.setNumThreads(1)
        # A static, 1920×1440 composition of game pixels with their original glyph proportions.
        cls.frame = cv2.imread(str(Path(__file__).with_name("test_data") / "chooser-4x3.webp"))

    def test_4x3_chooser_locates_title_and_reads_the_button(self):
        self.assertEqual(self.frame.shape[:2], (1440, 1920))
        self.assertEqual(PackScreenDetector().read(self.frame), Screen("chooser", 26, BLUE))

    def test_4x3_narrow_button_edges_are_located(self):
        frame = np.zeros_like(self.frame)
        left, top, right, bottom = 978, 1199, 1238, 1315
        for y in (top, bottom):
            cv2.line(frame, (left, y), (right, y), (230, 230, 230), 4)
        button = find_button(frame)
        self.assertIsNotNone(button)
        for actual, expected in zip((button.left, button.top, button.right, button.bottom),
                                    (left, top, right, bottom), strict=True):
            self.assertLessEqual(abs(actual - expected), 6)

    def test_title_accepts_overlay_noise_at_the_left_edge(self):
        frame = np.zeros_like(self.frame)
        for x in range(8, 230, 48):
            cv2.rectangle(frame, (x, 112), (x + 36, 157), (255, 255, 255), 4)
        cv2.line(frame, (0, 118), (8, 118), (255, 255, 255), 2)
        detector = PackScreenDetector()
        for label, page in (
            ("开启组合包", "chooser"), ("并启组合包", "chooser"), ("“组合包奖励", "batch"),
            ("開啟組合包", "chooser"), ("開啟 Apex 組合包", "chooser"), ("組合包獎勵", "batch"),
            ("12 - Open Apex Packs", "chooser"), ("Open Packs", "chooser"), ("Open Pack", "chooser"),
            ("pack rewards", "batch"), ("Apex Pack Rewards", "batch"),
            ("商店组合包奖励", "other"), ("购买组合包", "other"), ("購買組合包", "other"),
            ("Store", "other"), ("Store Apex Pack Rewards", "other"),
        ):
            with self.subTest(label=label), patch.object(detector.reader, "read", return_value=label) as read:
                self.assertEqual(detector._title(frame, 0), page)
                read.assert_called_once()

    def test_wide_english_title_is_read_at_the_ultrawide_safe_offset(self):
        detector = PackScreenDetector()
        height, width = 1440, 3438
        offset = (width - 2560) // 2
        frame = np.zeros((height, width, 3), dtype=np.uint8)
        for x in range(offset + 45, offset + 710, 31):
            cv2.rectangle(frame, (x, 112), (x + 22, 158), (255, 255, 255), 3)
        with patch.object(detector.reader, "read", return_value="APEX PACK REWARDS") as read:
            self.assertEqual(detector.read(frame), Screen("batch"))
            self.assertEqual(read.call_args.args[0], ("title", offset, .022))
            self.assertGreater(read.call_args.args[1].shape[1], .43 * height)

    def test_english_title_and_single_reward_with_local_ocr(self):
        detector = PackScreenDetector()
        frame = np.zeros((1440, 2560, 3), dtype=np.uint8)
        font = cv2.FONT_HERSHEY_SIMPLEX
        for label, page in (("OPEN APEX PACKS", "chooser"), ("APEX PACK REWARDS", "batch"),
                            ("STORE APEX PACK REWARDS", "other")):
            with self.subTest(label=label):
                frame.fill(0)
                cv2.putText(frame, label, (90, 150), font, 2.0, (255, 255, 255), 4)
                self.assertEqual(detector._title(frame, 0), page)
        frame.fill(0)
        cv2.putText(frame, "REMAINING", (1220, 1260), font, .86, (30, 100, 220), 2)
        cv2.putText(frame, "APEX PACKS", (1220, 1238), font, .86, (255, 255, 255), 2)
        self.assertEqual(detector.read(frame), Screen("single"))

    def test_lobby_navigation_returns_outside_in_all_three_languages(self):
        height, width = self.frame.shape[:2]
        detector = PackScreenDetector()
        for play, store, left_width, right_width, page in (
            ("游玩", "商店", 69, 69, "outside"), ("遊玩", "商店", 70, 69, "outside"),
            (" pLaY ", "sToRe", 47, 123, "outside"), ("PLAY", "REWARDS", 47, 123, "other"),
        ):
            with self.subTest(play=play, store=store):
                frame = np.zeros_like(self.frame)
                for offset, text_width in ((-.488, left_width), (.470, right_width)):
                    x = width // 2 + round(offset * height) - text_width // 2
                    cv2.rectangle(frame, (x, 35), (x + text_width - 1, 59), (255, 255, 255), -1)
                labels = {("menu", "play"): play, ("menu", "store"): store}
                with patch.object(detector.reader, "read", side_effect=lambda key, *_a, **_k: labels.get(key, "")):
                    self.assertEqual(detector.read(frame), Screen(page))

    def test_single_reward_caption_with_one_to_three_digits(self):
        detector = PackScreenDetector()
        for width, digit_count, caption_y, remaining, caption, glyphs in (
            (1920, 1, 1256, "剩余数", "APEX组合包", 3),
            (2560, 2, 1234, "剩 餘 數", "Apex 組合包", 3),
            (3438, 3, 1240, "剩余数", "APEX组合包", 3),
            (2560, 2, 1234, "re maining", "Apex Packs", 9),
        ):
            with self.subTest(width=width, digits=digit_count, remaining=remaining):
                frame = np.zeros((1440, width, 3), dtype=np.uint8)
                x = width // 2 - 60 + 25 * digit_count
                glyph_step, glyph_width = (15, 10) if glyphs == 9 else (21, 13)
                for offset in range(0, glyphs * glyph_step, glyph_step):
                    cv2.rectangle(frame, (x + offset, caption_y), (x + offset + glyph_width - 1, caption_y + 14),
                                  (30, 100, 220), -1)
                for offset in range(0, 144, 12):
                    cv2.rectangle(frame, (x + offset, caption_y - 22), (x + offset + 5, caption_y - 9),
                                  (245, 245, 245), -1)
                cv2.putText(frame, "9" * digit_count, (x - 27 * digit_count - 14, caption_y + 10),
                            cv2.FONT_HERSHEY_SIMPLEX, 1.25, (30, 100, 220), 3)
                labels = {"remaining": remaining, "apex": caption}
                with patch.object(detector.reader, "read", side_effect=lambda key, *_args, **_kw: labels[key]):
                    self.assertTrue(detector._single(frame))
                    for invalid in ("购买组合包", "APEX COINS", "PACKS"):
                        labels["apex"] = invalid
                        self.assertFalse(detector._single(frame))
                    labels.update(remaining="PRICE", apex=caption)
                    self.assertFalse(detector._single(frame))

    def test_hovered_orange_button_reads_centered_single_selection(self):
        frame = self.frame.copy()
        button = find_button(frame)
        self.assertIsNotNone(button)
        left, top, right, bottom = button.left, button.top, button.right, button.bottom
        width, depth = right - left, bottom - top
        row = frame[top + round(.28 * depth):top + round(.73 * depth), left:right]
        row[:] = 0
        cv2.rectangle(row, (round(.29 * width), 4), (round(.65 * width), 24), (255, 255, 255), -1)
        detector = PackScreenDetector()
        for label in ("开启 1 个", "open 1"):
            with self.subTest(label=label), patch.object(detector, "_pack_type", return_value=BLUE), patch.object(
                    detector.reader, "read") as read:
                read.side_effect = lambda _key, line, **_kw: label if line.shape[1] > .34 * width else ""
                self.assertEqual(detector._chooser(frame, replace(button, orange=True)), Screen("chooser", 1, BLUE))
                self.assertEqual([call.args[0] for call in read.call_args_list], ["open-button"])

    def test_chooser_reads_counts_and_rejects_prices_on_the_main_button(self):
        detector = PackScreenDetector()
        frame = np.zeros_like(self.frame)
        button = Button(990, 1200, 1390, 1320, False)
        cv2.rectangle(frame, (1070, 1250), (1310, 1270), (255, 255, 255), -1)
        for label, quantity in (
            ("开启 1 个", 1), ("開啟 5 個", 5), ("開啟 20", 20), ("OPEN 1", 1), ("Open 50 packs", 50),
            ("75,000", None), ("50", None), ("OPEN 75,000 PACKS", None), ("OPEN 0", None),
            ("OPEN 1000", None), ("BUY 50 PACKS", None),
        ):
            with self.subTest(label=label), patch.object(detector, "_pack_type", return_value=BLUE), patch.object(
                    detector.reader, "read", side_effect=lambda _key, line: label if line.shape[1] == 241 else ""):
                self.assertEqual(detector._chooser(frame, button),
                                 Screen("chooser", quantity, BLUE, selection_changed=quantity is None))

    def test_chooser_reads_multilingual_hold_label_and_upgrade_line(self):
        detector = PackScreenDetector()
        frame = np.zeros_like(self.frame)
        button = Button(990, 1200, 1390, 1320, True)
        cv2.rectangle(frame, (1130, 1250), (1320, 1270), (255, 255, 255), -1)
        cv2.rectangle(frame, (1060, 1115), (1340, 1130), (255, 255, 255), -1)
        for hold, upgrade, quantity in (
            ("按住打开", "升级 50 个", 50), ("按住開啟", "升級 20 個", 20),
            ("按住打開", "升級 30", 30), ("hold to open", "UPGRADE 50", 50),
            ("HOLD TO OPEN", "upgrade 50 packs", 50), ("按餐開啟", "", None), ("HOLD T0 OPEN", "", None),
            ("Hold to open", "", None),
        ):
            with self.subTest(hold=hold, upgrade=upgrade), patch.object(detector, "_pack_type", return_value=BLUE):
                def read_label(key, line, **_options):
                    if key == "hold-button" and line.shape[1] == 191:
                        return hold
                    if key == "upgrade" and line.shape[1] == 281:
                        return upgrade
                    return ""

                with patch.object(detector.reader, "read", side_effect=read_label):
                    self.assertEqual(detector._chooser(frame, button), Screen("chooser", quantity, BLUE, holding=True))

    def test_upgrade_reader_rejects_price_and_unlabelled_numbers(self):
        detector = PackScreenDetector()
        button = replace(find_button(self.frame), orange=True)
        for price in ("75,000", "75000", "升级75000个", "升級 75,000 個", "UPGRADE 75,000", "50"):
            with self.subTest(price=price), patch.object(detector.reader, "read") as read:
                read.side_effect = lambda key, _line, **_options: {
                    "open-button": "", "hold-button": "按餐打开", "upgrade": price, "type": "稀有",
                }[key]
                self.assertEqual(detector._chooser(self.frame, button), Screen("chooser", pack_type=BLUE, holding=True))

    def test_type_reader_accepts_dynamic_labels_and_rejects_other_controls(self):
        detector = PackScreenDetector()
        button = find_button(self.frame)
        for text, expected in (
            ("稀 有", BLUE), ("史诗", "史诗"), ("传说", "传说"),
            ("R aRe", BLUE), ("史詩", "史诗"), ("ePIC", "史诗"), ("傳 說", "传说"),
            ("傳說級", "传说"), ("legendary", "传说"),
            (" |  《ApexLegends》丨 哥斯拉 · ", ACTIVITY),
            ("《ApexLegends》 哥斯拉", ACTIVITY),
            ("《Apex 英雄》｜ 哥吉拉", TRADITIONAL_ACTIVITY), ("Apex Legends | Godzilla", ENGLISH_ACTIVITY),
            ("· 星際活動 ·", "星際活動"), ("· Galactic  Anniversary ·", "Galactic  Anniversary"),
            ("Threshold", "Threshold"),
            (" · 星际 活动！ ", "星际 活动"), ("星际活动 2026", "星际活动 2026"),
            ("75,000", UNKNOWN), ("金币 75,000", UNKNOWN), ("升级 50 个", UNKNOWN),
            ("开启 21 个", UNKNOWN), ("按住打开", UNKNOWN), ("心愿单", UNKNOWN), ("箱", UNKNOWN),
            ("升級 50 個", UNKNOWN), ("開啟 50 個", UNKNOWN), ("願望清單", UNKNOWN),
            ("價格", UNKNOWN), ("購買", UNKNOWN), ("剩餘", UNKNOWN), ("打開", UNKNOWN),
            ("Open 50 Packs", UNKNOWN), ("HoldToOpen", UNKNOWN), ("Upgrade 50", UNKNOWN),
            ("Wish List", UNKNOWN), ("PRICE", UNKNOWN), ("BUY", UNKNOWN), ("Remaining", UNKNOWN),
            ("Packs", UNKNOWN), ("GetApexPacks", UNKNOWN), ("RESET", UNKNOWN), ("MAX", UNKNOWN),
            ("Gold $75", UNKNOWN), ("50", UNKNOWN), ("ABC", UNKNOWN),
        ):
            with self.subTest(text=text), patch.object(detector.reader, "read", return_value=text):
                self.assertEqual(detector._pack_type(self.frame, button), expected)


    def test_red_and_crimson_labels_stay_above_the_orange_button(self):
        detector = PackScreenDetector()
        button = Button(600, 620, 820, 679, True)
        hsv = np.zeros((720, 1280, 3), np.uint8)
        hsv[620:624, 600:820] = (10, 250, 240)
        with patch.object(detector.reader, "read", return_value="绯红神话") as read:
            self.assertEqual(detector._pack_type(cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR), button), UNKNOWN)
            read.assert_not_called()
            for hue in (0, 13, 166, 179):
                with self.subTest(hue=hue):
                    for x in range(655, 745, 12):
                        hsv[580:592, x:x + 6] = (hue, 240, 235)
                    self.assertEqual(detector._pack_type(cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR), button), "绯红神话")
            self.assertEqual(read.call_count, 4)

    def test_title_groupings_use_independent_cache_keys(self):
        detector = PackScreenDetector()
        frame = np.zeros((720, 1280, 3), np.uint8)
        for x in (*range(20, 117, 12), *range(141, 190, 12)):
            frame[38:62, x:x + 6] = 255
        with patch.object(detector.reader, "read", side_effect=("", "组合包奖励", "", "开启组合包")) as read:
            self.assertEqual(detector._title(frame, 0), "batch")
            self.assertEqual(detector._title(frame, 10), "chooser")
        self.assertEqual([invocation.args[0] for invocation in read.call_args_list],
                         [("title", 0, .022), ("title", 0, .037), ("title", 10, .022), ("title", 10, .037)])

    def test_clipped_rois_do_not_wrap_to_the_opposite_edge(self):
        frame = np.zeros((720, 960, 3), np.uint8)
        frame[-20:] = 255
        self.assertEqual(crop_pixels(frame, -20, -6, 10, 10).shape, (10, 10, 3))
        self.assertFalse(crop_pixels(frame, -20, -6, 10, 10).any())
        self.assertEqual(crop_pixels(frame, -30, -30, -4, -2).size, 0)
        detector = PackScreenDetector()
        button = Button(-60, 2, 5, 8, True)
        self.assertEqual(detector._chooser(frame, button), Screen("chooser"))
        self.assertEqual(detector._title(frame, frame.shape[1] + 10), "other")
        self.assertFalse(detector._single(frame[:, :1]))
        self.assertIsNone(find_button(frame[:, :0]))

    def test_model_path_priority_and_missing_model_error(self):
        with tempfile.TemporaryDirectory() as folder, patch("pack_tracker.vision.DATA", Path(folder)), patch.dict(
                "os.environ", {"APEX_OCR_MODEL": str(Path(folder) / "override.onnx")}):
            from rapidocr.ch_ppocr_rec import TextRecognizer

            packaged = Path(folder) / "PP-OCRv6_rec_small.onnx"
            override = Path(folder) / "override.onnx"
            packaged.touch()
            override.touch()
            with patch.object(TextRecognizer, "__init__", return_value=None) as load:
                LineReader()._load()
                self.assertEqual(load.call_args.args[0].model_path, str(override))
                override.unlink()
                LineReader()._load()
                self.assertEqual(load.call_args.args[0].model_path, str(packaged))
            packaged.unlink()
            with patch("pack_tracker.vision.__file__", str(Path(folder) / "pack_tracker" / "vision.py")):
                with self.assertRaisesRegex(OSError, "请设置 APEX_OCR_MODEL"):
                    LineReader()._load()


class CaptureSessionTests(unittest.TestCase):
    @patch("pack_tracker.replay.PackScreenDetector")
    def test_lazy_session_warms_once_before_recognizing_the_first_frame(self, detector):
        session = CaptureSession(warm_up=False)
        instance = detector.return_value
        instance.read.return_value = ANIMATION
        session.interrupt()
        self.assertEqual(instance.method_calls, [])
        frame = object()
        session.read(frame, 0)
        session.interrupt()
        session.read(frame, 1)
        self.assertEqual(instance.method_calls, [call.warm_up(), call.read(frame), call.read(frame)])

    @patch("pack_tracker.replay.PackScreenDetector")
    def test_chooser_increases_sampling_rate(self, detector):
        session = CaptureSession()
        self.assertEqual(session.interval, PROBE_INTERVAL)
        for index, (screen, interval) in enumerate((
                (ANIMATION, PROBE_INTERVAL), (Screen("chooser", 1, BLUE), CHOOSER_INTERVAL),
                (ANIMATION, SAMPLE_INTERVAL), (Screen("single"), SAMPLE_INTERVAL),
                (Screen("outside"), SAMPLE_INTERVAL), (ANIMATION, PROBE_INTERVAL))):
            with self.subTest(screen=screen):
                detector.return_value.read.return_value = screen
                session.read(None, index / 10)
                self.assertEqual(session.interval, interval)

    @patch("pack_tracker.replay.PackScreenDetector")
    @patch("pack_tracker.replay.cv2.VideoCapture")
    def test_offline_replay_reads_a_selection_visible_for_only_six_frames(self, video_capture, detector):
        video = video_capture.return_value
        video.get.side_effect = {cv2.CAP_PROP_FPS: 60, cv2.CAP_PROP_FRAME_COUNT: 75,
                                 cv2.CAP_PROP_FRAME_WIDTH: 1920, cv2.CAP_PROP_FRAME_HEIGHT: 1080}.__getitem__
        decoded = iter(range(75))
        video.grab.side_effect = lambda: next(decoded, None) is not None
        video.retrieve.side_effect = lambda: (True, video.grab.call_count - 1)

        def read(frame):
            if frame < 24:
                return Screen("chooser", 6, BLUE)
            if frame < 30:
                return Screen("chooser", 5, BLUE)
            if frame < 45:
                return Screen("chooser", pack_type=BLUE, holding=True)
            return ANIMATION if frame < 53 else REWARDS

        detector.return_value.read.side_effect = read
        entries = run_replay("selection.mp4")
        self.assertEqual([(entry.quantity, entry.pack_type) for entry in entries], [(5, BLUE)])
        video.release.assert_called_once()


class LedgerTests(unittest.TestCase):
    def test_delete_and_dismiss_remove_only_unreferenced_receipts_and_adjust_totals(self):
        with tempfile.TemporaryDirectory() as folder, closing(Ledger(Path(folder) / "history.sqlite3")) as ledger:
            self.assertEqual(ledger.db.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            self.assertEqual(ledger.db.execute("PRAGMA busy_timeout").fetchone()[0], 5000)
            ledger.add(5, BLUE, "已确认", b"shared", b"first-only")
            ledger.add(3, BLUE, "已确认")
            ledger.add(None, ACTIVITY, "数量待补", b"last-only", b"shared")
            pending, kept, removed = ledger.list()

            def receipts():
                return {row[0] for row in ledger.db.execute("SELECT webp FROM pack_screenshots")}

            ledger.dismiss(removed["id"])
            self.assertEqual(receipts(), {b"shared", b"first-only", b"last-only"})
            self.assertEqual(ledger.spark_total(), 8)
            self.assertTrue(ledger.delete(removed["id"]))
            self.assertFalse(ledger.delete(removed["id"]))
            self.assertEqual(ledger.spark_total(), 3)
            self.assertEqual(receipts(), {b"shared", b"last-only"})
            ledger.dismiss(pending["id"])
            self.assertEqual(receipts(), set())
            self.assertTrue(ledger.delete(kept["id"]))
            self.assertEqual(ledger.type_counts(), [])
            ledger.add(None, BLUE, "数量待补", b"pending-only")
            self.assertTrue(ledger.delete(ledger.list()[0]["id"]))
            self.assertEqual(receipts(), set())
            ledger.add(None, BLUE, "数量待补", b"shared-manual")
            pending = ledger.list()[0]
            with ledger.db:
                ledger.db.execute("CREATE TABLE manual_adjustments (quantity_screenshot_id TEXT)")
                ledger.db.execute("INSERT INTO manual_adjustments VALUES (?)", (pending["screenshot_id"],))
            ledger.dismiss(pending["id"])
            self.assertEqual(receipts(), {b"shared-manual"})

    def test_update_entry_changes_quantity_and_pack_type_and_rolls_back_with_counts(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "history.sqlite3"
            with closing(Ledger(path)) as ledger, closing(Ledger(path)) as other:
                ledger.add(5, BLUE, "已确认", b"reward")
                ledger.add(None, UNKNOWN, "数量待补")
                pending, confirmed = ledger.list()
                self.assertTrue(ledger.update_entry(confirmed["id"], 2, " Rare "))
                self.assertEqual(other.spark_total(), 2)
                self.assertTrue(other.update_entry(confirmed["id"], 3, ACTIVITY))
                self.assertEqual(ledger.spark_total(), 0)
                self.assertTrue(ledger.update_entry(pending["id"], 4, "傳說級"))
                self.assertFalse(ledger.update_entry(1000, 1, BLUE))
                self.assertEqual([(r["quantity"], r["pack_type"], r["reason"]) for r in other.list()],
                                 [(4, "传说", "已手动补填"), (3, ACTIVITY, "已确认")])
                self.assertEqual(ledger.list()[1]["screenshot_id"], confirmed["screenshot_id"])
                with ledger.db:
                    ledger.db.execute("""CREATE TRIGGER reject_count BEFORE INSERT ON pack_type_counts
                                         BEGIN SELECT RAISE(ABORT, 'count failure'); END""")
                    ledger.db.execute("""CREATE TRIGGER reject_cleanup BEFORE DELETE ON pack_screenshots
                                         BEGIN SELECT RAISE(ABORT, 'cleanup failure'); END""")
                with self.assertRaisesRegex(sqlite3.IntegrityError, "count failure"):
                    ledger.update_entry(confirmed["id"], 6, BLUE)
                with self.assertRaisesRegex(sqlite3.IntegrityError, "cleanup failure"):
                    ledger.delete(confirmed["id"])
                with self.assertRaises(sqlite3.IntegrityError):
                    ledger.update_entry(pending["id"], 0, BLUE)
                self.assertEqual(ledger.spark_total(), 4)
                self.assertEqual(ledger.event_counts()[0]["count"], 3)
                self.assertEqual(other.list()[1]["quantity"], 3)
                self.assertEqual(ledger.db.execute("SELECT webp FROM pack_screenshots").fetchone()[0], b"reward")

    def test_pack_type_normalization_and_spark_membership(self):
        for name, aliases in (
            ("稀有", ("稀有", " 普通（蓝色） ", " Rare ", "r A r E")),
            ("史诗", ("史诗", "史 詩", "史诗（紫色）", "Epic")),
            ("传说", ("传说", "傳說", "傳 說 級", "传说（金色）", " LEGENDARY ")),
        ):
            for alias in aliases:
                with self.subTest(alias=alias):
                    self.assertEqual(normalize_pack_type(alias), name)
                    self.assertTrue(is_spark_pack(alias))
        for text, expected in (("  ", UNKNOWN), (" 哥斯拉 ", "哥斯拉"), (ACTIVITY, ACTIVITY),
                               (TRADITIONAL_ACTIVITY, TRADITIONAL_ACTIVITY), (ENGLISH_ACTIVITY, ENGLISH_ACTIVITY),
                               (" Galactic  Anniversary ", "Galactic  Anniversary")):
            with self.subTest(text=text):
                self.assertEqual(normalize_pack_type(text), expected)
                self.assertFalse(is_spark_pack(text))

    def test_type_counts_accumulate_and_keep_events_separate(self):
        with tempfile.TemporaryDirectory() as folder, closing(Ledger(Path(folder) / "history.sqlite3")) as ledger:
            self.assertEqual(ledger.spark_total(), 0)
            self.assertEqual(ledger.type_counts(), [])
            for name, quantity in ((BLUE, 50), (BLUE, 50), (BLUE, 21), ("史诗", 8), ("传说", 9),
                                   ("哥斯拉", 2), ("星际活动", 3), ("周年活动", 2), ("  ", 150)):
                ledger.add(quantity, name, "已确认")
            ledger.add(None, "未确认活动", "数量待补")
            counts = ledger.type_counts()
            self.assertEqual([(row["pack_type"], row["count"], row["is_spark"]) for row in counts], [
                (BLUE, 121, 1), ("史诗", 8, 1), ("传说", 9, 1), ("星际活动", 3, 0),
                ("周年活动", 2, 0), ("哥斯拉", 2, 0), (UNKNOWN, 150, 0),
            ])
            self.assertTrue(all(row["updated_at"] for row in counts))
            self.assertEqual(ledger.event_counts(), counts[3:-1])
            self.assertEqual(ledger.spark_total(), 138)
            self.assertEqual(ledger.list()[1]["pack_type"], UNKNOWN)

    def test_localized_add_and_confirm_merge_standard_types_and_keep_activity_names(self):
        with tempfile.TemporaryDirectory() as folder, closing(Ledger(Path(folder) / "history.sqlite3")) as ledger:
            for names in (("稀有", "Rare"), ("史诗", "史詩", "Epic"), ("传说", "傳說", "傳說級", "Legendary"),
                          (ACTIVITY,), (TRADITIONAL_ACTIVITY,), (ENGLISH_ACTIVITY,)):
                for alias in names:
                    ledger.add(1, alias, "已确认")
                    ledger.add(None, alias, "数量待补")
                    pending = ledger.list()[0]
                    self.assertEqual(pending["pack_type"], names[0])
                    ledger.confirm(pending["id"], 2)
            self.assertEqual({row["pack_type"]: (row["count"], row["is_spark"]) for row in ledger.type_counts()}, {
                "稀有": (6, 1), "史诗": (9, 1), "传说": (12, 1),
                ACTIVITY: (3, 0), TRADITIONAL_ACTIVITY: (3, 0), ENGLISH_ACTIVITY: (3, 0),
            })
            self.assertEqual(ledger.spark_total(), 27)

    def test_legacy_counts_backfill_once_and_merge_normalized_names(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "history.sqlite3"
            with closing(sqlite3.connect(path)) as old, old:
                old.execute("""CREATE TABLE entries(id INTEGER PRIMARY KEY, created_at TEXT, quantity INTEGER,
                               pack_type TEXT, reason TEXT)""")
                old.executemany("INSERT INTO entries (created_at, quantity, pack_type, reason) VALUES ('old', ?, ?, '旧账本')",
                                [(50, "普通（蓝色）"), (21, " Rare "), (3, "史詩"), (4, "傳說級"),
                                 (2, "活动（哥斯拉）"), (None, " Epic ")])

            for _ in range(2):
                with closing(Ledger(path)) as ledger:
                    self.assertEqual([(row["pack_type"], row["count"], row["is_spark"])
                                      for row in ledger.type_counts()],
                                     [(BLUE, 71, 1), ("史诗", 3, 1), ("传说", 4, 1), ("活动（哥斯拉）", 2, 0)])
                    self.assertEqual(ledger.spark_total(), 78)
            with closing(Ledger(path)) as ledger:
                self.assertEqual(ledger.list()[0]["pack_type"], "史诗")
                ledger.confirm(ledger.list()[0]["id"], 2)
                self.assertEqual(ledger.spark_total(), 80)

    def test_existing_summary_migrates_localized_aliases_once(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "history.sqlite3"
            with closing(Ledger(path)) as old:
                old.add(3, BLUE, "已确认")
                with old.db:
                    old.db.execute("INSERT INTO pack_type_counts VALUES (' RARE ', 5, 0, '2025-01-01')")
                    old.db.execute("INSERT INTO entries (created_at, quantity, pack_type, reason) "
                                   "VALUES ('2025-01-01', 5, ' RARE ', '已确认')")
            for _ in range(2):
                with closing(Ledger(path)) as ledger:
                    self.assertEqual([row["pack_type"] for row in ledger.list()], [BLUE, BLUE])
                    self.assertEqual([(row["pack_type"], row["count"], row["is_spark"])
                                      for row in ledger.type_counts()], [(BLUE, 8, 1)])
                    self.assertEqual(ledger.spark_total(), 8)

    def test_confirm_updates_summary_once_and_rolls_back_on_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "history.sqlite3"
            with closing(Ledger(path)) as ledger, closing(Ledger(path)) as retry:
                ledger.add(3, "史诗", "已确认")
                ledger.add(None, " 史诗（紫色） ", "数量待补")
                pending = ledger.list()[0]
                self.assertEqual(pending["pack_type"], "史诗")
                self.assertEqual(ledger.spark_total(), 3)
                with self.assertRaises(sqlite3.IntegrityError):
                    ledger.confirm(pending["id"], -1)
                self.assertIsNone(ledger.list()[0]["quantity"])
                self.assertEqual(ledger.spark_total(), 3)
                ledger.confirm(pending["id"], 5)
                retry.confirm(pending["id"], 8)
                self.assertEqual(ledger.type_counts()[0]["count"], 8)
                self.assertEqual(retry.spark_total(), 8)
                ledger.add(None, "星际活动", "数量待补")
                ledger.confirm(ledger.list()[0]["id"], 2)
                self.assertEqual(ledger.event_counts()[0]["count"], 2)
                self.assertEqual(ledger.spark_total(), 8)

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


class WindowDetectionTests(unittest.TestCase):
    def setUp(self):
        with patch.object(sys, "path", [str(CLIENT), *sys.path]):
            import capture

        self.capture = capture
        capture._clear_apex_window_cache()
        self.addCleanup(capture._clear_apex_window_cache)

    def test_cached_identity_uses_hwnd_and_pid_and_known_non_apex_never_uses_title(self):
        capture = self.capture
        pid = 123

        def window_pid(_hwnd, target):
            target._obj.value = pid

        def image_name(_process, _flags, path, _length):
            path.value = r"C:\Browser\browser.exe" if pid == 123 else r"C:\Games\r5apex_dx12.exe"
            return True

        with patch.object(capture._user, "GetWindowThreadProcessId", side_effect=window_pid), patch.object(
                capture._kernel, "OpenProcess", return_value=42) as opened, patch.object(
                capture._kernel, "QueryFullProcessImageNameW", side_effect=image_name), patch.object(
                capture._kernel, "CloseHandle") as closed, patch.object(capture._user, "GetWindowTextW") as title:
            self.assertFalse(capture._is_apex_window(100))
            self.assertFalse(capture._is_apex_window(100))
            title.assert_not_called()
            pid = 456
            self.assertTrue(capture._is_apex_window(100, allow_title=False))
            self.assertTrue(capture._is_apex_window(100))
            self.assertTrue(capture._is_apex_window(200))
            self.assertEqual(opened.call_args_list, [call(0x1000, False, 123), call(0x1000, False, 456),
                                                     call(0x1000, False, 456)])
            self.assertEqual(closed.call_args_list, [call(42)] * 3)

    def test_failed_process_lookup_respects_title_flag_and_cache_limit(self):
        capture = self.capture

        def window_pid(hwnd, target):
            target._obj.value = hwnd + 1

        def window_title(_hwnd, title, _length):
            title.value = "Apex Legends™"

        with patch.object(capture._user, "GetWindowThreadProcessId", side_effect=window_pid), patch.object(
                capture._kernel, "OpenProcess", side_effect=[0, 42, *([0] * 64)]) as opened, patch.object(
                capture._kernel, "QueryFullProcessImageNameW", return_value=False), patch.object(
                capture._kernel, "CloseHandle"), patch.object(capture._user, "GetWindowTextW", side_effect=window_title):
            self.assertFalse(capture._is_apex_window(0, allow_title=False))
            self.assertTrue(capture._is_apex_window(0))
            opened.assert_called_once()
            self.assertTrue(capture._is_apex_window(1))
            for hwnd in range(2, 65):
                self.assertFalse(capture._is_apex_window(hwnd, allow_title=False))
            self.assertTrue(capture._is_apex_window(0))
            self.assertEqual(opened.call_count, 66)


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(sys, "path", [str(CLIENT), *sys.path]):
            from pack_tracker import desktop

        cls.desktop = desktop

    def test_standalone_receipts_load_locally_and_update_only_opens_browser_on_click(self):
        from pack_tracker import standalone_services as services

        with tempfile.TemporaryDirectory() as folder, patch.object(self.desktop.Desktop, "start"), patch.object(
                services.webbrowser, "open") as browser, patch.object(services, "show_screenshot") as view, patch(
                "urllib.request.urlopen", side_effect=AssertionError("unexpected network request")), patch(
                "subprocess.Popen", side_effect=AssertionError("unexpected process")), patch.object(
                services, "Event", wraps=services.Event) as wake:
            root = tk.Tk()
            desktop = self.desktop.Desktop(root, folder=folder)
            try:
                self.assertIsInstance(desktop.receipts, services.LocalPackReceipts)
                self.assertFalse(hasattr(desktop.receipts, "worker"))
                wake.assert_called_once()
                self.assertFalse(desktop.receipts.wake.is_set())
                desktop.db.add(1, BLUE, "已确认", b"receipt")
                digest = desktop.db.list()[0]["screenshot_id"]
                self.assertEqual(desktop.receipts.load(digest), (b"receipt", "本机截图"))
                desktop.receipts.show(root, digest, "开箱奖励")
                self.assertEqual(view.call_args.args[:3], (root, "开箱奖励截图", f"开箱奖励-{digest[:12]}.webp"))
                self.assertEqual(view.call_args.args[3](), (b"receipt", "本机截图"))
                with self.assertRaisesRegex(ValueError, "没有这张截图"):
                    desktop.receipts.load("0" * 64)
                with desktop.db.db as database:
                    database.execute("UPDATE pack_screenshots SET webp=? WHERE digest=?", (b"new", digest))
                with self.assertRaisesRegex(ValueError, "截图校验失败"):
                    desktop.receipts.load(digest)
                browser.assert_not_called()
                sidebar = next(widget for widget in root.winfo_children() if type(widget) is tk.Frame)
                widgets = [widget for widget in sidebar.winfo_children() if "text" in widget.keys()]
                self.assertIn("v1.2.1", [widget.cget("text") for widget in widgets])
                next(widget for widget in widgets if widget.cget("text") == "检查更新").invoke()
                browser.assert_called_once_with(services.RELEASES_URL)
            finally:
                desktop.close()

    def test_manual_edit_and_delete_refresh_the_spark_and_type_pills(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(self.desktop.Desktop, "start"):
            root = tk.Tk()
            desktop = self.desktop.Desktop(root, folder=folder)
            try:
                self.assertTrue(desktop.edit_button.instate(["disabled"]))
                self.assertTrue(desktop.delete_button.instate(["disabled"]))

                def fill(title, expected_amount, expected_type, options, quantity, pack_type):
                    window = next(widget for widget in root.winfo_children() if isinstance(widget, tk.Toplevel))
                    try:
                        self.assertEqual(window.title(), title)
                        pane = window.winfo_children()[0]
                        amount = pane.grid_slaves(row=0, column=1)[0]
                        name = pane.grid_slaves(row=1, column=1)[0]
                        self.assertEqual((amount.get(), name.get()), (expected_amount, expected_type))
                        self.assertEqual(tuple(name.cget("values")), options)
                        self.assertEqual(str(name.cget("state")), "normal")
                        amount.delete(0, "end")
                        amount.insert(0, str(quantity))
                        name.set(pack_type)
                        pane.grid_slaves(row=3)[0].winfo_children()[-1].invoke()
                    except Exception as exc:
                        errors.append(exc)
                        window.destroy()

                errors = []
                root.update()
                root.after(100, fill, "手动补记", "", BLUE, SPARK_TYPES, 5, BLUE)
                desktop.manual()
                self.assertEqual(errors, [])
                self.assertEqual((desktop.total.get(), desktop.spark_total.get()), ("5", "5"))
                desktop.store(lambda: desktop.db.add(None, ACTIVITY, "数量待补"))
                confirmed = str(desktop.db.list()[1]["id"])
                desktop.table.selection_set(confirmed)
                desktop.selection()
                self.assertTrue(desktop.edit_button.instate(["!disabled"]))
                self.assertTrue(desktop.delete_button.instate(["!disabled"]))
                root.after(100, fill, "修改记录", "5", BLUE, (*SPARK_TYPES, ACTIVITY), 3, "绯红神话")
                desktop.edit_button.invoke()
                self.assertEqual(errors, [])
                self.assertEqual((desktop.total.get(), desktop.spark_total.get()), ("3", "0"))
                self.assertIn(("绯红神话", 3), desktop.shown_type_counts)
                self.assertIn((BLUE, 0), desktop.shown_type_counts)
                with patch.object(self.desktop.messagebox, "askyesno", side_effect=(False, True)) as confirm:
                    desktop.delete_button.invoke()
                    self.assertEqual(desktop.total.get(), "3")
                    desktop.delete_button.invoke()
                    self.assertEqual(confirm.call_count, 2)
                self.assertEqual((desktop.total.get(), desktop.spark_total.get(), desktop.pending.get()), ("0", "0", "1"))
                self.assertEqual(desktop.shown_type_counts, tuple((name, 0) for name in SPARK_TYPES))
                self.assertTrue(desktop.delete_button.instate(["disabled"]))
                desktop.table.selection_set(str(desktop.db.list()[0]["id"]))
                desktop.selection()
                self.assertTrue(desktop.edit_button.instate(["!disabled"]))
                self.assertTrue(desktop.delete_button.instate(["!disabled"]))
            finally:
                desktop.close()

    def test_replay_window_shows_normalized_type_totals_and_pending_batches(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(self.desktop.Desktop, "start"):
            root = tk.Tk()
            desktop = self.desktop.Desktop(root, folder=folder)
            try:
                batches = [Entry(i, quantity, name, "结果", "batch") for i, (quantity, name) in enumerate(
                    ((50, "RARE"), (72, BLUE), (2, ACTIVITY), (None, UNKNOWN), (4, "史詩")))]
                desktop.display_replay([("第一段.mp4", batches[:2]), ("第二段.mp4", batches[2:])])
                window = next(widget for widget in root.winfo_children() if isinstance(widget, tk.Toplevel))
                pane = window.winfo_children()[0]
                self.assertEqual(pane.grid_slaves(row=0)[0].cget("text"), "总计 128 个 · 火花计数 126 · 5 批 · 1 批待补")
                self.assertEqual(pane.grid_slaves(row=1)[0].cget("text"), f"稀有 122 · 史诗 4 · {ACTIVITY} 2")
            finally:
                desktop.close()

    def test_replay_cli_configures_utf8_and_exits_cleanly_with_or_without_a_console(self):
        desktop = self.desktop
        stdout, stderr = Mock(), Mock()
        with patch.object(sys, "argv", ["desktop.py", "--replay", "中文.mp4"]), patch.object(
                desktop, "replay_cli", side_effect=ValueError("无法打开视频：中文.mp4")), patch.object(
                desktop.messagebox, "showerror") as dialog:
            for streams in ((stdout, stderr), (None, None)):
                with patch.object(sys, "stdout", streams[0]), patch.object(sys, "stderr", streams[1]):
                    with self.assertRaises(SystemExit) as exited:
                        desktop.main()
                    self.assertEqual(exited.exception.code, 1)
            dialog.assert_not_called()
        for stream in stdout, stderr:
            stream.reconfigure.assert_called_once_with(encoding="utf-8", errors="replace")
        stderr.write.assert_any_call("回放失败：无法打开视频：中文.mp4")

    def test_type_pills_refresh_and_wrap_in_standalone_and_embedded_modes(self):
        with patch.object(sys, "path", [str(CLIENT), *sys.path]):
            import pack_receipts

        Desktop, configure_style = self.desktop.Desktop, self.desktop.configure_style

        for embedded in (False, True):
            with self.subTest(embedded=embedded), tempfile.TemporaryDirectory() as folder, patch.object(
                    pack_receipts, "PackReceipts") as receipts, patch.object(
                    Desktop, "start") as start:
                root = tk.Tk()
                root.tk.call("tk", "scaling", 2.0 if embedded else 96 / 72)
                errors = []
                root.report_callback_exception = lambda *error: errors.append(error)
                panel = None
                total = None
                if embedded:
                    root.geometry("460x660")
                    configure_style(root)
                    panel = tk.Frame(root)
                    panel.pack(fill="both", expand=True)
                    (Path(folder) / "capture-paused").touch()
                    total = tk.StringVar(master=root, value="42")
                desktop = None
                try:
                    desktop = Desktop(root, panel=panel, folder=folder, total_var=total,
                                      on_change=(lambda: None) if embedded else None)
                    root.update()
                    if embedded:
                        start.assert_not_called()
                        receipts.assert_called_once_with(Path(folder) / "history.sqlite3")
                    else:
                        receipts.assert_not_called()
                    widths = [card.winfo_width() for card, *_ in desktop.fact_cards]
                    self.assertLessEqual(max(widths) - min(widths), 1)
                    self.assertEqual(desktop.spark_total.get(), "0")
                    self.assertEqual([pill.itemcget(pill.label, "text") for pill in desktop.type_flow.items],
                                     list(SPARK_TYPES))
                    self.assertTrue(all(pill.itemcget(pill.count, "text") == "0"
                                        for pill in desktop.type_flow.items))
                    long_name = "星际活动 " * 12 + "特别组合包"
                    for amount, name in ((121, BLUE), (2, ACTIVITY), (None, "史诗"), (3, long_name)):
                        self.assertTrue(desktop.store(lambda: desktop.db.add(amount, name, "测试")))
                    root.update()
                    self.assertEqual((desktop.total.get(), desktop.spark_total.get(), desktop.pending.get()),
                                     ("42" if embedded else "126", "121", "1"))
                    self.assertEqual({pill.itemcget(pill.label, "text"): pill.itemcget(pill.count, "text")
                                      for pill in desktop.type_flow.items},
                                     {BLUE: "121", "史诗": "0", "传说": "0", long_name: "3", ACTIVITY: "2"})
                    self.assertGreater(desktop.type_flow.items[-1].winfo_y(), 0)
                    for pill in desktop.type_flow.items:
                        self.assertTrue(pill.winfo_ismapped())
                        self.assertLessEqual(pill.winfo_x() + pill.winfo_width(), desktop.type_flow.winfo_width())
                        self.assertLessEqual(pill.winfo_y() + pill.winfo_height(), desktop.type_flow.winfo_height())
                        self.assertLessEqual(pill.bbox(pill.label)[2], pill.bbox(pill.count)[0])
                    entry = next(row for row in desktop.db.list() if row["quantity"] is None)
                    desktop.store(lambda: desktop.db.confirm(entry["id"], 4))
                    root.update()
                    self.assertEqual((desktop.spark_total.get(), desktop.pending.get()), ("125", "0"))
                    self.assertEqual(desktop.type_flow.items[1].itemcget(desktop.type_flow.items[1].count, "text"), "4")
                    if embedded:
                        root.geometry("460x430")
                        root.update()
                        self.assertTrue(desktop.compact)
                        self.assertTrue(desktop.type_scroll.winfo_ismapped())
                        desktop.type_view.event_generate("<MouseWheel>", delta=-120)
                        root.update()
                        self.assertGreater(desktop.type_view.yview()[0], 0)
                        desktop.type_view.yview_moveto(1)
                        self.assertEqual(desktop.type_view.yview()[1], 1.0)
                finally:
                    if desktop is not None:
                        desktop.close()
                    if desktop is None or embedded:
                        root.destroy()
                self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
