"""System tray icon for background operation."""

import os

from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (
    QSystemTrayIcon, QMenu, QAction, QMessageBox, QApplication
)

from core.config import load_config, set_autostart, APP_ICON


class TrayIcon(QSystemTrayIcon):
    def __init__(self, parent=None):
        super().__init__(parent)
        cfg = load_config()
        self._autostart_enabled = cfg.get("autostart", False)
        self._setup_menu()
        self.activated.connect(self._on_activated)

        if os.path.exists(APP_ICON):
            self.setIcon(QIcon(APP_ICON))
        self.setToolTip("下载分类助手")

    def _setup_menu(self):
        menu = QMenu()

        self.show_action = QAction("打开主窗口", self)
        self.show_action.triggered.connect(self._show_main)

        menu.addAction(self.show_action)
        menu.addSeparator()

        self.status_action = QAction("监控中", self)
        self.status_action.setEnabled(False)
        menu.addAction(self.status_action)

        menu.addSeparator()

        self.autostart_action = QAction("开机自启动", self)
        self.autostart_action.setCheckable(True)
        self.autostart_action.setChecked(self._autostart_enabled)
        self.autostart_action.triggered.connect(self._toggle_autostart)
        menu.addAction(self.autostart_action)

        menu.addSeparator()

        quit_action = QAction("退出", self)
        quit_action.triggered.connect(self._quit_app)
        menu.addAction(quit_action)

        self.setContextMenu(menu)

    def _on_activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            self._show_main()

    def _show_main(self):
        window = self.parent()
        if window:
            window.show()
            window.activateWindow()
            window.raise_()

    def _toggle_autostart(self, checked: bool):
        self._autostart_enabled = checked
        set_autostart(checked)
        # Sync main window checkbox
        window = self.parent()
        if window and hasattr(window, "autostart_cb"):
            window.autostart_cb.blockSignals(True)
            window.autostart_cb.setChecked(checked)
            window.autostart_cb.blockSignals(False)

    def update_autostart_state(self, enabled: bool):
        self._autostart_enabled = enabled
        self.autostart_action.setChecked(enabled)

    def _quit_app(self):
        app = QApplication.instance()
        if app:
            app.quit()
