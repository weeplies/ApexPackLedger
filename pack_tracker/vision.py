"""Recognize the chooser and reward screens from the visible game frame."""
import base64
import json
import os
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

import cv2
import numpy as np

from pack_tracker.ledger import SPARK_TYPES, UNKNOWN

DATA = Path(__file__).resolve().parent / "data"
REFERENCE = (2560, 1440)
ANCHORS = {
    "chooser": (100, 65, 535, 152),
    "batch": (100, 65, 535, 152),
    # Match the caption beside the remaining-inventory number, excluding the number.
    "single": (1226, 1234, 1405, 1295),
}
TYPE_NAMES = {name: name for name in SPARK_TYPES}
OPEN_TEXT = re.compile(r"开启([1-9][0-9]{0,2})个")
HOLD_TEXT = re.compile(r"升级([1-9][0-9]{0,2})个")
ACTIVITY_TEXT = re.compile(r"[《〈<]?\s*Apex\s*Legends\s*[》〉>]?\s*[|丨｜]?\s*(.+)", re.I)
TYPE_EDGE_NOISE = " \t\r\n\u3000|丨｜·•….,，。:：;；!?！？_~～"
TYPE_EXCLUSIONS = ("升级", "开启", "按住", "打开", "心愿单", "价格", "购买", "剩余")
PRICE_TEXT = re.compile(r"\d{1,3}(?:[,，]\d{3})+")
CHINESE_CHAR = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
TITLES = {"chooser": "开启组合包", "batch": "组合包奖励"}
MIN_ANCHOR = 0.63
MIN_OCR = 0.88


@dataclass(frozen=True)
class Screen:
    page: str
    quantity: int | None = None
    pack_type: str = UNKNOWN
    holding: bool = False
    selection_changed: bool = False


@dataclass(frozen=True)
class Button:
    left: int
    top: int
    right: int
    bottom: int
    orange: bool


def crop(frame, bounds):
    height, width = frame.shape[:2]
    left, top, right, bottom = bounds
    w, h = REFERENCE
    return frame[round(top * height / h):round(bottom * height / h),
                 round(left * width / w):round(right * width / w)]


def fingerprint(frame, bounds):
    patch = cv2.cvtColor(crop(frame, bounds), cv2.COLOR_BGR2GRAY)
    patch = cv2.resize(patch, (120, 24), interpolation=cv2.INTER_AREA)
    edges = cv2.subtract(patch, cv2.GaussianBlur(patch, (0, 0), 1.2))
    return np.minimum(edges.astype(np.int16) * 5, 255).astype(np.uint8)


def white_pixels(image, level=172):
    return cv2.inRange(image, (level, level, level), (255, 255, 255))


def orange_pixels(image):
    return cv2.inRange(image, (0, 22, 158), (105, 149, 255))


def trim_line(image, mask):
    points = cv2.findNonZero(mask)
    if points is None:
        return image[:0]
    x, y, width, height = cv2.boundingRect(points)
    return image[y:y + height, x:x + width]


