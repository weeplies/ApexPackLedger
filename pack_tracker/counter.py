"""Count one batch when the observed opening sequence reaches a result."""
from dataclasses import dataclass

from pack_tracker.vision import UNKNOWN

MATCH_WINDOW = 28.0
NUMBER_FRESHNESS = 0.85
RESULT_GAP = 1.25


@dataclass(frozen=True)
class Entry:
    at: float
    quantity: int | None
    pack_type: str
    reason: str
    kind: str


class Counter:
    def __init__(self):
        self.latched = None
        self.interrupt()

    def interrupt(self):
        self.chooser = False
        self.quantity_frame = None
        self.candidate = None
        self.selected_at = None
        self.reads = 0
        self.held = False
        self.transition = None
        self.result = None

    def observe(self, screen, at, frame=None):
        if self.transition is not None and at - self.transition[0] > MATCH_WINDOW:
            self.transition = None
            self.quantity_frame = None
        if screen.page == "chooser":
            self._choose(screen, at)
            self.quantity_frame = frame if screen.quantity is not None else None
            return None
        if self.chooser:
            self.chooser = False
            fresh = self.selected_at is not None and at - self.selected_at <= NUMBER_FRESHNESS
            if not fresh:
                self.quantity_frame = None
            stable = self.candidate is not None and self.reads >= 2 and fresh
            quantity, pack_type = self.candidate or (None, UNKNOWN)
            # The single-reward layout independently confirms a fresh one-pack selection.
            # Batch quantities still need two observations and the hold gesture.
            verified = stable or (quantity == 1 and fresh)
            self.transition = (at, quantity if verified else None, pack_type, self.held, screen.page == "other")
        if screen.page == "other":
            self.result = None
            return None
        previous, self.result = self.result, (screen.page, at)
        if self.latched == screen.page or previous is None or previous[0] != screen.page or at - previous[1] > RESULT_GAP:
            return None
        self.latched = screen.page
        if self.transition is None:
            self.quantity_frame = None
        entry = self._completed(screen.page, at)
        self.transition = None
        return entry

    def _choose(self, screen, at):
        if not self.chooser:
            self.interrupt()
            self.chooser = True
            self.latched = None
        self.result = None
        if screen.quantity is None:
            self.candidate = None
            self.selected_at = None
            self.reads = 0
            self.held = False
            return
        reading = (screen.quantity, screen.pack_type)
        recent = self.selected_at is not None and at - self.selected_at <= NUMBER_FRESHNESS
        if reading == self.candidate and recent:
            self.reads += 1
            self.held = self.held or screen.holding
        else:
            self.reads = 1
            self.held = screen.holding
        self.candidate = reading
        self.selected_at = at

    def _completed(self, page, at):
        if self.transition is None or at - self.transition[0] > MATCH_WINDOW:
            return Entry(at, None, UNKNOWN, "只看到奖励，缺少开箱前的数量。", page)
        _, amount, pack_type, held, transition_seen = self.transition
        if amount is None:
            return Entry(at, None, pack_type, "开箱前的数量没有稳定读到。", page)
        valid_size = amount == 1 if page == "single" else amount > 1
        if not valid_size or (page == "batch" and not held):
            return Entry(at, None, pack_type, "结果页与开箱前的读数无法核对。", page)
        if not transition_seen:
            return Entry(at, None, pack_type, "画面跳过了开箱过程。", page)
        return Entry(at, amount, pack_type, "已核对开启数量和奖励画面。", page)
