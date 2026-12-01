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


@dataclass(frozen=True)
class Selection:
    quantity: int
    pack_type: str
    at: float
    frame: object


@dataclass(frozen=True)
class Transition:
    at: float
    selection: Selection | None
    animation_seen: bool


class Counter:
    def __init__(self):
        self.latched = None
        self.interrupt()

    def interrupt(self):
        self.chooser = False
        self.quantity_frame = None
        self.selected = None
        self.locked = None
        self.last_hold_at = None
        self.hold_count = None
        self.transition = None
        self.result = None

    def observe(self, screen, at, frame=None):
        if screen.page == "outside":
            self.interrupt()
            return None
        if self.transition is not None and at - self.transition.at > MATCH_WINDOW:
            self.transition = None
        if screen.page == "chooser":
            if not self.chooser:
                self.interrupt()
                self.chooser = True
            self._choose(screen, at, frame)
            return None
        if self.chooser:
            self.chooser = False
            selection = None
            if self.last_hold_at is not None and at - self.last_hold_at <= NUMBER_FRESHNESS:
                selection = self.locked
                self.latched = None
            elif self._fresh(at) and self.selected.quantity == 1:
                # The single-reward layout can verify a fresh one-pack selection on its own.
                selection = self.selected
                self.latched = None
            self.transition = Transition(at, selection, screen.page == "other")
            self.selected = self.locked = None
        if screen.page == "other":
            self.result = None
            return None
        previous, self.result = self.result, (screen.page, at)
        if self.latched == screen.page or previous is None or previous[0] != screen.page or at - previous[1] > RESULT_GAP:
            return None
        self.latched = screen.page
        entry = self._completed(screen.page, at)
        self.transition = None
        return entry

    def _fresh(self, at):
        return self.selected is not None and at - self.selected.at <= NUMBER_FRESHNESS

    def _choose(self, screen, at, frame):
        if not screen.holding:
            if screen.quantity is None and not screen.selection_changed:
                # A short OCR dropout can fall between the hold and the animation.
                return
            self.locked = self.last_hold_at = self.hold_count = None
            if screen.quantity is None:
                self.selected = None
                return
            pack_type = screen.pack_type
            if pack_type == UNKNOWN and self._fresh(at) and screen.quantity == self.selected.quantity:
                pack_type = self.selected.pack_type
            self.selected = Selection(screen.quantity, pack_type, at, frame)
            return

        fresh_hold = self.last_hold_at is not None and at - self.last_hold_at <= NUMBER_FRESHNESS
        if not fresh_hold:
            self.locked = self.hold_count = None
        self.last_hold_at = at
        selected = self.selected if self._fresh(at) else None
        prior = self.locked or selected
        pack_type = screen.pack_type if screen.pack_type != UNKNOWN or prior is None else prior.pack_type

        if screen.quantity is None:
            if self.hold_count is None or (prior is not None and self.hold_count == prior.quantity):
                if prior is not None:
                    self.locked = Selection(prior.quantity, pack_type, at, prior.frame)
            return

        amount = screen.quantity
        if self.hold_count is not None:
            conflict = amount != self.hold_count
        else:
            conflict = selected is not None and amount != selected.quantity
        self.hold_count = amount
        if conflict:
            # A second matching upgrade read can resolve a disagreement with the button.
            self.locked = None
            return
        clear_frame = selected.frame if selected is not None and selected.quantity == amount else frame
        if clear_frame is None and self.locked is not None and self.locked.quantity == amount:
            clear_frame = self.locked.frame
        self.locked = Selection(amount, pack_type, at, clear_frame)

    def _completed(self, page, at):
        self.quantity_frame = None
        if self.transition is None:
            return Entry(at, None, UNKNOWN, "只看到奖励，缺少开箱前的数量。", page)
        selected = self.transition.selection
        if selected is None:
            return Entry(at, None, UNKNOWN, "开箱前的数量没有稳定读到。", page)
        self.quantity_frame = selected.frame
        valid_size = selected.quantity == 1 if page == "single" else selected.quantity > 1
        if not valid_size:
            return Entry(at, None, selected.pack_type, "结果页与开箱前的读数无法核对。", page)
        if not self.transition.animation_seen:
            return Entry(at, None, selected.pack_type, "画面跳过了开箱过程。", page)
        return Entry(at, selected.quantity, selected.pack_type, "已核对开启数量和奖励画面。", page)