def find_button(frame):
    height, width = frame.shape[:2]
    ui_scale = min(1.0, width / height / (16 / 9))
    left = width // 2 - round(.035 * height)
    top = round(.78 * height)
    area = frame[top:round(.952 * height), left:width // 2 + round(.37 * height)]
    scale = min(1, 720 / height)
    reduced = cv2.resize(area, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    white = white_pixels(reduced, 145)
    orange = cv2.inRange(reduced, (0, 22, 112), (135, 161, 255))
    border = cv2.morphologyEx(cv2.bitwise_or(white, orange), cv2.MORPH_CLOSE,
                              np.ones((1, 7), np.uint8))
    lines = cv2.morphologyEx(border, cv2.MORPH_OPEN,
                             np.ones((1, max(1, round(.185 * height * scale * ui_scale))), np.uint8))
    contours, _ = cv2.findContours(lines, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    edges = sorted((cv2.boundingRect(contour) for contour in contours), key=lambda box: box[1])
    unit = height * scale
    for x, y, w, h in edges:
        if not .24 * unit * ui_scale <= w <= .38 * unit or h > .019 * unit:
            continue
        for bx, by, bw, bh in edges:
            if not .047 * unit <= by - y <= .10 * unit or bh > .014 * unit:
                continue
            if not .70 * w <= bw <= 1.04 * w or abs(bx + bw / 2 - x - w / 2) > .026 * unit:
                continue
            x0, x1 = left + round(x / scale), left + round((x + w) / scale)
            y0, y1 = top + round(y / scale), top + round(by / scale)
            strip = frame[y0 - 2:y0 + round(.009 * height), x0:x1]
            orange_border = cv2.countNonZero(orange_pixels(strip)) >= .6 * (x1 - x0)
            return Button(x0, y0, x1, y1, orange_border)
    return None


class LineReader:
    def __init__(self):
        self.engine = None
        self.cache = {}

    def _load(self):
        import rapidocr
        from omegaconf import OmegaConf
        from rapidocr import EngineType, LangRec, ModelType, OCRVersion
        from rapidocr.ch_ppocr_rec import TextRecognizer

        config = OmegaConf.load(Path(rapidocr.__file__).with_name("config.yaml"))
        rec = config.Rec
        rec.engine_type = EngineType.ONNXRUNTIME
        rec.lang_type = LangRec.CH
        rec.model_type = ModelType.SMALL
        rec.ocr_version = OCRVersion.PPOCRV6
        rec.font_path = None
        rec.engine_cfg = config.EngineConfig.onnxruntime
        rec.engine_cfg.intra_op_num_threads = 1
        rec.engine_cfg.inter_op_num_threads = 1
        configured = os.environ.get("APEX_OCR_MODEL")
        candidates = [
            Path(configured) if configured else None,
            DATA / "PP-OCRv6_rec_small.onnx",
            Path(__file__).resolve().parents[1] / "models" / "PP-OCRv6_rec_small.onnx",
        ]
        model = next((path for path in candidates if path is not None and path.is_file()), None)
        if model is None:
            raise OSError("找不到本地文字识别模型 PP-OCRv6_rec_small.onnx，请设置 APEX_OCR_MODEL 或放入 models/ 目录。")
        rec.model_path = str(model)
        class LocalRecognizer(TextRecognizer):
            def get_character_dict(self, _config):
                if not self.session.have_key():
                    raise OSError("本地模型缺少文字字典。")
                return self.session.get_character_list(), None

        return LocalRecognizer(rec)

    def warm_up(self):
        if self.engine is None:
            self.engine = self._load()
            self.read("warmup", np.zeros((32, 160, 3), dtype=np.uint8))
            del self.cache["warmup"]

    def read(self, name, image, *, minimum=MIN_OCR, keep_spaces=False):
        if not image.size:
            return ""
        # The crop is a single line. Normalize its height and keep the original glyph aspect ratio.
        height, width = image.shape[:2]
        scale = 38 / height
        prepared = cv2.resize(image, (max(1, round(width * scale)), 38),
                              interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
        prepared = cv2.copyMakeBorder(prepared, 5, 5, 10, 10, cv2.BORDER_CONSTANT)
        gray = cv2.cvtColor(prepared, cv2.COLOR_BGR2GRAY)
        previous = self.cache.get(name)
        if previous is not None:
            before, label, score = previous
            if gray.shape == before.shape and cv2.mean(cv2.absdiff(gray, before))[0] < 1.0:
                return label if score >= minimum else ""
        if self.engine is None:
            self.engine = self._load()
        from rapidocr.ch_ppocr_rec.typings import TextRecInput

        recognized = self.engine(TextRecInput(img=prepared))
        text = recognized.txts[0].strip()
        if not keep_spaces:
            text = "".join(text.split())
        score = float(recognized.scores[0])
        self.cache[name] = (gray, text, score)
        return text if score >= minimum else ""


class PackScreenDetector:
    def __init__(self):
        patterns = json.loads((DATA / "screens.json").read_text(encoding="utf-8"))
        self.templates = {name: tuple(np.frombuffer(base64.b64decode(pattern), dtype=np.uint8).reshape(24, 120)
                                      for pattern in alternatives)
                          for name, alternatives in patterns.items()}
        self.reader = LineReader()

    def scores(self, frame):
        scores = {}
        for name, region in ANCHORS.items():
            value = fingerprint(frame, region)
            scores[name] = max(float(np.minimum(value, standard).sum()) /
                               max(1, np.maximum(value, standard).sum())
                               for standard in self.templates[name])
        return scores

    def warm_up(self):
        self.reader.warm_up()

    def _menu(self, frame):
        height, width = frame.shape[:2]
        if width < 1.15 * height:
            return False
        labels = []
        for offset, caption in ((-.488, "游玩"), (.470, "商店")):
            x = width // 2 + round(offset * height)
            area = frame[round(.013 * height):round(.056 * height),
                         x - round(.046 * height):x + round(.046 * height)]
            ink = white_pixels(area, 190)
            points = cv2.findNonZero(ink)
            if points is None:
                return False
            left, top, w, h = cv2.boundingRect(points)
            if not (.036 * height <= w <= .064 * height and .014 * height <= h <= .029 * height):
                return False
            line = cv2.cvtColor(ink[top:top + h, left:left + w], cv2.COLOR_GRAY2BGR)
            labels.append((caption, line))
        return all(self.reader.read(("menu", caption), line) == caption for caption, line in labels)

    def _title(self, frame, offset):
        height, width = frame.shape[:2]
        ui_scale = min(1.0, width / height / (16 / 9))
        top = round(.03 * height)
        area = frame[top:round(.16 * height), offset:offset + round(.43 * height)]
        scale = min(1, 720 / height)
        small = cv2.resize(area, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        white = white_pixels(small, 176)
        joined = cv2.dilate(white, np.ones((3, max(3, round(.017 * height * scale))), np.uint8))
        contours, _ = cv2.findContours(joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        unit = height * scale
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            if not (x <= .115 * unit and .152 * unit * ui_scale <= w <= .40 * unit
                    and .023 * unit <= h <= .068 * unit and 3.4 * h * ui_scale <= w <= 10 * h):
                continue
            ink = cv2.countNonZero(white[y:y + h, x:x + w])
            if not .085 <= ink / (w * h) <= .47:
                continue
            # Threshold the strip so motion behind the title does not invalidate its cache.
            line = area[round(y / scale):round((y + h) / scale),
                        round(x / scale):round((x + w) / scale)]
            line = cv2.cvtColor(white_pixels(line, 180), cv2.COLOR_GRAY2BGR)
            label = self.reader.read(("title", offset), trim_line(line, line[:, :, 0]), minimum=.82)
            label = label.lstrip("0123456789-“”‘’\"'|丨｜·•.,，。:：")
            if label == "并启组合包":
                label = TITLES["chooser"]
            for page, caption in TITLES.items():
                if label == caption:
                    return page
        return "other"

    def _single(self, frame):
        height, width = frame.shape[:2]
        center = width // 2
        left, right = center - round(.14 * height), center + round(.19 * height)
        top = round(.80 * height)
        area = frame[top:round(.935 * height), left:right]
        # The caption contains three orange glyphs directly beneath a longer white line.
        orange = orange_pixels(area)
        joined = cv2.dilate(orange, np.ones((3, round(.009 * height)), np.uint8))
        contours, _ = cv2.findContours(joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for x, y, w, h in map(cv2.boundingRect, contours):
            if not (.022 * height <= w <= .088 * height and .007 * height <= h <= .024 * height
                    and 2.0 * h <= w <= 5.5 * h and max(.019 * height, .85 * height - top) <= y
                    <= .915 * height - top):
                continue
            lower = area[y:y + h, x:x + w]
            mask = orange[y:y + h, x:x + w]
            if not .13 <= cv2.countNonZero(mask) / (w * h) <= .66:
                continue
            upper = area[y - round(.019 * height):y, x:min(area.shape[1], x + 3 * w)]
            white = white_pixels(upper)
            points = cv2.findNonZero(white)
            if points is None:
                continue
            wx, _, ww, wh = cv2.boundingRect(points)
            if not (wx <= .015 * height and 1.4 * w <= ww <= 2.8 * w and .005 * height <= wh <= .018 * height):
                continue
            remaining = self.reader.read("remaining", trim_line(lower, mask), minimum=.75)
            if "剩余数" in remaining:
                caption = self.reader.read("apex", trim_line(upper, white), minimum=.75)
                if "组合包" in caption and "APEX" in caption.upper():
                    return True
        return False

    def _pack_type(self, frame, button):
        height = frame.shape[0]
        center = (button.left + button.right) // 2
        area = frame[button.top - round(.12 * height):button.top - round(.008 * height),
                     center - round(.16 * height):center + round(.18 * height)]
        hsv = cv2.cvtColor(area, cv2.COLOR_BGR2HSV)
        # Type labels are blue, purple or gold. Restrict the gold band to the text area of the control.
        colored = cv2.inRange(hsv, (85, 80, 142), (165, 255, 255))
        gold = cv2.inRange(hsv, (16, 85, 155), (37, 255, 255))
        x0, x1 = round(.12 * height), round(.23 * height)
        colored[:, x0:x1] |= gold[:, x0:x1]
        joined = cv2.dilate(colored, np.ones((3, round(.023 * height)), np.uint8))
        contours, _ = cv2.findContours(joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        event = UNKNOWN
        for x, y, w, h in sorted(map(cv2.boundingRect, contours), key=lambda box: -box[2]):
            if not (.023 * height <= w <= .31 * height and .009 * height <= h <= .038 * height
                    and x < x1 and x + w > x0):
                continue
            line = trim_line(area[y:y + h, x:x + w], colored[y:y + h, x:x + w])
            label = self.reader.read("type", line, minimum=.78, keep_spaces=True).strip(TYPE_EDGE_NOISE)
            compact = "".join(label.split())
            if compact in TYPE_NAMES:
                return TYPE_NAMES[compact]
            if (len(CHINESE_CHAR.findall(label)) < 2 or any(word in compact for word in TYPE_EXCLUSIONS)
                    or PRICE_TEXT.search(compact)):
                continue
            activity = ACTIVITY_TEXT.fullmatch(label)
            if activity:
                return f"《Apex Legends》| {activity[1].strip(TYPE_EDGE_NOISE)}"
            if event == UNKNOWN:
                event = label
        return event

    def _chooser(self, frame, button):
        if button is None:
            return Screen("chooser")
        height = frame.shape[0]
        left, top, right, bottom = button.left, button.top, button.right, button.bottom
        width, depth = right - left, bottom - top
        label_row = frame[top + round(.28 * depth):top + round(.73 * depth),
                          left:right]
        label_area = label_row[:, round(.24 * width):round(.79 * width)]
        label = self.reader.read("open-button", trim_line(label_area, white_pixels(label_area)))
        amount = OPEN_TEXT.fullmatch(label)
        held = label == "按住打开"
        if button.orange and not amount:
            # The hold label moves right to leave room for the mouse and its progress ring.
            label_area = label_row[:, round(.385 * width):round(.79 * width)]
            label = self.reader.read("hold-button", trim_line(label_area, white_pixels(label_area)), minimum=.74)
            held = held or (SequenceMatcher(None, label, "按住打开").ratio() >= .50
                            and (label.startswith(("按", "一按")) or label.endswith("住打开"))
                            and label.endswith("开"))
            center = (left + right) // 2
            row = frame[top - round(.81 * depth):top - round(.50 * depth),
                        center - round(.055 * height):center + round(.087 * height)]
            # Only the upgrade line carries a supported claim about quantity.
            upgrade = HOLD_TEXT.fullmatch(self.reader.read("upgrade", trim_line(row, white_pixels(row, 158)),
                                                           minimum=.82))
            if upgrade:
                amount = upgrade
                held = True
        pack_type = self._pack_type(frame, button)
        return Screen("chooser", int(amount[1]) if amount else None, pack_type, held,
                      selection_changed=not button.orange and amount is None)

    def read(self, frame):
        height, width = frame.shape[:2]
        if min(height, width) < 480:
            return Screen("other")
        if abs(width / height - 16 / 9) < .015:
            scores = self.scores(frame)
            nearest = max(scores, key=scores.get)
            if scores[nearest] >= MIN_ANCHOR:
                return self._chooser(frame, find_button(frame)) if nearest == "chooser" else Screen(nearest)
        if self._menu(frame):
            return Screen("outside")
        safe_left = max(0, (width - round(height * 16 / 9)) // 2)
        left_page = self._title(frame, 0)
        if left_page == "chooser":
            return self._chooser(frame, find_button(frame))
        safe_page = self._title(frame, safe_left) if safe_left else left_page
        if "batch" in (safe_page, left_page):
            return Screen("batch")
        if safe_page == "chooser":
            return self._chooser(frame, find_button(frame))
        return Screen("single" if self._single(frame) else "other")
