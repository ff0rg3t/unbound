"""Unbound graphite palette, typography and Qt styles."""
from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

COLORS = {
    "base": "#111316",
    "sidebar": "#17191D",
    "surface": "#1D2025",
    "elevated": "#25292F",
    "border": "#30343A",
    "border_strong": "#474D56",
    "text": "#F0F1F3",
    "secondary": "#A1A7B0",
    "muted": "#747C87",
    "accent": "#A9B6C8",
    "success": "#78AC94",
    "error": "#D77F81",
}

UI_FAMILY = "Inter"
MONO_FAMILY = "JetBrains Mono"


def _pick_family(candidates: tuple[str, ...], fallback: str) -> str:
    available = set(QFontDatabase.families())
    for name in candidates:
        if name in available:
            return name
    return fallback


def font(size: int, weight: QFont.Weight = QFont.Weight.Normal, mono: bool = False) -> QFont:
    result = QFont(MONO_FAMILY if mono else UI_FAMILY)
    result.setPixelSize(size)
    result.setWeight(weight)
    result.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return result


def setup_theme(app: QApplication) -> None:
    global UI_FAMILY, MONO_FAMILY
    app.setStyle("Fusion")
    UI_FAMILY = _pick_family(
        ("Inter", "SF Pro Text", "Segoe UI", "Noto Sans", "DejaVu Sans"),
        app.font().family() or "Sans Serif",
    )
    MONO_FAMILY = _pick_family(
        ("JetBrains Mono", "SF Mono", "Cascadia Mono", "DejaVu Sans Mono"),
        "Monospace",
    )
    app.setFont(font(13))

    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(COLORS["base"]))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(COLORS["text"]))
    palette.setColor(QPalette.ColorRole.Base, QColor(COLORS["surface"]))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(COLORS["elevated"]))
    palette.setColor(QPalette.ColorRole.Text, QColor(COLORS["text"]))
    palette.setColor(QPalette.ColorRole.Button, QColor(COLORS["surface"]))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(COLORS["text"]))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(COLORS["accent"]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(COLORS["base"]))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(COLORS["elevated"]))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(COLORS["text"]))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(COLORS["muted"]))
    app.setPalette(palette)
    app.setStyleSheet(_stylesheet())


