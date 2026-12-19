"""Application entry point for the Unbound desktop patcher."""
from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    from PySide6.QtWidgets import QApplication

    from .theme import setup_theme
    from .window import PatcherWindow

    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("Unbound Patcher")
    app.setApplicationDisplayName("Unbound Patcher")
    app.setOrganizationName("Unbound")
    setup_theme(app)

    window = PatcherWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
