from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    from PySide6.QtWidgets import QApplication
except ImportError:  # pragma: no cover - optional desktop dependency
    QApplication = None


@unittest.skipIf(QApplication is None, "PySide6 is not installed")
class WindowSmokeTest(unittest.TestCase):
    app = None
    window = None

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        from unbound_patcher.theme import setup_theme

        setup_theme(cls.app)

    def setUp(self) -> None:
        from unbound_patcher.window import PatcherWindow

        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        dylib = self.root / "Unbound.dylib"
        dylib.write_bytes(b"x" * 1024)
        bundle = self.root / "Infinitok.bundle"
        (bundle / "en.lproj").mkdir(parents=True)
        (bundle / "en.lproj" / "Localizable.strings").write_text("")
        self.window = PatcherWindow(autoload=False)
        self.window._dylib = dylib
        self.window._bundle = bundle
        self.window._auto_dir = self.root
        self.window._set_output_path(self.window._default_output_for(None), auto=True)

    def tearDown(self) -> None:
        if self.window is not None:
            self.window.close()
            self.window.deleteLater()
        self.app.processEvents()
        self.temp.cleanup()

    def _load_releases(self):
        from unbound_patcher import core

        release = core.Release(
            "48.0.0",
            "TikTok-48.0.0.ipa",
            573667764,
            "7e3eb7bb1bb98ac2f0ae257b8ecbb027aa0d6ffc813a79501f71efed73d7c167",
            "https://skytok.site/tiktok/TikTok-48.0.0.ipa",
        )
        self.window._catalog_active = False
        self.window._on_catalog_loaded([release])
        self.window._sync_controls()
        self.app.processEvents()
        return release

    def test_catalog_populates_combo_and_output(self) -> None:
        self._load_releases()
        self.assertEqual(self.window.release_combo.currentText(), "TikTok 48.0.0")
        self.assertEqual(self.window.size_label.text(), "547,1 МБ")
        self.assertEqual(self.window.file_label.full_text(), "TikTok-48.0.0.ipa")
        self.assertIn("7e3eb7bb…73d7c167", self.window.sha_label.text())
        self.assertEqual(self.window._output_path, self.root / "Unbound-TikTok-48.0.0.ipa")
        self.assertEqual(self.window.stage_rows[0].state, "done")
        self.assertTrue(self.window.primary_button.isEnabled())
        self.assertEqual(self.window.status_label.text(), "Ожидание")

    def test_progress_success_and_error_states(self) -> None:
        self._load_releases()
        self.window._patch_active = True
        self.window._sync_controls()
        self.window._on_patch_progress("download", 0.25)
        self.app.processEvents()
        self.assertEqual(self.window.stage_rows[1].state, "active")
        self.assertEqual(self.window.status_label.text(), "Загрузка")
        self.assertEqual(self.window.percent_label.text(), "11%")
        self.assertFalse(self.window.cancel_button.isHidden())

        self.window._on_patch_progress("verify", 0.5)
        self.assertEqual(self.window.stage_rows[1].state, "done")
        self.assertEqual(self.window.stage_rows[2].state, "active")
        self.window._on_patch_progress("inject", 0.5)
        self.assertEqual(self.window.stage_rows[2].state, "done")
        self.assertEqual(self.window.stage_rows[3].state, "active")
        self.window._on_patch_progress("pack", 1.0)
        self.assertEqual(self.window.percent_label.text(), "100%")

        output = self.root / "Unbound-TikTok-48.0.0.ipa"
        output.write_bytes(b"x" * 2048)
        self.window._on_patch_succeeded(str(output))
        self.window._patch_active = False
        self.window._sync_controls()
        self.app.processEvents()
        self.assertTrue(all(row.state == "done" for row in self.window.stage_rows))
        self.assertEqual(self.window.status_label.text(), "Готово")
        self.assertFalse(self.window.open_folder_button.isHidden())
        self.assertEqual(self.window.stage_rows[4].detail_text(), "2,0 КБ · готов")

        self.window._on_patch_failed("Не удалось скачать IPA")
        self.assertEqual(self.window.status_label.text(), "Ошибка")
        self.assertEqual(self.window.note_label.text(), "Не удалось скачать IPA")

        self.window._on_patch_cancelled()
        self.assertEqual(self.window.status_label.text(), "Отменено")
        self.assertEqual(self.window.percent_label.text(), "0%")


if __name__ == "__main__":
    unittest.main()
