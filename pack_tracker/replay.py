"""Run the live recognition pipeline against a recording clock."""
import math
from pathlib import Path

import cv2

from pack_tracker.counter import Counter
from pack_tracker.vision import PackScreenDetector

SAMPLE_INTERVAL = 0.20


def run_replay(path, *, stopped=lambda: False, progress=lambda _ratio: None, inspect=None):
    path = Path(path)
    clip = cv2.VideoCapture(str(path))
    try:
        fps = clip.get(cv2.CAP_PROP_FPS)
        if not clip.isOpened() or not math.isfinite(fps) or fps <= 0:
            raise ValueError(f"无法打开视频：{path.name}。")
        frames = max(1, int(clip.get(cv2.CAP_PROP_FRAME_COUNT)))
        step = max(1, round(fps * SAMPLE_INTERVAL))
        detector = PackScreenDetector()
        counter = Counter()
        entries = []
        index = 0
        while not stopped() and clip.grab():
            if index % step == 0:
                ok, frame = clip.retrieve()
                if not ok:
                    counter.interrupt()
                else:
                    at = index / fps
                    observation = detector.read(frame)
                    if inspect is not None:
                        inspect(at, observation)
                    entry = counter.observe(observation, at)
                    if entry is not None:
                        entries.append(entry)
                if index % (step * 15) == 0:
                    progress(min(1, index / frames))
            index += 1
        if not index and not stopped():
            raise ValueError(f"视频没有可读取的画面：{path.name}。")
        if not stopped():
            progress(1)
        return entries
    finally:
        clip.release()
