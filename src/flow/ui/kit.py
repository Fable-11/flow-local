"""Painted building blocks for the redesigned interface: the voice trace, stat tiles, the week
chart and the one motion helper. All colours come from ``flow.ui.theme``.

The voice trace is the app's signature: rounded bars that show how loudly you spoke. It is live in
the Flow Bar and frozen on Home (the last dictation), and nowhere else. Nothing here runs a timer:
widgets repaint only when their data changes, so an idle app uses no CPU for drawing.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QObject,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
    Slot,
)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect,
    QLabel,
    QSizePolicy,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from flow.ui.theme import DARK, MOTION_ENTER_MS, current_palette, notifier

TRACE_BARS = 48
_LIVE_STATES = ("recording", "handsfree", "command")


# -- the voice trace ------------------------------------------------------------------------------
def level_from_rms(rms: float) -> float:
    """Microphone loudness (RMS) to a bar height 0..1 that reads well for normal speech."""
    return min(1.0, (max(rms, 0.0) * 9.0) ** 0.7)


def envelope(levels: Sequence[float], bars: int = TRACE_BARS) -> list[float]:
    """Squeeze a recording's levels into ``bars`` bars (loudest moment of each slice)."""
    if not levels:
        return []
    if len(levels) <= bars:
        return [float(v) for v in levels]
    step = len(levels) / bars
    return [
        max(levels[int(i * step) : max(int((i + 1) * step), int(i * step) + 1)])
        for i in range(bars)
    ]


