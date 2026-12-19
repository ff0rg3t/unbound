"""Custom painted widgets for the desktop patcher."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QComboBox, QLabel, QListView, QSizePolicy, QVBoxLayout, QWidget

from . import icons
from .theme import COLORS, font

STAGE_STATES = ("pending", "active", "done", "error")


class ElidedLabel(QLabel):
    """A single-line label that middle-elides its text and keeps the full tooltip."""

    def __init__(self, text: str = "", mode: Qt.TextElideMode = Qt.TextElideMode.ElideMiddle, parent=None):
        super().__init__(parent)
        self._full_text = ""
        self._mode = mode
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(0)
        self.set_full_text(text)

    def set_full_text(self, text: str) -> None:
        self._full_text = text
        self.setToolTip(text)
        self.setAccessibleName(text)
        self._refresh()

    def full_text(self) -> str:
        return self._full_text

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._refresh()

    def _refresh(self) -> None:
        width = max(0, self.width())
        self.setText(self.fontMetrics().elidedText(self._full_text, self._mode, width))


class ReleaseComboBox(QComboBox):
    """ComboBox with a crisp inline chevron and no accidental wheel changes."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setView(QListView(self))
        self.setMaxVisibleItems(8)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._chevron = QLabel(self)
        self._chevron.setPixmap(icons.icon_pixmap("chevron-down", COLORS["muted"], 14))
        self._chevron.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._chevron.setStyleSheet("background: transparent; border: none;")

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        size = self._chevron.sizeHint()
        self._chevron.setGeometry(
            self.width() - 16 - size.width() // 2,
            (self.height() - size.height()) // 2,
            size.width(),
            size.height(),
        )

    def wheelEvent(self, event) -> None:
        if not self.hasFocus():
            event.ignore()
            return
        super().wheelEvent(event)


class StageRow(QWidget):
    """One node on the build pipeline rail."""

    def __init__(self, title: str, detail: str, first: bool = False, last: bool = False, parent=None):
        super().__init__(parent)
        self.setFixedHeight(54)
        self._state = "pending"
        self._first = first
        self._last = last
        self._prev_done = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 8, 0, 8)
        layout.setSpacing(2)
        self._title = QLabel(title, self)
        self._title.setFont(font(13, QFont.Weight.Medium))
        self._detail = QLabel(detail, self)
        self._detail.setFont(font(11, mono=True))
        layout.addWidget(self._title)
        layout.addWidget(self._detail)
        self._detail.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self._apply_state()

    @property
    def state(self) -> str:
        return self._state

    def set_state(self, state: str) -> None:
        if state not in STAGE_STATES:
            raise ValueError(f"Unknown stage state: {state}")
        if state != self._state:
            self._state = state
            self._apply_state()
            self.update()

    def set_detail(self, text: str) -> None:
        self._detail.setText(text)

    def detail_text(self) -> str:
        return self._detail.text()

    def set_previous_done(self, done: bool) -> None:
        if done != self._prev_done:
            self._prev_done = done
            self.update()

    def _apply_state(self) -> None:
        title_colors = {
            "pending": COLORS["secondary"],
            "active": COLORS["text"],
            "done": COLORS["text"],
            "error": COLORS["text"],
        }
        detail_colors = {
            "pending": COLORS["muted"],
            "active": COLORS["secondary"],
            "done": COLORS["muted"],
            "error": COLORS["error"],
        }
        self._title.setStyleSheet(f"color: {title_colors[self._state]};")
        self._detail.setStyleSheet(f"color: {detail_colors[self._state]};")

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        center_x = 8
        center_y = 17

        border = QColor(COLORS["border"])
        success = QColor(COLORS["success"])
        muted = QColor(COLORS["border_strong"])

        if not self._first:
            pen = QPen(success if self._prev_done else border, 1)
            painter.setPen(pen)
            painter.drawLine(center_x, 0, center_x, center_y - 11)
        if not self._last:
            pen = QPen(success if self._state == "done" else border, 1)
            painter.setPen(pen)
            painter.drawLine(center_x, center_y + 11, center_x, self.height())

        if self._state == "pending":
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(muted, 1.5))
            painter.drawEllipse(QRectF(center_x - 4.5, center_y - 4.5, 9, 9))
        elif self._state == "active":
            ring = QColor(COLORS["accent"])
            ring.setAlpha(110)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(ring, 1.5))
            painter.drawEllipse(QRectF(center_x - 8, center_y - 8, 16, 16))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(COLORS["accent"]))
            painter.drawEllipse(QRectF(center_x - 4, center_y - 4, 8, 8))
        elif self._state == "done":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(success)
            painter.drawEllipse(QRectF(center_x - 4.5, center_y - 4.5, 9, 9))
        else:
            ring = QColor(COLORS["error"])
            ring.setAlpha(110)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(ring, 1.5))
            painter.drawEllipse(QRectF(center_x - 8, center_y - 8, 16, 16))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(COLORS["error"]))
            painter.drawEllipse(QRectF(center_x - 4, center_y - 4, 8, 8))
        painter.end()


class ProgressBar(QWidget):
    """Thin graphite progress line; the clipped fill keeps both ends rounded."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(6)
        self._fraction = 0.0
        self._color = COLORS["accent"]
        self.setAccessibleName("Прогресс сборки")

    @property
    def fraction(self) -> float:
        return self._fraction

    def set_progress(self, fraction: float, color: str | None = None) -> None:
        self._fraction = min(max(float(fraction), 0.0), 1.0)
        if color is not None:
            self._color = color
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = self.width()
        height = self.height()
        radius = height / 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(COLORS["elevated"]))
        painter.drawRoundedRect(QRectF(0, 0, width, height), radius, radius)
        if self._fraction > 0:
            painter.setClipRect(QRectF(0, 0, width * self._fraction, height))
            painter.setBrush(QColor(self._color))
            painter.drawRoundedRect(QRectF(0, 0, width, height), radius, radius)
        painter.end()
