"""Recognize the chooser and reward screens from the visible game frame."""
import base64
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

DATA = Path(__file__).resolve().parent / "data"
REFERENCE = (2560, 1440)
ANCHORS = {
    "chooser": (100, 65, 535, 152),
    "batch": (100, 65, 535, 152),
    # Match the caption beside the remaining-inventory number, excluding the number.
    "single": (1226, 1234, 1405, 1295),
}
BUTTON = (1400, 1255, 1750, 1340)
HOLD_COUNT = (1450, 1165, 1740, 1220)
PACK_TYPE = (1450, 1140, 1740, 1178)
TYPE_NAMES = {"稀有": "普通（蓝色）", "史诗": "史诗（紫色）", "传说": "传说（金色）"}
UNKNOWN = "未识别类型"
OPEN_TEXT = re.compile(r"开启([1-9][0-9]{0,2})个")
HOLD_TEXT = re.compile(r"升级([1-9][0-9]{0,2})个")
MIN_ANCHOR = 0.63
MIN_OCR = 0.88


@dataclass(frozen=True)
class Screen:
    page: str
    quantity: int | None = None
    pack_type: str = UNKNOWN
    holding: bool = False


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
        return TextRecognizer(rec)

    def read(self, name, image):
        prepared = cv2.resize(image, (256, 48), interpolation=cv2.INTER_LINEAR)
        gray = cv2.cvtColor(prepared, cv2.COLOR_BGR2GRAY)
        previous = self.cache.get(name)
        if previous is not None:
            before, result = previous
            if cv2.mean(cv2.absdiff(gray, before))[0] < 1.5:
                return result
        if self.engine is None:
            self.engine = self._load()
        from rapidocr.ch_ppocr_rec.typings import TextRecInput

        recognized = self.engine(TextRecInput(img=prepared))
        text = "".join(recognized.txts[0].split())
        score = float(recognized.scores[0])
        result = text if score >= MIN_OCR else ""
        self.cache[name] = (gray, result)
        return result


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

    def read(self, frame):
        height, width = frame.shape[:2]
        if min(height, width) < 480:
            return Screen("other")
        scores = self.scores(frame)
        # The game may render its 16:9 HUD inside a taller or wider client area.
        hud_width = min(width, round(height * 16 / 9))
        hud_height = min(height, round(width * 9 / 16))
        if max(scores.values()) < MIN_ANCHOR and (hud_width, hud_height) != (width, height):
            x, y = (width - hud_width) // 2, (height - hud_height) // 2
            centered = frame[y:y+hud_height, x:x+hud_width]
            centered_scores = self.scores(centered)
            if max(centered_scores.values()) > max(scores.values()):
                scores, frame = centered_scores, centered
        nearest = max(scores, key=scores.get)
        if scores[nearest] < MIN_ANCHOR:
            return Screen("other")
        if nearest != "chooser":
            return Screen(nearest)
        label = self.reader.read("button", crop(frame, BUTTON))
        held = "按住打开" == label
        explicit = OPEN_TEXT.fullmatch(label)
        if not explicit and not held:
            return Screen("chooser")
        amount = explicit
        if held:
            # The selected amount stays visible in the adjacent control while the main label changes.
            amount = HOLD_TEXT.fullmatch(self.reader.read("held", crop(frame, HOLD_COUNT)))
        quantity = int(amount[1]) if amount else None
        pack_type = TYPE_NAMES.get(self.reader.read("type", crop(frame, PACK_TYPE)), UNKNOWN)
        return Screen("chooser", quantity, pack_type, held)
