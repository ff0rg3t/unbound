"""Main window for the Unbound desktop patcher."""
from __future__ import annotations

import os
import secrets
import shutil
import tempfile
import threading
from pathlib import Path

from PySide6.QtCore import QThread, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import __version__, core, icons
from .theme import COLORS
from .widgets import ElidedLabel, ProgressBar, ReleaseComboBox, StageRow

DEFAULT_CATALOG_URL = os.environ.get("UNBOUND_CATALOG_URL", core.CATALOG_URL)

STAGES = (
    ("catalog", "Каталог", "SkyTok releases.json"),
    ("download", "Загрузка IPA", "Ожидание файла"),
    ("verify", "Проверка SHA-256", "Целостность загрузки"),
    ("inject", "Внедрение dylib", "arm64 · LC_LOAD_DYLIB"),
    ("pack", "Сборка IPA", "Unbound · без подписи"),
)

PHASE_STAGE = {"download": 1, "verify": 2, "inspect": 3, "inject": 3, "pack": 4}
PHASE_STATUS = {
    "download": "Загрузка",
    "verify": "Проверка SHA-256",
    "inspect": "Внедрение",
    "inject": "Внедрение",
    "pack": "Сборка IPA",
}


def _plural_versions(count: int) -> str:
    if count % 10 == 1 and count % 100 != 11:
        return "версия"
    if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        return "версии"
    return "версий"


class CatalogWorker(QThread):
    loaded = Signal(object)
    failed = Signal(str)

    def __init__(self, url: str, parent=None):
        super().__init__(parent)
        self._url = url
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        try:
            releases = core.fetch_releases(self._url, self._cancel.is_set)
            self.loaded.emit(releases)
        except core.PatchCancelled:
            return
        except core.PatchError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # keep the UI responsive on unexpected network errors
            self.failed.emit(f"Не удалось загрузить каталог версий: {exc}")


class PatchWorker(QThread):
    progress = Signal(str, float)
    succeeded = Signal(str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, release: core.Release, output_path: Path, dylib_path: Path,
                 bundle_dir: Path | None, parent=None):
        super().__init__(parent)
        self.release = release
        self.output_path = output_path
        self.dylib_path = dylib_path
        self.bundle_dir = bundle_dir
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel.is_set()

    def run(self) -> None:
        temp_dir = Path(tempfile.mkdtemp(prefix="unbound-desktop-"))
        staging = self.output_path.with_name(
            f".{self.output_path.name}.{secrets.token_hex(4)}.building.ipa"
        )
        try:
            input_path = temp_dir / self.release.file_name
            core.download_release(
                self.release,
                input_path,
                on_progress=self.progress.emit,
                cancel=self._cancel.is_set,
            )
            if self._cancel.is_set():
                raise core.PatchCancelled()
            core.patch_ipa(
                input_path,
                staging,
                self.dylib_path,
                bundle_dir=self.bundle_dir,
                display_name="Unbound",
                on_progress=self.progress.emit,
                cancel=self._cancel.is_set,
            )
            os.replace(staging, self.output_path)
            self.succeeded.emit(str(self.output_path))
        except core.PatchCancelled:
            self.cancelled.emit()
        except core.PatchError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"Не удалось выполнить патч: {exc}")
        finally:
            try:
                staging.unlink(missing_ok=True)
            except OSError:
                pass
            shutil.rmtree(temp_dir, ignore_errors=True)