def _stylesheet() -> str:
    c = COLORS
    return f"""
    QWidget {{
        color: {c['text']};
        font-family: "{UI_FAMILY}";
    }}
    QWidget#root, QMainWindow {{
        background: {c['base']};
    }}
    QFrame#header {{
        background: {c['base']};
        border: none;
    }}
    QFrame#headerLine, QFrame#line {{
        background: {c['border']};
        border: none;
        max-height: 1px;
        min-height: 1px;
    }}
    QFrame#panel {{
        background: {c['surface']};
        border: 1px solid {c['border']};
        border-radius: 12px;
    }}
    QFrame#pipelinePanel {{
        background: {c['sidebar']};
        border: 1px solid {c['border']};
        border-radius: 12px;
    }}
    QLabel {{
        background: transparent;
        border: none;
    }}
    QLabel#brand {{
        font-size: 15px;
        font-weight: 600;
        color: {c['text']};
    }}
    QLabel#brandSub {{
        font-size: 13px;
        font-weight: 400;
        color: {c['secondary']};
    }}
    QLabel#title {{
        font-size: 22px;
        font-weight: 600;
        color: {c['text']};
    }}
    QLabel#subtitle {{
        font-size: 13px;
        font-weight: 400;
        color: {c['secondary']};
    }}
    QLabel#section {{
        font-size: 12px;
        font-weight: 500;
        color: {c['secondary']};
    }}
    QLabel#body {{
        font-size: 13px;
        font-weight: 400;
        color: {c['text']};
    }}
    QLabel#caption {{
        font-size: 12px;
        font-weight: 400;
        color: {c['muted']};
    }}
    QLabel#meta {{
        font-family: "{MONO_FAMILY}";
        font-size: 11px;
        font-weight: 400;
        color: {c['muted']};
    }}
    QLabel#panelHeading {{
        font-size: 12px;
        font-weight: 500;
        color: {c['secondary']};
    }}
    QLabel#statusText {{
        font-size: 13px;
        font-weight: 500;
        color: {c['text']};
    }}
    QLabel#percent {{
        font-family: "{MONO_FAMILY}";
        font-size: 12px;
        font-weight: 500;
        color: {c['secondary']};
    }}
    QLabel#note {{
        font-size: 12px;
        font-weight: 400;
        color: {c['muted']};
    }}
    QLabel#warning {{
        font-size: 12px;
        font-weight: 400;
        color: {c['error']};
    }}
    QPushButton {{
        font-size: 13px;
        font-weight: 500;
        border-radius: 8px;
        padding: 0 12px;
        min-height: 32px;
        outline: none;
    }}
    QPushButton#primary {{
        background: {c['text']};
        color: {c['base']};
        border: 1px solid {c['text']};
        font-weight: 600;
        padding: 0 16px;
        min-height: 40px;
    }}
    QPushButton#primary:hover {{
        background: #E2E4E8;
        border-color: #E2E4E8;
    }}
    QPushButton#primary:pressed {{
        background: #D3D7DD;
        border-color: #D3D7DD;
    }}
    QPushButton#primary:focus {{
        border: 1px solid {c['accent']};
    }}
    QPushButton#primary:disabled {{
        background: {c['elevated']};
        color: {c['muted']};
        border-color: {c['border']};
    }}
    QPushButton#secondary {{
        background: transparent;
        color: {c['text']};
        border: 1px solid {c['border']};
    }}
    QPushButton#secondary:hover {{
        background: {c['elevated']};
        border-color: {c['border_strong']};
    }}
    QPushButton#secondary:pressed {{
        background: {c['surface']};
    }}
    QPushButton#secondary:focus {{
        border: 1px solid {c['accent']};
    }}
    QPushButton#secondary:disabled {{
        color: {c['muted']};
        border-color: {c['surface']};
    }}
    QPushButton#link {{
        background: transparent;
        color: {c['accent']};
        border: none;
        padding: 0;
        min-height: 24px;
        text-align: left;
    }}
    QPushButton#link:hover {{
        color: {c['text']};
    }}
    QPushButton#link:focus {{
        text-decoration: underline;
    }}
    QComboBox {{
        background: {c['sidebar']};
        color: {c['text']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        padding: 0 32px 0 12px;
        min-height: 36px;
        font-size: 13px;
        font-weight: 500;
        outline: none;
    }}
    QComboBox:hover {{
        border-color: {c['border_strong']};
    }}
    QComboBox:focus {{
        border-color: {c['accent']};
    }}
    QComboBox:disabled {{
        color: {c['muted']};
        border-color: {c['surface']};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 32px;
    }}
    QComboBox::down-arrow {{
        image: none;
        width: 0;
        height: 0;
    }}
    QComboBox QAbstractItemView {{
        background: {c['surface']};
        color: {c['text']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        padding: 4px;
        outline: none;
        selection-background-color: {c['elevated']};
        selection-color: {c['text']};
    }}
    QComboBox QAbstractItemView::item {{
        min-height: 32px;
        padding: 0 8px;
        border-radius: 4px;
    }}
    QToolTip {{
        background: {c['elevated']};
        color: {c['text']};
        border: 1px solid {c['border']};
        padding: 6px 8px;
    }}
    QMessageBox {{
        background: {c['surface']};
    }}
    QMessageBox QLabel {{
        color: {c['text']};
        font-size: 13px;
    }}
    QMessageBox QPushButton {{
        background: transparent;
        color: {c['text']};
        border: 1px solid {c['border']};
        min-width: 88px;
        min-height: 32px;
    }}
    QMessageBox QPushButton:hover {{
        background: {c['elevated']};
    }}
    QMessageBox QPushButton:default {{
        background: {c['text']};
        color: {c['base']};
        border-color: {c['text']};
        font-weight: 600;
    }}
    """
