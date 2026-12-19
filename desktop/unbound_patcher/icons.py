"""Small line icons and the Unbound mark rendered from inline SVG."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_ICON_BODIES = {
    "refresh": (
        '<path d="M20 11a8.1 8.1 0 0 0-15.5-5M4 3v4h4"/>'
        '<path d="M4 13a8.1 8.1 0 0 0 15.5 5M20 21v-4h-4"/>'
    ),
    "download": (
        '<path d="M12 3v12"/><path d="m7 10 5 5 5-5"/>'
        '<path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/>'
    ),
    "folder": (
        '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
    ),
    "x": '<path d="M6 6l12 12M18 6 6 18"/>',
    "check": '<path d="m5 12 4.5 4.5L19 7"/>',
    "alert": '<path d="M12 4 3 20h18z"/><path d="M12 10v4"/><path d="M12 17h.01"/>',
    "file": (
        '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/>'
        '<path d="M14 3v5h5"/>'
    ),
    "chevron-down": '<path d="m6 9 6 6 6-6"/>',
    "shield": (
        '<path d="M12 3 5 6v6c0 4.2 2.9 7.4 7 9 4.1-1.6 7-4.8 7-9V6z"/>'
        '<path d="m9 12 2 2 4-4"/>'
    ),
}

_MARK_PATH = "M3 3H10V18L15 23H17L29 11V21L20 30H12L3 21Z M22 3H29V4L22 11Z"


@lru_cache(maxsize=128)
def icon_pixmap(name: str, color: str, size: int = 16, ratio: int = 2) -> QPixmap:
    body = _ICON_BODIES[name]
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">'
        f"{body}</svg>"
    )
    pixmap = QPixmap(size * ratio, size * ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode("utf-8"))).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def icon(name: str, color: str, size: int = 16, disabled_color: str = "#747C87") -> QIcon:
    result = QIcon()
    result.addPixmap(icon_pixmap(name, color, size), QIcon.Mode.Normal, QIcon.State.Off)
    result.addPixmap(icon_pixmap(name, disabled_color, size), QIcon.Mode.Disabled, QIcon.State.Off)
    return result


@lru_cache(maxsize=16)
def mark_pixmap(size: int, color: str = "#F0F1F3", ratio: int = 2) -> QPixmap:
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
        f'<path fill="{color}" d="{_MARK_PATH}"/></svg>'
    )
    pixmap = QPixmap(size * ratio, size * ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode("utf-8"))).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def app_icon() -> QIcon:
    result = QIcon()
    for size in (32, 64, 128, 256):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#17191D"))
        painter.drawRoundedRect(QRectF(0, 0, size, size), size * 0.22, size * 0.22)
        mark = mark_pixmap(round(size * 0.58), "#F0F1F3", ratio=2)
        mark_size = size * 0.58
        painter.drawPixmap(
            QRectF((size - mark_size) / 2, (size - mark_size) / 2, mark_size, mark_size),
            mark,
            QRectF(0, 0, mark.width(), mark.height()),
        )
        painter.end()
        result.addPixmap(pixmap)
    return result