class PatcherWindow(QMainWindow):
    def __init__(self, catalog_url: str = DEFAULT_CATALOG_URL, parent=None, autoload: bool = True):
        super().__init__(parent)
        self._catalog_url = catalog_url
        self._releases: list[core.Release] = []
        self._selected_release: core.Release | None = None
        self._catalog_state = "loading"
        self._populating = False
        self._auto_output = True
        self._output_path: Path | None = None
        self._last_output: str | None = None
        self._active_stage = 0

        self._catalog_worker: CatalogWorker | None = None
        self._catalog_active = False
        self._patch_worker: PatchWorker | None = None
        self._patch_active = False
        self._close_requested = False

        self._dylib, self._bundle = core.find_default_resources()
        download_dir = Path.home() / "Downloads"
        self._auto_dir = download_dir if download_dir.is_dir() else Path.home()

        self.setWindowTitle("Unbound Patcher")
        self.setWindowIcon(icons.app_icon())
        self.setMinimumSize(900, 620)
        self.resize(980, 640)
        self._build_ui()
        self._set_output_path(self._default_output_for(None), auto=True)
        if autoload:
            self._start_catalog_refresh()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        root = QWidget(self)
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(self._build_header())
        line = QFrame()
        line.setObjectName("headerLine")
        outer.addWidget(line)

        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(32, 24, 32, 24)
        body_layout.setSpacing(24)
        body_layout.addLayout(self._build_main_column(), 1)
        body_layout.addWidget(self._build_pipeline_panel(), 0)
        outer.addWidget(body, 1)

    def _build_header(self) -> QWidget:
        header = QFrame()
        header.setObjectName("header")
        header.setFixedHeight(64)
        layout = QHBoxLayout(header)
        layout.setContentsMargins(32, 0, 32, 0)
        layout.setSpacing(10)

        mark = QLabel()
        mark.setPixmap(icons.mark_pixmap(24, COLORS["text"]))
        mark.setFixedSize(24, 24)
        layout.addWidget(mark)

        brand = QLabel("Unbound")
        brand.setObjectName("brand")
        layout.addWidget(brand)

        divider = QFrame()
        divider.setFixedSize(1, 16)
        divider.setStyleSheet(f"background: {COLORS['border']}; border: none;")
        layout.addSpacing(2)
        layout.addWidget(divider)
        layout.addSpacing(2)

        sub = QLabel("Patcher")
        sub.setObjectName("brandSub")
        layout.addWidget(sub)

        layout.addStretch(1)

        version = QLabel(f"desktop {__version__}")
        version.setObjectName("meta")
        layout.addWidget(version)
        layout.addSpacing(12)

        self.refresh_button = QPushButton("Обновить каталог")
        self.refresh_button.setObjectName("secondary")
        self.refresh_button.setIcon(icons.icon("refresh", COLORS["text"], 15))
        self.refresh_button.setIconSize(self._icon_size(15))
        self.refresh_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_button.setToolTip("Загрузить список версий TikTok с SkyTok заново")
        self.refresh_button.clicked.connect(self._on_refresh_clicked)
        layout.addWidget(self.refresh_button)
        return header

    @staticmethod
    def _icon_size(size: int):
        from PySide6.QtCore import QSize

        return QSize(size, size)

    def _build_main_column(self) -> QVBoxLayout:
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)

        title = QLabel("Подготовка IPA TikTok")
        title.setObjectName("title")
        column.addWidget(title)
        column.addSpacing(8)

        subtitle = QLabel("Скачивает расшифрованный IPA из каталога SkyTok и внедряет Unbound.dylib")
        subtitle.setObjectName("subtitle")
        subtitle.setWordWrap(True)
        column.addWidget(subtitle)
        column.addSpacing(24)

        source_label = QLabel("Источник")
        source_label.setObjectName("section")
        column.addWidget(source_label)
        column.addSpacing(8)
        column.addWidget(self._build_source_panel())
        column.addSpacing(20)

        output_label = QLabel("Сохранить как")
        output_label.setObjectName("section")
        column.addWidget(output_label)
        column.addSpacing(8)
        column.addWidget(self._build_output_panel())
        column.addSpacing(24)

        column.addLayout(self._build_actions())
        column.addStretch(1)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(8)
        lock = QLabel()
        lock.setPixmap(icons.icon_pixmap("shield", COLORS["muted"], 15))
        lock.setFixedSize(15, 15)
        footer.addWidget(lock, 0, Qt.AlignmentFlag.AlignTop)
        note = QLabel("Готовый IPA не подписан — подпишите его Sideloadly, AltStore или Feather")
        note.setObjectName("note")
        note.setWordWrap(True)
        footer.addWidget(note, 1)
        column.addLayout(footer)
        return column

    def _build_source_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("panel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(0)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(12)
        self.release_combo = ReleaseComboBox()
        self.release_combo.setFixedWidth(196)
        self.release_combo.setAccessibleName("Версия TikTok")
        self.release_combo.currentIndexChanged.connect(self._on_release_changed)
        top.addWidget(self.release_combo)
        top.addStretch(1)
        self.size_label = QLabel("—")
        self.size_label.setObjectName("meta")
        self.size_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(self.size_label)
        layout.addLayout(top)
        layout.addSpacing(10)

        divider = QFrame()
        divider.setObjectName("line")
        layout.addWidget(divider)
        layout.addSpacing(10)

        meta = QHBoxLayout()
        meta.setContentsMargins(0, 0, 0, 0)
        meta.setSpacing(12)
        self.file_label = ElidedLabel("—", Qt.TextElideMode.ElideRight)
        self.file_label.setObjectName("meta")
        meta.addWidget(self.file_label, 1)
        self.sha_label = QLabel("—")
        self.sha_label.setObjectName("meta")
        self.sha_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        meta.addWidget(self.sha_label, 0)
        layout.addLayout(meta)
        return panel

    def _build_output_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("panel")
        layout = QHBoxLayout(panel)
        layout.setContentsMargins(14, 10, 10, 10)
        layout.setSpacing(10)

        icon = QLabel()
        icon.setPixmap(icons.icon_pixmap("file", COLORS["muted"], 16))
        icon.setFixedSize(16, 16)
        layout.addWidget(icon)

        self.path_label = ElidedLabel("", Qt.TextElideMode.ElideMiddle)
        self.path_label.setObjectName("body")
        layout.addWidget(self.path_label, 1)

        self.choose_button = QPushButton("Выбрать…")
        self.choose_button.setObjectName("secondary")
        self.choose_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.choose_button.clicked.connect(self._choose_output)
        layout.addWidget(self.choose_button)
        return panel

    def _build_actions(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)

        self.primary_button = QPushButton("Скачать и пропатчить")
        self.primary_button.setObjectName("primary")
        self.primary_button.setIcon(icons.icon("download", COLORS["base"], 16, COLORS["muted"]))
        self.primary_button.setIconSize(self._icon_size(16))
        self.primary_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.primary_button.clicked.connect(self._start_patch)
        row.addWidget(self.primary_button)

        self.cancel_button = QPushButton("Отменить")
        self.cancel_button.setObjectName("secondary")
        self.cancel_button.setIcon(icons.icon("x", COLORS["text"], 15))
        self.cancel_button.setIconSize(self._icon_size(15))
        self.cancel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_button.clicked.connect(self._cancel_patch)
        self.cancel_button.hide()
        row.addWidget(self.cancel_button)

        self.open_folder_button = QPushButton("Открыть папку")
        self.open_folder_button.setObjectName("secondary")
        self.open_folder_button.setIcon(icons.icon("folder", COLORS["text"], 15))
        self.open_folder_button.setIconSize(self._icon_size(15))
        self.open_folder_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_folder_button.clicked.connect(self._open_output_folder)
        self.open_folder_button.hide()
        row.addWidget(self.open_folder_button)

        row.addStretch(1)
        return row

    def _build_pipeline_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("pipelinePanel")
        panel.setFixedWidth(292)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(0)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        heading = QLabel("Ход сборки")
        heading.setObjectName("panelHeading")
        header.addWidget(heading)
        header.addStretch(1)
        if self._dylib is not None:
            components = f"Unbound.dylib · {core.human_size(self._dylib.stat().st_size)}"
        else:
            components = "Unbound.dylib не найден"
        self.components_label = QLabel(components)
        self.components_label.setObjectName("meta")
        header.addWidget(self.components_label)
        layout.addLayout(header)
        layout.addSpacing(16)

        self.stage_rows: list[StageRow] = []
        for index, (_key, title, detail) in enumerate(STAGES):
            row = StageRow(title, detail, first=index == 0, last=index == len(STAGES) - 1)
            self.stage_rows.append(row)
            layout.addWidget(row)

        layout.addStretch(1)

        divider = QFrame()
        divider.setObjectName("line")
        layout.addWidget(divider)
        layout.addSpacing(16)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.setSpacing(8)
        self.status_label = QLabel("Загрузка каталога")
        self.status_label.setObjectName("statusText")
        status_row.addWidget(self.status_label)
        status_row.addStretch(1)
        self.percent_label = QLabel("—")
        self.percent_label.setObjectName("percent")
        status_row.addWidget(self.percent_label)
        layout.addLayout(status_row)
        layout.addSpacing(8)

        self.progress_bar = ProgressBar()
        layout.addWidget(self.progress_bar)
        layout.addSpacing(12)

        self.note_label = QLabel("")
        self.note_label.setObjectName("note")
        self.note_label.setWordWrap(True)
        self.note_label.setMinimumHeight(32)
        self.note_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.note_label)
        return panel

    # ------------------------------------------------------------------
    # Catalog and selection
    # ------------------------------------------------------------------

    def _start_catalog_refresh(self) -> None:
        if self._catalog_active or self._patch_active:
            return
        self._catalog_state = "loading"
        self._catalog_active = True
        self._reset_stage_rows()
        self.stage_rows[0].set_state("active")
        self.stage_rows[0].set_detail("Загрузка releases.json")
        self._refresh_connectors()
        self._active_stage = 0

        if not self._releases:
            self._populate_combo_placeholder("Загрузка…")
            self.file_label.set_full_text("—")
            self.sha_label.setText("—")
            self.size_label.setText("—")
        self._set_status("Каталог", "—", 0.0, "Получение списка версий с skytok.site")
        self._sync_controls()

        worker = CatalogWorker(self._catalog_url, self)
        worker.loaded.connect(self._on_catalog_loaded)
        worker.failed.connect(self._on_catalog_failed)
        worker.finished.connect(self._on_catalog_finished)
        self._catalog_worker = worker
        worker.start()

    def _on_refresh_clicked(self) -> None:
        if not self._catalog_active and not self._patch_active:
            self._start_catalog_refresh()

    def _on_catalog_loaded(self, releases: list[core.Release]) -> None:
        if self._close_requested:
            return
        previous = self._selected_release.version if self._selected_release else None
        self._releases = releases
        if not releases:
            self._catalog_state = "error"
            self.stage_rows[0].set_state("error")
            self.stage_rows[0].set_detail("Нет доступных сборок")
            self._refresh_connectors()
            self._populate_combo_placeholder("Нет данных")
            self._selected_release = None
            self.file_label.set_full_text("—")
            self.sha_label.setText("—")
            self.size_label.setText("—")
            self._set_status("Ошибка", "—", 0.0, "В каталоге SkyTok нет доступных сборок TikTok", error=True)
            return

        self._catalog_state = "ready"
        self._populate_releases(releases, previous)
        self._last_output = None
        self.stage_rows[0].set_state("done")
        self.stage_rows[0].set_detail(
            f"{len(releases)} {_plural_versions(len(releases))} · SkyTok"
        )
        self._reset_to_idle()

    def _on_catalog_failed(self, message: str) -> None:
        if self._close_requested:
            return
        if self._releases:
            self._catalog_state = "ready"
            self.stage_rows[0].set_state("done")
            self.stage_rows[0].set_detail(
                f"{len(self._releases)} {_plural_versions(len(self._releases))} · SkyTok"
            )
            self._refresh_connectors()
            self._set_status("Ошибка обновления", "—", 0.0, message, error=True)
            return
        self._catalog_state = "error"
        self.stage_rows[0].set_state("error")
        self.stage_rows[0].set_detail("Каталог недоступен")
        self._refresh_connectors()
        self._populate_combo_placeholder("Нет данных")
        self._selected_release = None
        self.file_label.set_full_text("—")
        self.sha_label.setText("—")
        self.size_label.setText("—")
        self._set_status("Ошибка", "—", 0.0, message, error=True)

    def _on_catalog_finished(self) -> None:
        worker = self.sender()
        if isinstance(worker, QThread):
            worker.deleteLater()
        self._catalog_worker = None
        self._catalog_active = False
        if self._close_requested:
            self._maybe_close()
            return
        self._sync_controls()

    def _populate_combo_placeholder(self, text: str) -> None:
        self._populating = True
        try:
            self.release_combo.clear()
            self.release_combo.addItem(text)
            self.release_combo.setCurrentIndex(0)
        finally:
            self._populating = False

    def _populate_releases(self, releases: list[core.Release], previous: str | None) -> None:
        self._populating = True
        try:
            self.release_combo.clear()
            selected_index = 0
            for index, release in enumerate(releases):
                self.release_combo.addItem(f"TikTok {release.version}", release.version)
                if release.version == previous:
                    selected_index = index
            self.release_combo.setCurrentIndex(selected_index)
        finally:
            self._populating = False
        self._selected_release = releases[selected_index]
        self._apply_release_metadata(self._selected_release)
        if self._auto_output:
            self._set_output_path(self._default_output_for(self._selected_release), auto=True)

    def _apply_release_metadata(self, release: core.Release) -> None:
        self.size_label.setText(core.human_size(release.size))
        self.file_label.set_full_text(release.file_name)
        digest = release.sha256
        self.sha_label.setText(f"SHA-256 {digest[:8]}…{digest[-8:]}")
        self.sha_label.setToolTip(digest)

    def _on_release_changed(self, index: int) -> None:
        if self._populating or index < 0 or index >= len(self._releases):
            return
        self._selected_release = self._releases[index]
        self._apply_release_metadata(self._selected_release)
        if self._auto_output:
            self._set_output_path(self._default_output_for(self._selected_release), auto=True)
        self._last_output = None
        self._reset_to_idle()

    # ------------------------------------------------------------------
    # Output path
    # ------------------------------------------------------------------

    def _default_output_for(self, release: core.Release | None) -> Path:
        if release is None:
            return self._auto_dir / "Unbound-TikTok.ipa"
        return self._auto_dir / f"Unbound-TikTok-{release.version}.ipa"

    def _set_output_path(self, path: Path, auto: bool) -> None:
        self._output_path = Path(path)
        self._auto_output = auto
        self.path_label.set_full_text(self._display_path(self._output_path))
        self.path_label.setToolTip(str(self._output_path))

    @staticmethod
    def _display_path(path: Path) -> str:
        try:
            relative = path.relative_to(Path.home())
            return "~/" + relative.as_posix()
        except ValueError:
            return str(path)

    def _choose_output(self) -> None:
        if self._patch_active:
            return
        start = str(self._output_path or self._default_output_for(self._selected_release))
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить IPA",
            start,
            "IPA (*.ipa)",
        )
        if not filename:
            return
        path = Path(filename)
        if path.suffix.lower() != ".ipa":
            path = path.with_name(path.name + ".ipa")
        self._set_output_path(path, auto=False)

    # ------------------------------------------------------------------
    # Patching
    # ------------------------------------------------------------------

    def _start_patch(self) -> None:
        if self._patch_active or self._catalog_active:
            return
        if self._selected_release is None or self._dylib is None or self._output_path is None:
            return
        output = self._output_path
        if not output.parent.is_dir():
            self._set_status(
                "Ошибка", "—", 0.0,
                "Папка для сохранения недоступна — выберите другой путь", error=True,
            )
            return
        if output.exists():
            confirm = QMessageBox(self)
            confirm.setWindowTitle("Unbound Patcher")
            confirm.setText(f"«{output.name}» уже существует. Заменить его?")
            replace = confirm.addButton("Заменить", QMessageBox.ButtonRole.AcceptRole)
            cancel = confirm.addButton("Отмена", QMessageBox.ButtonRole.RejectRole)
            confirm.setDefaultButton(cancel)
            confirm.exec()
            if confirm.clickedButton() is not replace:
                return
            if not os.access(output, os.W_OK):
                self._set_status(
                    "Ошибка", "—", 0.0,
                    "Нет прав на замену существующего файла — выберите другой путь", error=True,
                )
                return

        self._reset_stage_rows()
        self.stage_rows[0].set_state("done")
        self.stage_rows[0].set_detail(
            f"{len(self._releases)} {_plural_versions(len(self._releases))} · SkyTok"
        )
        self._refresh_connectors()
        self._active_stage = 1
        self._last_output = None
        self._patch_active = True
        self._sync_controls()
        self._set_status("Загрузка", "0%", 0.0, "Проверка SHA-256 выполняется перед внедрением")

        worker = PatchWorker(self._selected_release, output, self._dylib, self._bundle, self)
        worker.progress.connect(self._on_patch_progress)
        worker.succeeded.connect(self._on_patch_succeeded)
        worker.failed.connect(self._on_patch_failed)
        worker.cancelled.connect(self._on_patch_cancelled)
        worker.finished.connect(self._on_patch_finished)
        self._patch_worker = worker
        worker.start()

    def _cancel_patch(self) -> None:
        if not self._patch_active or self._patch_worker is None:
            return
        self._patch_worker.cancel()
        self.cancel_button.setEnabled(False)
        self.status_label.setText("Отмена")
        self.note_label.setStyleSheet("")
        self.note_label.setText("Останавливаем загрузку и удаляем временные файлы…")

    def _on_patch_progress(self, phase: str, fraction: float) -> None:
        if not self._patch_active or self._selected_release is None:
            return
        index = PHASE_STAGE.get(phase)
        if index is None:
            return
        for row_index in range(index):
            if self.stage_rows[row_index].state != "done":
                self.stage_rows[row_index].set_state("done")
        row = self.stage_rows[index]
        if row.state != "active":
            row.set_state("active")
        self._active_stage = index
        release = self._selected_release
        fraction = min(max(fraction, 0.0), 1.0)

        if phase == "download":
            row.set_detail(f"{core.human_size(int(fraction * release.size))} / {core.human_size(release.size)}")
            overall = fraction * 0.45
        elif phase == "verify":
            row.set_detail(f"SHA-256 · {fraction * 100:.0f}%")
            overall = 0.45 + fraction * 0.05
        elif phase == "inspect":
            row.set_detail("Чтение структуры IPA")
            overall = 0.50 + fraction * 0.015
        elif phase == "inject":
            row.set_detail("arm64 · LC_LOAD_DYLIB")
            overall = 0.515 + fraction * 0.035
        else:
            row.set_detail(f"Упаковка · {fraction * 100:.0f}%")
            overall = 0.55 + fraction * 0.45

        self._refresh_connectors()
        self.status_label.setText(PHASE_STATUS[phase])
        self.percent_label.setText(f"{overall * 100:.0f}%")
        self.progress_bar.set_progress(overall, COLORS["accent"])

    def _on_patch_succeeded(self, output_path: str) -> None:
        for row in self.stage_rows:
            row.set_state("done")
        self._active_stage = 4
        try:
            final_size = Path(output_path).stat().st_size
            self.stage_rows[4].set_detail(f"{core.human_size(final_size)} · готов")
        except OSError:
            self.stage_rows[4].set_detail("Готов")
        self._refresh_connectors()
        self._last_output = output_path
        self._set_status(
            "Готово", "100%", 1.0,
            "IPA готов — подпишите его перед установкой на iPhone",
            success=True,
        )

    def _on_patch_failed(self, message: str) -> None:
        for row in self.stage_rows:
            if row.state == "active":
                row.set_state("error")
                row.set_detail("Ошибка")
        self._refresh_connectors()
        self.status_label.setText("Ошибка")
        self.note_label.setStyleSheet(f"color: {COLORS['error']};")
        self.note_label.setText(message)
        self.progress_bar.set_progress(self.progress_bar.fraction, COLORS["error"])

    def _on_patch_cancelled(self) -> None:
        self._reset_to_idle(
            status="Отменено",
            note="Операция отменена, временные файлы удалены",
        )

    def _on_patch_finished(self) -> None:
        worker = self.sender()
        if isinstance(worker, QThread):
            worker.deleteLater()
        self._patch_worker = None
        self._patch_active = False
        if self._close_requested:
            self._maybe_close()
            return
        self._sync_controls()

    # ------------------------------------------------------------------
    # Pipeline and state rendering
    # ------------------------------------------------------------------

    def _reset_stage_rows(self) -> None:
        for row, (_key, _title, detail) in zip(self.stage_rows, STAGES):
            row.set_state("pending")
            row.set_detail(detail)
        self._refresh_connectors()

    def _refresh_connectors(self) -> None:
        previous_done = False
        for row in self.stage_rows:
            row.set_previous_done(previous_done)
            previous_done = row.state == "done"
            row.update()

    def _set_status(self, status: str, percent: str, fraction: float,
                    note: str, error: bool = False, success: bool = False) -> None:
        self.status_label.setText(status)
        self.percent_label.setText(percent)
        color = COLORS["success"] if success else COLORS["accent"]
        self.progress_bar.set_progress(fraction, color)
        if error:
            self.note_label.setStyleSheet(f"color: {COLORS['error']};")
        elif success:
            self.note_label.setStyleSheet(f"color: {COLORS['success']};")
        else:
            self.note_label.setStyleSheet("")
        self.note_label.setText(note)

    def _idle_note(self) -> tuple[str, bool]:
        if self._dylib is None:
            return "Unbound.dylib не найден — соберите проект командой ./patcher/build.sh", True
        if self._bundle is None:
            return "Infinitok.bundle не найден: строки локализации не будут внедрены", True
        return "SHA-256 проверяется перед внедрением", False

    def _reset_to_idle(self, status: str = "Ожидание", note: str | None = None) -> None:
        self._reset_stage_rows()
        if self._releases:
            self.stage_rows[0].set_state("done")
            self.stage_rows[0].set_detail(
                f"{len(self._releases)} {_plural_versions(len(self._releases))} · SkyTok"
            )
        self._refresh_connectors()
        self._active_stage = 0
        if note is None:
            note, is_error = self._idle_note()
            self._set_status(status, "0%", 0.0, note, error=is_error)
        else:
            self._set_status(status, "0%", 0.0, note)

    def _sync_controls(self) -> None:
        busy = self._catalog_active or self._patch_active
        catalog_ready = self._catalog_state == "ready" and self._selected_release is not None
        can_start = (
            not busy
            and catalog_ready
            and self._dylib is not None
            and self._output_path is not None
        )
        self.refresh_button.setEnabled(not busy)
        self.release_combo.setEnabled(not busy and self._catalog_state == "ready" and bool(self._releases))
        self.choose_button.setEnabled(not busy)
        self.primary_button.setEnabled(can_start)
        self.primary_button.setText("Идёт сборка…" if self._patch_active else "Скачать и пропатчить")
        self.cancel_button.setVisible(self._patch_active)
        self.cancel_button.setEnabled(
            self._patch_active and not (self._patch_worker is not None and self._patch_worker.is_cancelled)
        )
        self.open_folder_button.setVisible(bool(self._last_output) and not busy)

    def _open_output_folder(self) -> None:
        if not self._last_output:
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self._last_output).parent)))

    # ------------------------------------------------------------------
    # Shutdown
    # ------------------------------------------------------------------

    def _maybe_close(self) -> None:
        if self._close_requested and not self._catalog_active and not self._patch_active:
            self._close_requested = False
            QTimer.singleShot(0, self.close)

    def closeEvent(self, event) -> None:
        busy = self._catalog_active or self._patch_active
        if busy:
            if self._patch_active and not self._close_requested:
                box = QMessageBox(self)
                box.setWindowTitle("Unbound Patcher")
                box.setText("Идёт сборка IPA. Отменить её и закрыть приложение?")
                stop = box.addButton("Отменить и закрыть", QMessageBox.ButtonRole.AcceptRole)
                stay = box.addButton("Продолжить", QMessageBox.ButtonRole.RejectRole)
                box.setDefaultButton(stay)
                box.exec()
                if box.clickedButton() is not stop:
                    event.ignore()
                    return
            self._close_requested = True
            if self._catalog_worker is not None:
                self._catalog_worker.cancel()
            if self._patch_worker is not None:
                self._patch_worker.cancel()
                self.cancel_button.setEnabled(False)
            event.ignore()
            return
        super().closeEvent(event)
