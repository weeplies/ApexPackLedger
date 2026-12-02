"""Run the live recognition and receipt pipeline against a recording clock."""
import math
from pathlib import Path
from threading import Event
from time import monotonic, perf_counter

import cv2
import numpy as np
from PIL import Image

from pack_tracker.counter import Counter
from pack_tracker.vision import PackScreenDetector
try:
    from screenshot_codec import compressed
except ImportError:
    from client.screenshot_codec import compressed

PROBE_INTERVAL = 0.30
SAMPLE_INTERVAL = 0.17
CHOOSER_INTERVAL = 0.067
REWARD_SETTLE_SECONDS = 0.55


class CaptureSession:
    def __init__(self, save=None, *, counter=None, warm_up=True):
        self.detector = PackScreenDetector()
        self.counter = counter if counter is not None else Counter()
        self.save = save
        self.pending = None
        self.interval = PROBE_INTERVAL
        self._warmed_up = False
        if warm_up:
            self.detector.warm_up()
            self._warmed_up = True

    def read(self, frame, at, original=None):
        if frame is not None and not self._warmed_up:
            self.detector.warm_up()
            self._warmed_up = True
        original = frame if original is None else original
        started = perf_counter()
        screen = self.detector.read(frame)
        elapsed = (perf_counter() - started) * 1000
        active = self.counter.chooser or self.counter.transition is not None
        entry = self.counter.observe(screen, at, original if self.save else None)
        if screen.page == "chooser":
            self.interval = CHOOSER_INTERVAL
        elif active or screen.page in ("single", "batch"):
            self.interval = SAMPLE_INTERVAL
        else:
            self.interval = PROBE_INTERVAL
        if self.pending is not None:
            previous, reward, quantity = self.pending
            same_page = screen.page == previous.kind
            self.pending = previous, original if same_page else reward, quantity
            if not same_page or at - previous.at >= REWARD_SETTLE_SECONDS:
                self.flush()
        if entry is not None:
            if self.save:
                self.pending = entry, original, self.counter.quantity_frame
            self.counter.quantity_frame = None
        return screen, entry, elapsed

    def interrupt(self):
        self.flush()
        self.counter.interrupt()
        self.interval = PROBE_INTERVAL

    def flush(self):
        if self.pending is not None:
            entry, reward, quantity = self.pending
            self.save(entry, reward, quantity)
            self.pending = None


def encode_receipt(frame):
    if frame is None:
        return None
    if isinstance(frame, np.ndarray):
        frame = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    return compressed(frame)


def _stats(values):
    if not values:
        return {}
    return dict(mean=round(float(np.mean(values)), 3), p95=round(float(np.percentile(values, 95)), 3),
                max=round(float(max(values)), 3))


def run_replay(path, *, stopped=lambda: False, progress=lambda _ratio: None, inspect=None,
               realtime=False, metrics=None, save=None):
    path = Path(path)
    clip = cv2.VideoCapture(str(path))
    wait = Event().wait
    try:
        fps = clip.get(cv2.CAP_PROP_FPS)
        if not clip.isOpened() or not math.isfinite(fps) or fps <= 0:
            raise ValueError(f"无法打开视频：{path.name}。")
        frames = max(1, int(clip.get(cv2.CAP_PROP_FRAME_COUNT)))
        width = int(clip.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(clip.get(cv2.CAP_PROP_FRAME_HEIGHT))
        duration = frames / fps
        session = CaptureSession(save)
        entries = []
        intervals, timings, other_timings, schedule_lag = [], [], [], []
        last_at = None
        index = -1
        completed = False
        started = monotonic()
        next_sample = started
        while not stopped():
            if realtime:
                now = monotonic()
                if now < next_sample:
                    wait(next_sample - now)
                    continue
                if now - started >= duration:
                    completed = True
                    break
                target = int((now - started) * fps)
            else:
                interval = min(session.interval, SAMPLE_INTERVAL)
                step = max(1, round(fps * interval))
                target = index + step if index >= 0 else 0

            # Advance the decoder without recognizing the intervening frames. In real-time mode
            # the next target always comes from the clock, including after expensive samples.
            while index < target and clip.grab():
                index += 1
                if realtime:
                    target = min(frames - 1, max(target, int((monotonic() - started) * fps)))
            if index < target:
                completed = index >= frames - 1
                break
            ok, frame = clip.retrieve()
            if not ok:
                session.interrupt()
                break
            at = index / fps
            sampled = monotonic()
            if last_at is not None:
                intervals.append((at - last_at) * 1000)
            last_at = at
            screen, entry, elapsed = session.read(frame, at)
            timings.append(elapsed)
            if screen.page in ("other", "outside"):
                other_timings.append(elapsed)
            if entry is not None:
                entries.append(entry)
            if inspect is not None:
                inspect(at, screen)
            if realtime:
                next_sample = sampled + session.interval
                schedule_lag.append(max(0.0, (sampled - started - at) * 1000))
            if len(timings) % 15 == 1:
                progress(min(1, at / duration))
        session.flush()
        if not timings and not stopped():
            raise ValueError(f"视频没有可读取的画面：{path.name}。")
        if completed and not stopped():
            progress(1)
        if metrics is not None:
            metrics.update(width=width, height=height, fps=round(fps, 3), duration=round(duration, 3),
                           completed=completed, wall_seconds=round(monotonic() - started, 3),
                           last_sample=round(last_at, 3) if last_at is not None else None,
                           samples=len(timings), recognition_ms=_stats(timings),
                           other_recognition_ms=_stats(other_timings), sample_interval_ms=_stats(intervals),
                           frame_age_ms=_stats(schedule_lag))
        return entries
    finally:
        clip.release()