def paint_trace(
    p: QPainter, rect: QRectF, levels: Iterable[float], color: QColor, bar_w: float, gap: float
) -> None:
    """Rounded bars centred on the rect's middle line; quiet moments keep a small stub."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    cy = rect.center().y()
    x = rect.left()
    for lv in levels:
        if x + bar_w > rect.right() + 0.5:
            break
        h = max(bar_w, min(1.0, max(0.0, lv)) * rect.height())
        p.drawRoundedRect(QRectF(x, cy - h / 2, bar_w, h), bar_w / 2, bar_w / 2)
        x += bar_w + gap


class VoiceTrace(QWidget):
    """A frozen trace of one dictation. Ember while it is the newest thing on screen."""

    BAR_W = 3.0
    GAP = 3.0

    def __init__(self, height: int = 40) -> None:
        super().__init__()
        self.levels: list[float] = []
        self.setMinimumHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        notifier.changed.connect(self.update)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(int(TRACE_BARS * (self.BAR_W + self.GAP)), self.minimumHeight())

    def set_levels(self, levels: Sequence[float]) -> None:
        self.levels = [float(v) for v in levels]
        self.update()

    def paintEvent(self, event) -> None:  # noqa: ANN001, N802
        if not self.levels:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # the trace spans the width it is given: bars and gaps share it equally
        n = len(self.levels)
        bar = max(2.0, min(6.0, self.width() / (2 * n - 1)))
        paint_trace(p, QRectF(self.rect()), self.levels, QColor(current_palette().accent), bar, bar)
        p.end()


class TraceRecorder(QObject):
    """Keeps the loudness of the dictation in progress and hands its trace on when it ends.

    Fed by the worker's state and level signals; the trace lives in memory only.
    """

    def __init__(self, on_trace) -> None:  # noqa: ANN001 - any callable taking list[float]
        super().__init__()
        self._on_trace = on_trace
        self._levels: list[float] = []
        self._live = False

    @Slot(str, str)
    def on_state(self, state: str, _text: str = "") -> None:
        if state in _LIVE_STATES:
            if not self._live:
                self._levels = []
            self._live = True
            return
        if self._live and state in ("processing", "done") and self._levels:
            self._on_trace(envelope(self._levels))
        self._live = False

    @Slot(float)
    def on_level(self, rms: float) -> None:
        if self._live:
            self._levels.append(level_from_rms(rms))


# -- numbers --------------------------------------------------------------------------------------
class StatTile(QWidget):
    """A label, one large figure, and a quiet line that says what the figure compares to."""

    def __init__(self, label: str, note: str = "") -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.label = QLabel(label)
        self.label.setProperty("role", "caption")
        self.value = QLabel("-")
        self.value.setProperty("role", "figure")
        self.note = QLabel(note)
        self.note.setProperty("role", "caption")
        self.note.setWordWrap(True)
        for w in (self.label, self.value, self.note):
            lay.addWidget(w)
        self.note.setVisible(bool(note))

    def set(self, value: str, note: str | None = None) -> None:
        self.value.setText(value)
        if note is not None:
            self.note.setText(note)
            self.note.setVisible(bool(note))


# -- the week chart -------------------------------------------------------------------------------
class WeekChart(QWidget):
    """Words per day for the last 7 days, split by language, against your daily average.

    Colour means something: ember is the main language, sage the second one, and today is drawn at full strength
    while earlier days step back. A dashed line marks your usual day, so a bar reads as "more or
    less than usual" at a glance. A day without dictation keeps a small dot, so gaps stay visible.

    Point at a day (its whole column, not only the bar) or use the arrow keys, and a small card
    gives that day's words, the language split and the difference from your average.
    """

    def __init__(self, height: int = 280) -> None:
        super().__init__()
        self.setMinimumHeight(height)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.days: list[tuple[date, int, int]] = []  # (day, main language, second language)
        self.average = 0.0
        self.focused: int | None = None
        self.names = ("English", "Arabic")  # what the two colours stand for
        notifier.changed.connect(self.update)

    def set_days(
        self, days: Sequence[tuple], average: float = 0.0, names: tuple[str, str] | None = None
    ) -> None:
        """``days`` holds (day, words) or (day, main, second) tuples, oldest first."""
        self.days = [(d[0], d[1], 0) if len(d) == 2 else (d[0], d[1], d[2]) for d in days]
        self.average = average
        if names:
            self.names = names
        if self.focused is not None and self.focused >= len(self.days):
            self.focused = None
        self.setAccessibleDescription(
            "; ".join(
                f"{self._day_name(i)}: {en + ar:,} words" for i, (_, en, ar) in enumerate(self.days)
            )
        )
        self.update()

    def has_second(self) -> bool:
        return any(ar for _, _, ar in self.days)

    has_arabic = has_second  # the second language was always Arabic before

    def legend(self) -> list[tuple[str, str]]:
        """(label, mark) pairs: a colour swatch per language, the average as a dashed line."""
        items = [(self.names[0], "accent")] + (
            [(self.names[1], "series_2")] if self.has_second() else []
        )
        if self.average > 0:
            items.append((f"Your average {self.average:,.0f}", "dashed"))
        return items

    # -- the readout -------------------------------------------------------------------------
    def _day_name(self, i: int) -> str:
        d = self.days[i][0]
        return "Today" if i == len(self.days) - 1 else f"{d:%a} {d.day} {d:%b}"

    def readout(self) -> list[str]:
        """The lines of the card for the focused day, or nothing when no day is focused."""
        if self.focused is None or not self.days:
            return []
        _, en, ar = self.days[self.focused]
        total = en + ar
        lines = [self._day_name(self.focused)]
        if not total:
            return lines + ["No dictation"]
        lines.append(f"{total:,} words")
        if self.has_second():
            lines.append(f"{self.names[0]} {en:,} · {self.names[1]} {ar:,}")
        if self.average > 0:
            diff = round(total - self.average)
            lines.append(
                "Same as your average"
                if diff == 0
                else f"{abs(diff):,} {'above' if diff > 0 else 'below'} your average"
            )
        return lines

    def _focus_day(self, i: int | None) -> None:
        if i != self.focused:
            self.focused = i
            self.update()

    def _slot(self) -> float:
        return self.width() / max(1, len(self.days))

    def mouseMoveEvent(self, event) -> None:  # noqa: ANN001, N802
        if self.days:
            i = int(event.position().x() // self._slot())
            self._focus_day(min(max(i, 0), len(self.days) - 1))

    def leaveEvent(self, event) -> None:  # noqa: ANN001, N802
        if not self.hasFocus():
            self._focus_day(None)
        super().leaveEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: ANN001, N802
        self._focus_day(None)
        super().focusOutEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: ANN001, N802
        if not self.days:
            return super().keyPressEvent(event)
        last = len(self.days) - 1
        here = self.focused if self.focused is not None else last
        key = event.key()
        if key == Qt.Key.Key_Left:
            self._focus_day(max(0, here - 1) if self.focused is not None else last)
        elif key == Qt.Key.Key_Right:
            self._focus_day(min(last, here + 1) if self.focused is not None else last)
        elif key == Qt.Key.Key_Home:
            self._focus_day(0)
        elif key == Qt.Key.Key_End:
            self._focus_day(last)
        elif key == Qt.Key.Key_Escape:
            self._focus_day(None)
        else:
            super().keyPressEvent(event)

    # -- painting ----------------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: ANN001, N802
        if not self.days:
            return
        pal = current_palette()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        font = QFont(self.font())
        font.setPixelSize(12)
        p.setFont(font)
        fm = QFontMetrics(font)
        legend_h = 28
        base = h - 28  # room for the day labels
        chart_top = legend_h + 24  # room for the value above the tallest bar
        top = max([en + ar for _, en, ar in self.days] + [self.average, 1.0])
        span = base - chart_top

        def y_of(value: float) -> float:
            return base - span * value / top

        # legend: what each colour means, and the dashed line for the usual day
        x = 0.0
        for name, mark in self.legend():
            if mark == "dashed":
                pen = QPen(QColor(pal.muted), 1.5, Qt.PenStyle.CustomDashLine)
                pen.setDashPattern([2, 2])
                p.setPen(pen)
                p.drawLine(int(x), 13, int(x + 14), 13)
                tx = x + 20
            else:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(getattr(pal, mark)))
                p.drawRoundedRect(QRectF(x, 8, 10, 10), 3, 3)
                tx = x + 16
            p.setPen(QColor(pal.secondary))
            p.drawText(
                QRectF(tx, 4, fm.horizontalAdvance(name) + 4, 18),
                int(Qt.AlignmentFlag.AlignVCenter),
                name,
            )
            x = tx + fm.horizontalAdvance(name) + 20

        slot = w / len(self.days)
        # the focused day's column steps up one surface, so the pointer has a target
        if self.focused is not None:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(pal.surface_hover))
            p.drawRoundedRect(
                QRectF(self.focused * slot + 4, chart_top - 20, slot - 8, h - chart_top + 20), 8, 8
            )
        # baseline
        p.setPen(QColor(pal.border))
        p.drawLine(0, int(base), w, int(base))
        # the usual day
        if self.average > 0:
            pen = QPen(QColor(pal.muted), 1, Qt.PenStyle.DashLine)
            pen.setDashPattern([4, 4])
            p.setPen(pen)
            ya = y_of(self.average)
            p.drawLine(0, int(ya), w, int(ya))

        bar_tops: list[float] = []
        for i, (d, en, ar) in enumerate(self.days):
            today = i == len(self.days) - 1
            lit = today or i == self.focused
            total = en + ar
            bw = min(slot * 0.46, 40.0)
            left = i * slot + (slot - bw) / 2
            if total:
                bar = QRectF(left, y_of(total), bw, base - y_of(total))
                bar_tops.append(bar.top())
                clip = QPainterPath()
                clip.addRoundedRect(bar, 6, 6)
                p.save()
                p.setClipPath(clip)
                p.setPen(Qt.PenStyle.NoPen)
                for value, color, bottom in ((en, pal.accent, 0), (ar, pal.series_2, en)):
                    if value:
                        c = QColor(color)
                        c.setAlphaF(1.0 if lit else 0.62)
                        p.setBrush(c)
                        p.drawRect(
                            QRectF(
                                left, y_of(bottom + value), bw, y_of(bottom) - y_of(bottom + value)
                            )
                        )
                if en and ar:  # a 2px surface gap between the two languages
                    p.setPen(QPen(QColor(pal.surface), 2))
                    p.drawLine(QPointF(left, y_of(en)), QPointF(left + bw, y_of(en)))
                p.restore()
                above = self.average and total >= self.average
                p.setPen(QColor(pal.text if lit or above else pal.muted))
                p.drawText(
                    QRectF(i * slot, bar.top() - 22, slot, 18),
                    int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
                    f"{total:,}",
                )
            else:
                bar_tops.append(base)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(pal.border_strong))
                p.drawEllipse(QRectF(left + bw / 2 - 2, base - 6, 4, 4))
            p.setPen(QColor(pal.text if lit else pal.muted))
            p.drawText(
                QRectF(i * slot, h - 22, slot, 20),
                int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
                "Today" if today else d.strftime("%a"),
            )
        self._paint_card(p, pal, fm, slot, base, bar_tops)
        if self.hasFocus() and self.focused is None:
            paint_focus_ring(p, self)
        p.end()

    def _paint_card(
        self, p: QPainter, pal, fm: QFontMetrics, slot: float, base: float, tops: list[float]
    ) -> None:  # noqa: ANN001
        lines = self.readout()
        if not lines:
            return
        pad, gap = 12, 4
        lh = fm.height()
        cw = max(fm.horizontalAdvance(s) for s in lines) + pad * 2
        ch = len(lines) * lh + (len(lines) - 1) * gap + pad * 2
        i = self.focused or 0
        # beside the column, on the side with room, at the height of the bar's top
        right = (i + 1) * slot - 4
        x = right + 8 if right + 8 + cw <= self.width() else i * slot + 4 - 8 - cw
        x = max(0.0, x)
        y = min(max(28.0, tops[i] - ch / 2), base - ch)
        card = QRectF(x, y, cw, ch)
        p.setPen(QPen(QColor(pal.border_strong), 1))
        p.setBrush(QColor(pal.raised))
        p.drawRoundedRect(card.adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        for n, line in enumerate(lines):
            p.setPen(QColor(pal.text if n < 2 else pal.secondary))
            p.drawText(
                QRectF(x + pad, y + pad + n * (lh + gap), cw - pad * 2, lh),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                line,
            )


class RankedList(QWidget):
    """A short ranked list with thin bars: where your words went. The leader is ember."""

    ROW = 32

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[tuple[str, int]] = []
        notifier.changed.connect(self.update)

    def set_rows(self, rows: Sequence[tuple[str, int]]) -> None:
        self.rows = list(rows)
        self.setFixedHeight(max(1, len(self.rows)) * self.ROW)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: ANN001, N802
        if not self.rows:
            return
        pal = current_palette()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(self.font())
        font.setPixelSize(13)
        p.setFont(font)
        w = self.width()
        name_w = 140.0
        value_w = 72.0
        top = max(n for _, n in self.rows) or 1
        for i, (name, n) in enumerate(self.rows):
            y = i * self.ROW
            p.setPen(QColor(pal.text))
            p.drawText(QRectF(0, y, name_w, self.ROW), int(Qt.AlignmentFlag.AlignVCenter), name)
            track = QRectF(name_w, y + self.ROW / 2 - 3, w - name_w - value_w - 12, 6)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(pal.surface_hover))
            p.drawRoundedRect(track, 3, 3)
            p.setBrush(QColor(pal.accent if i == 0 else pal.border_strong))
            p.drawRoundedRect(QRectF(track.left(), track.top(), track.width() * n / top, 6), 3, 3)
            p.setPen(QColor(pal.secondary))
            p.drawText(
                QRectF(w - value_w, y, value_w, self.ROW),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight),
                f"{n:,} words",
            )
        p.end()


class CountBarDelegate(QStyledItemDelegate):
    """A count with a thin bar under it, scaled to the largest count in the column.

    The bar makes a long list scannable: the words you use most stand out without reading numbers.
    """

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.top = 1

    def paint(self, painter: QPainter, option, index) -> None:  # noqa: ANN001
        super().paint(painter, option, index)
        try:
            n = int(index.data() or 0)
        except ValueError:
            return
        if n <= 0:
            return
        pal = current_palette()
        r = option.rect
        width = max(4.0, (r.width() - 24) * n / max(self.top, 1))
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(pal.accent))
        painter.drawRoundedRect(QRectF(r.left() + 12, r.bottom() - 9, width, 3), 1.5, 1.5)
        painter.restore()


# -- motion ---------------------------------------------------------------------------------------
def fade_in(widget: QWidget, duration: int = MOTION_ENTER_MS) -> QPropertyAnimation:
    """The one entrance: a short fade. The effect is removed afterwards so text stays crisp."""
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(duration)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    anim.finished.connect(lambda: widget.setGraphicsEffect(None))
    anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
    return anim


# -- the recent dictations list -------------------------------------------------------------------
LANGUAGE_ROLE = Qt.ItemDataRole.UserRole + 1


class RecentRowDelegate(QStyledItemDelegate):
    """Draws one cell of the recent dictations list.

    Column 0 gets a short mark in the language's chart colour (ember for the main language, sage
    for the second) so the list and the Insights chart speak the same language; column 1 shows the
    app as a quiet badge.
    """

    second_language = "ar"

    def paint(self, painter: QPainter, option, index) -> None:  # noqa: ANN001
        pal = current_palette()
        if index.column() == 1:
            # the row's background, then the badge instead of plain text
            text = index.data() or ""
            self._paint_background(painter, option)
            if text:
                font = QFont(option.font)
                font.setPixelSize(12)
                fm = QFontMetrics(font)
                r = option.rect
                w = fm.horizontalAdvance(text) + 16
                badge = QRectF(r.left() + 8, r.center().y() - 11, w, 22)
                painter.save()
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(pal.raised))
                painter.drawRoundedRect(badge, 6, 6)
                painter.setFont(font)
                painter.setPen(QColor(pal.secondary))
                painter.drawText(badge, int(Qt.AlignmentFlag.AlignCenter), text)
                painter.restore()
            return
        if index.column() != 0:
            super().paint(painter, option, index)
            return
        # time column: the background spans the cell, the text moves right of the language mark
        self._paint_background(painter, option)
        shifted = QStyleOptionViewItem(option)
        shifted.rect = option.rect.adjusted(10, 0, 0, 0)
        super().paint(painter, shifted, index)
        lang = index.data(LANGUAGE_ROLE) or ""
        r = option.rect
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        second = bool(lang) and lang == self.second_language
        painter.setBrush(QColor(pal.series_2 if second else pal.accent))
        painter.drawRoundedRect(QRectF(r.left() + 2, r.center().y() - 8, 3, 16), 1.5, 1.5)
        painter.restore()

    def sizeHint(self, option, index):  # noqa: ANN001, ANN201, N802
        size = super().sizeHint(option, index)
        if index.column() == 0:
            size.setWidth(size.width() + 12)  # room for the language mark
        elif index.column() == 1:
            size.setWidth(size.width() + 24)  # room for the badge padding
        return size

    @staticmethod
    def _paint_background(painter: QPainter, option) -> None:  # noqa: ANN001
        from PySide6.QtWidgets import QStyle

        pal = current_palette()
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect, QColor(pal.raised))
        elif option.state & QStyle.StateFlag.State_MouseOver:
            painter.fillRect(option.rect, QColor(pal.surface_hover))
        painter.save()
        painter.setPen(QColor(pal.border))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())
        painter.restore()


# -- how a shortcut works: a drawn story, step by step ---------------------------------------------
ART = Path(__file__).resolve().parent / "art"
# story: one line per step; {keys} is replaced by the user's own shortcut
STORIES: dict[str, list[str]] = {
    "idle": ["Pick a shortcut to see how it works"],
    "push": [
        "Hold {keys} and speak",
        "Let go: Flow Local writes it out and tidies it",
        "The text lands where your cursor is",
    ],
    "hands": [
        "Tap {keys} to start",
        "Speak as long as you like, hands free",
        "Tap {keys} again to stop",
        "The text lands where your cursor is",
    ],
    "command": [
        "Select some text",
        "Hold {keys} and say what to change",
        "Let go: the AI rewrites the selection",
        "The selection is replaced. Ctrl+Z undoes it",
    ],
    "translate": [
        "Hold {keys} and speak, in Arabic or English",
        "Let go: the AI puts it into the language you chose",
        "The translation lands where your cursor is",
    ],
    "fix": [
        "Type the right word over the wrong one and select it",
        "Press {keys}",
        "Flow Local offers to add it to your dictionary",
    ],
}
STORY_HOLD_MS = 1600  # each step stays this long: time to read its line


def paint_focus_ring(painter: QPainter, widget: QWidget) -> None:
    """A visible focus ring for keyboard users, in the theme's colour."""
    painter.setOpacity(1.0)
    painter.setPen(QPen(QColor(current_palette().border_strong), 1))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(QRectF(widget.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)


class CrossFadeArt(QWidget):
    """A drawing from ``ART`` that cross-fades into the next one. It follows the theme, keeps its
    aspect ratio and shrinks with a narrow window (never below 160 px, never above ``WIDTH``).

    A subclass names the file of the drawing shown now (``art_name``) and calls ``fade_from_here``
    just before it changes what that is.
    """

    WIDTH = 340  # logical px at most

    def __init__(self, accessible_name: str) -> None:
        super().__init__()
        self.setAccessibleName(accessible_name)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._art: dict[str, QPixmap] = {}  # loaded on first use: most drawings are never seen
        self._old: QPixmap | None = None
        self._mix = 1.0
        self._fade = QVariantAnimation(self)
        self._fade.setDuration(MOTION_ENTER_MS)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.valueChanged.connect(self._fading)
        notifier.changed.connect(self.refresh)

    def art_name(self) -> str:  # e.g. "story-push-0"; "-dark.png" or "-light.png" is added
        raise NotImplementedError

    def current_art(self) -> QPixmap:
        name = self.art_name()
        if name not in self._art:
            theme = "dark" if current_palette() is DARK else "light"
            self._art[name] = QPixmap(str(ART / f"{name}-{theme}.png"))
        return self._art[name]

    def refresh(self) -> None:
        self._art.clear()
        self._fit_height()
        self.update()

    def fade_from_here(self) -> None:
        self._old = self.current_art()
        self._fade.stop()
        self._mix = 0.0
        self._fade.start()
        self.update()

    def _fading(self, value: object) -> None:
        self._mix = float(value)
        self.update()

    def _shown_width(self, width: int) -> float:
        return float(min(self.WIDTH, max(160, width)))

    def _fit_height(self) -> None:
        art = self.current_art()
        if not art.isNull():
            w = self._shown_width(self.width() or self.WIDTH)
            self.setFixedHeight(round(w * art.height() / art.width()))

    def resizeEvent(self, event) -> None:  # noqa: ANN001, N802
        super().resizeEvent(event)
        self._fit_height()

    def paintEvent(self, event) -> None:  # noqa: ANN001, N802
        art = self.current_art()
        if art.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        w = self._shown_width(self.width())
        rect = QRectF((self.width() - w) / 2, 0, w, w * art.height() / art.width())
        if self._mix < 1.0 and self._old is not None and not self._old.isNull():
            painter.setOpacity(1.0 - self._mix)
            painter.drawPixmap(rect, self._old, QRectF(self._old.rect()))
        painter.setOpacity(self._mix)
        painter.drawPixmap(rect, art, QRectF(art.rect()))
        if self.hasFocus():
            paint_focus_ring(painter, self)


class StoryPlayer(CrossFadeArt):
    """Plays a shortcut's story as drawn frames that cross-fade, once, then rests on the last one.

    Click to play it again; the arrow keys step through it by hand. Nothing loops and nothing
    moves while the player is hidden.
    """

    stepChanged = Signal(str, int)
    WIDTH = 340

    def __init__(self) -> None:
        super().__init__("How the selected shortcut works, drawn step by step")
        self.story, self.step = "idle", 0
        self._timer = QTimer(self)
        self._timer.setInterval(STORY_HOLD_MS)
        self._timer.timeout.connect(self.advance)
        self.refresh()

    def art_name(self) -> str:
        return f"story-{self.story}-{self.step}"

    @property
    def playing(self) -> bool:
        return self._timer.isActive()

    # playing ------------------------------------------------------------------------------
    def play(self, story: str) -> None:
        if story not in STORIES:
            return
        self.story = story
        self._show(0)
        if len(STORIES[story]) > 1:
            self._timer.start()

    def advance(self) -> None:
        last = len(STORIES[self.story]) - 1
        if self.step < last:
            self._show(self.step + 1)
        if self.step >= last:
            self.stop()

    def stop(self) -> None:
        self._timer.stop()

    def _show(self, step: int) -> None:
        self.fade_from_here()
        self.step = step
        self.stepChanged.emit(self.story, step)

    def hideEvent(self, event) -> None:  # noqa: ANN001, N802
        self.stop()
        super().hideEvent(event)

    # input --------------------------------------------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: ANN001, N802
        if event.button() == Qt.MouseButton.LeftButton and self.story != "idle":
            self.play(self.story)

    def keyPressEvent(self, event) -> None:  # noqa: ANN001, N802
        last = len(STORIES[self.story]) - 1
        if event.key() == Qt.Key.Key_Right and self.step < last:
            self.stop()
            self._show(self.step + 1)
        elif event.key() == Qt.Key.Key_Left and self.step > 0:
            self.stop()
            self._show(self.step - 1)
        elif event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return) and self.story != "idle":
            self.play(self.story)
        else:
            super().keyPressEvent(event)
