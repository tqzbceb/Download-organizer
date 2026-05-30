"""Main window — tab-based browser management + rule management UI."""

import os
import subprocess
import time

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QIcon, QPalette, QColor
from PyQt5.QtWidgets import (
    QWidget, QMainWindow, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QGroupBox, QFileDialog, QMessageBox, QCheckBox, QApplication,
    QStatusBar, QDesktopWidget, QSystemTrayIcon, QTabWidget,
)

from core.rules import Rule, RuleManager
from core.watcher import DownloadWatcher
from core.organizer import FileOrganizer
from core.api_server import ApiServer
from core.config import (
    load_config, save_config, set_autostart,
    BROWSER_DISPLAY_NAMES, APP_ICON,
)
from ui.rule_dialog import RuleDialog
from ui.tray import TrayIcon
from ui.browser_tab import BrowserTab


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("下载分类助手")
        if os.path.exists(APP_ICON):
            self.setWindowIcon(QIcon(APP_ICON))
        self.resize(780, 560)
        self._center_on_screen()

        # Core
        self.rule_manager = RuleManager()
        self.config = load_config()
        self.watchers: dict[str, DownloadWatcher] = {}
        self.watcher_running = False

        # Browser tabs (browser_id → BrowserTab)
        self.browser_tabs: dict[str, BrowserTab] = {}

        self.recent_files = []

        # HTTP API server for browser extension
        self.api_server = ApiServer()
        self.api_server.signals.download_complete.connect(self._on_api_download_complete)
        self.api_server.signals.rules_changed.connect(self._on_api_rules_changed)
        self.api_server.signals.browser_registered.connect(self._on_browser_registered)

        self._setup_ui()
        self._setup_tray()
        self._refresh_rule_table()
        self._refresh_browser_tabs()
        self._toggle_watcher(True)
        self._start_api_server()

    def _center_on_screen(self):
        rect = self.frameGeometry()
        center = QDesktopWidget().availableGeometry().center()
        rect.moveCenter(center)
        self.move(rect.topLeft())

    def _setup_ui(self):
        central = QWidget()
        central.setStyleSheet("background: #1a1a1a;")
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(12)

        # === Browser tabs ===
        browser_group = QGroupBox("浏览器管理")
        browser_group.setStyleSheet(self._groupbox_style())
        browser_layout = QVBoxLayout(browser_group)
        browser_layout.setContentsMargins(0, 8, 0, 8)

        self.browser_tab_widget = QTabWidget()
        self.browser_tab_widget.setStyleSheet("""
            QTabWidget::pane {
                background: #1e1e1e;
                border: 1px solid #333;
                border-radius: 0 0 6px 6px;
            }
            QTabBar::tab {
                background: #2b2b2b;
                color: #aaa;
                padding: 8px 18px;
                border: 1px solid #333;
                border-bottom: none;
                border-radius: 6px 6px 0 0;
                margin-right: 2px;
                font-size: 12px;
            }
            QTabBar::tab:selected {
                background: #1e1e1e;
                color: #fff;
                border-color: #4a9eff;
            }
            QTabBar::tab:hover:!selected {
                background: #333;
            }
        """)
        browser_layout.addWidget(self.browser_tab_widget)

        # Status bar row below tabs
        status_row = QHBoxLayout()
        status_row.setSpacing(12)

        self.browser_hint = QLabel("在浏览器中安装插件后，插件会自动注册到此列表")
        self.browser_hint.setStyleSheet("color: #888; font-size: 11px;")

        self.status_indicator = QLabel("●  监控中")
        self.status_indicator.setStyleSheet("color: #4caf50; font-size: 12px; font-weight: bold;")

        self.api_status_indicator = QLabel("●  API:9876")
        self.api_status_indicator.setStyleSheet("color: #4caf50; font-size: 12px;")
        self.api_status_indicator.setToolTip("浏览器扩展接口 http://127.0.0.1:9876")

        self.autostart_cb = QCheckBox("开机自启动")
        self.autostart_cb.setStyleSheet("color: #ccc; font-size: 12px;")
        self.autostart_cb.setToolTip("开机后自动在后台启动程序")
        self.autostart_cb.setChecked(self.config.get("autostart", False))
        self.autostart_cb.stateChanged.connect(self._toggle_autostart)

        self.clipboard_cb = QCheckBox("复制到剪贴板")
        self.clipboard_cb.setStyleSheet("color: #ccc; font-size: 12px;")
        self.clipboard_cb.setToolTip("下载完成后自动复制文件到剪贴板")
        self.clipboard_cb.setChecked(self.config.get("clipboard_copy", False))
        self.clipboard_cb.stateChanged.connect(self._toggle_clipboard)

        status_row.addWidget(self.browser_hint)
        status_row.addStretch()
        status_row.addWidget(self.status_indicator)
        status_row.addWidget(self.api_status_indicator)
        status_row.addWidget(self.clipboard_cb)
        status_row.addWidget(self.autostart_cb)
        browser_layout.addLayout(status_row)

        main_layout.addWidget(browser_group)

        # === Rules table ===
        table_group = QGroupBox("分类规则")
        table_group.setStyleSheet(self._groupbox_style())
        table_layout = QVBoxLayout(table_group)

        self.rule_table = QTableWidget()
        self.rule_table.setColumnCount(4)
        self.rule_table.setHorizontalHeaderLabels(["启用", "规则名称", "扩展名", "目标文件夹"])
        self.rule_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.rule_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.rule_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.rule_table.setColumnWidth(0, 50)
        self.rule_table.verticalHeader().setVisible(False)
        self.rule_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.rule_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.rule_table.setAlternatingRowColors(False)
        self.rule_table.setStyleSheet(self._table_style())
        self._fix_selection_colors(self.rule_table)
        table_layout.addWidget(self.rule_table)

        main_layout.addWidget(table_group, stretch=1)

        # === Button bar ===
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)

        self.add_btn = QPushButton("+ 添加规则")
        self.add_btn.setStyleSheet(self._btn_style("#4a9eff"))
        self.add_btn.clicked.connect(self._add_rule)

        self.edit_btn = QPushButton("编辑")
        self.edit_btn.setStyleSheet(self._btn_style("#555"))
        self.edit_btn.clicked.connect(self._edit_rule)

        self.delete_btn = QPushButton("删除")
        self.delete_btn.setStyleSheet(self._btn_style("#c0392b"))
        self.delete_btn.clicked.connect(self._delete_rule)

        self.move_up_btn = QPushButton("↑ 上移")
        self.move_up_btn.setStyleSheet(self._btn_style("#555"))
        self.move_up_btn.clicked.connect(self._move_up)

        self.move_down_btn = QPushButton("↓ 下移")
        self.move_down_btn.setStyleSheet(self._btn_style("#555"))
        self.move_down_btn.clicked.connect(self._move_down)

        btn_layout.addWidget(self.add_btn)
        btn_layout.addWidget(self.edit_btn)
        btn_layout.addWidget(self.delete_btn)
        btn_layout.addWidget(self.move_up_btn)
        btn_layout.addWidget(self.move_down_btn)
        btn_layout.addStretch()

        main_layout.addLayout(btn_layout)

        # === Status bar ===
        self.statusBar().setStyleSheet("""
            QStatusBar {
                background: #1a1a1a;
                color: #888;
                border-top: 1px solid #333;
                font-size: 11px;
            }
        """)
        self.statusBar().showMessage("就绪")

        # Dark theme
        self.setStyleSheet("""
            QMainWindow { background: #1a1a1a; }
            QLabel { color: #ccc; }
            QPushButton { color: #fff; }
            QGroupBox { color: #ccc; }
        """)

    @staticmethod
    def _fix_selection_colors(table: QTableWidget):
        p = table.palette()
        p.setColor(QPalette.Highlight, QColor("#4a9eff"))
        p.setColor(QPalette.HighlightedText, QColor("#ffffff"))
        p.setColor(QPalette.Inactive, QPalette.Highlight, QColor("#4a9eff"))
        p.setColor(QPalette.Inactive, QPalette.HighlightedText, QColor("#ffffff"))
        table.setPalette(p)

    def _groupbox_style(self) -> str:
        return """
            QGroupBox {
                color: #ccc;
                font-size: 13px;
                font-weight: bold;
                border: 1px solid #444;
                border-radius: 6px;
                margin-top: 12px;
                padding: 12px 8px 8px 8px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 12px;
                padding: 0 6px;
            }
        """

    def _table_style(self) -> str:
        return """
            QTableWidget {
                background: #1e1e1e;
                alternate-background-color: #252525;
                color: #ddd;
                border: 1px solid #333;
                border-radius: 4px;
                font-size: 12px;
                selection-background-color: #4a9eff;
                selection-color: #ffffff;
            }
            QTableWidget::item { padding: 4px 8px; }
            QHeaderView::section {
                background: #2b2b2b;
                color: #aaa;
                border: 1px solid #333;
                padding: 6px;
                font-size: 12px;
            }
        """

    def _btn_style(self, color: str) -> str:
        return f"""
            QPushButton {{
                background: {color};
                color: white;
                border: none;
                border-radius: 4px;
                padding: 8px 18px;
                font-size: 12px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background: {color}dd;
            }}
            QPushButton:pressed {{
                background: {color}aa;
            }}
        """

    def _setup_tray(self):
        self.tray = TrayIcon(self)
        self.tray.show()

    # ---- Browser tabs ----

    def _refresh_browser_tabs(self):
        """Sync browser tabs with config — add new, remove gone, update existing."""
        browsers = self.config.get("browsers", {})
        seen = set()

        for browser_id, entry in sorted(browsers.items()):
            seen.add(browser_id)
            display = BROWSER_DISPLAY_NAMES.get(browser_id, browser_id)

            if browser_id in self.browser_tabs:
                # Update existing tab
                self.browser_tabs[browser_id].update_entry(entry)
            else:
                # Create new tab
                tab = BrowserTab(
                    browser_id, entry, self.config,
                    on_dir_changed=self._on_browser_dir_changed,
                )
                idx = self.browser_tab_widget.addTab(tab, display)
                self.browser_tab_widget.setCurrentIndex(idx)
                self.browser_tabs[browser_id] = tab

        # Remove tabs for browsers no longer in config
        for bid in list(self.browser_tabs.keys()):
            if bid not in seen:
                self._remove_browser_tab(bid)

        # Show placeholder if no browsers
        if not self.browser_tabs:
            placeholder = QWidget()
            placeholder.setStyleSheet("background: #1e1e1e;")
            pl_layout = QVBoxLayout(placeholder)
            pl_layout.setAlignment(Qt.AlignCenter)
            hint = QLabel("等待浏览器插件连接...")
            hint.setStyleSheet("color: #888; font-size: 14px;")
            hint.setAlignment(Qt.AlignCenter)
            pl_layout.addWidget(hint)
            self.browser_tab_widget.addTab(placeholder, "无浏览器")
            self.browser_tab_widget.setCurrentIndex(0)

    def _remove_browser_tab(self, browser_id: str):
        if browser_id not in self.browser_tabs:
            return
        tab = self.browser_tabs.pop(browser_id)
        for i in range(self.browser_tab_widget.count()):
            if self.browser_tab_widget.widget(i) is tab:
                self.browser_tab_widget.removeTab(i)
                break

    def _sync_api_browser_dirs(self):
        """Push current browser dirs to the API request handler."""
        browser_dirs = {bid: e["download_dir"] for bid, e
                        in self.config.get("browsers", {}).items()
                        if e.get("download_dir")}
        if hasattr(self.api_server, '_server') and self.api_server._server:
            from core.api_server import ApiRequestHandler
            ApiRequestHandler.browser_dirs = browser_dirs

    def _on_browser_dir_changed(self, browser_id: str, new_dir: str):
        """Restart watcher with new directory."""
        self.config = load_config()
        self._stop_browser_watcher(browser_id)
        self._start_browser_watcher(browser_id, new_dir)
        self._update_status()
        self._sync_api_browser_dirs()

    # ---- Browser registration (from API) ----

    def _on_browser_registered(self, browser_id: str, entry: dict):
        display = BROWSER_DISPLAY_NAMES.get(browser_id, browser_id)
        self.statusBar().showMessage(f"扩展已连接: {display}")
        if entry.get("download_dir"):
            self._start_browser_watcher(browser_id, entry["download_dir"])
        self._update_status()
        self._sync_api_browser_dirs()

    # ---- Watchers ----

    def _start_browser_watcher(self, browser_id: str, download_dir: str):
        if browser_id in self.watchers:
            self.watchers[browser_id].stop()
        watcher = DownloadWatcher(
            download_dir,
            self.rule_manager,
            callback=self._on_download_complete,
        )
        watcher.start()
        self.watchers[browser_id] = watcher

    def _stop_browser_watcher(self, browser_id: str):
        if browser_id in self.watchers:
            self.watchers[browser_id].stop()
            del self.watchers[browser_id]

    def _toggle_watcher(self, start: bool):
        if start:
            for wid in list(self.watchers.keys()):
                self._stop_browser_watcher(wid)
            for browser_id, entry in self.config.get("browsers", {}).items():
                ddir = entry.get("download_dir", "")
                if ddir:
                    self._start_browser_watcher(browser_id, ddir)
            self.watcher_running = True
            self._update_status()
        else:
            for wid in list(self.watchers.keys()):
                self._stop_browser_watcher(wid)
            self.watcher_running = False
            self.status_indicator.setText("○  已停止")
            self.status_indicator.setStyleSheet("color: #ff5555; font-size: 12px; font-weight: bold;")
            self.statusBar().showMessage("监控已停止")

    def _update_status(self):
        count = len(self.watchers)
        if count > 0:
            self.status_indicator.setText(f"●  监控中 ({count}个浏览器)")
            self.status_indicator.setStyleSheet("color: #4caf50; font-size: 12px; font-weight: bold;")
        else:
            self.status_indicator.setText("○  已停止")
            self.status_indicator.setStyleSheet("color: #ff5555; font-size: 12px; font-weight: bold;")
            self.statusBar().showMessage("无启用的浏览器")

    # ---- API server ----

    def _start_api_server(self):
        try:
            browser_dirs = {bid: e["download_dir"] for bid, e
                            in self.config.get("browsers", {}).items()
                            if e.get("download_dir")}
            first_dir = next(iter(browser_dirs.values())) if browser_dirs else os.path.expanduser("~/Downloads")
            organizer = FileOrganizer(first_dir, self.rule_manager)
            self.api_server.start(organizer, self.rule_manager, first_dir, browser_dirs)
            self.api_status_indicator.setText("●  API:9876")
            self.api_status_indicator.setStyleSheet("color: #4caf50; font-size: 12px;")
        except OSError:
            self.api_status_indicator.setText("○  API:9876")
            self.api_status_indicator.setStyleSheet("color: #ff5555; font-size: 12px;")
            self.statusBar().showMessage("警告: HTTP API 启动失败（端口 9876 已被占用）")

    def _on_api_download_complete(self, filepath: str, target_dir: str, rule_name: str, metadata: dict):
        self.recent_files.append(filepath)
        if len(self.recent_files) > 100:
            self.recent_files = self.recent_files[-100:]
        browser = metadata.get("browser", "Browser")
        self.statusBar().showMessage(f"已分类: {os.path.basename(filepath)} → {rule_name} (来自 {browser})")
        self._copy_to_clipboard(filepath)

    def _on_api_rules_changed(self):
        self._refresh_rule_table()
        self.statusBar().showMessage("规则已从扩展同步")

    def _on_download_complete(self, filepath: str, target_dir: str, rule_name: str):
        self.recent_files.append(filepath)
        if len(self.recent_files) > 100:
            self.recent_files = self.recent_files[-100:]
        self.statusBar().showMessage(f"已分类: {os.path.basename(filepath)} → {rule_name}")
        self._copy_to_clipboard(filepath)

    # ---- Clipboard ----

    def _toggle_clipboard(self, state):
        self.config["clipboard_copy"] = bool(state)
        save_config(self.config)
        self.statusBar().showMessage(
            "已开启自动复制到剪贴板" if state else "已关闭自动复制到剪贴板")

    def _copy_to_clipboard(self, filepath: str):
        if not self.config.get("clipboard_copy", False):
            return
        try:
            import subprocess
            subprocess.run(
                ["powershell", "-Command",
                 f"Set-Clipboard -Path '{filepath}'"],
                capture_output=True, timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW
                if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
            )
            self.statusBar().showMessage(
                f"已复制到剪贴板: {os.path.basename(filepath)}")
        except Exception:
            pass

    # ---- Autostart ----

    def _toggle_autostart(self, state):
        enabled = bool(state)
        set_autostart(enabled)
        self.statusBar().showMessage("已开启开机自启动" if enabled else "已关闭开机自启动")
        if hasattr(self, "tray") and self.tray:
            self.tray.update_autostart_state(enabled)

    # ---- Rule table operations ----

    def _refresh_rule_table(self):
        self.rule_table.setRowCount(len(self.rule_manager.rules))
        for i, rule in enumerate(self.rule_manager.rules):
            cb = QCheckBox()
            cb.setChecked(rule.enabled)
            cb.stateChanged.connect(lambda state, idx=i: self._toggle_rule(idx, state))
            cb_container = QWidget()
            cb_layout = QHBoxLayout(cb_container)
            cb_layout.setAlignment(Qt.AlignCenter)
            cb_layout.setContentsMargins(0, 0, 0, 0)
            cb_layout.addWidget(cb)
            self.rule_table.setCellWidget(i, 0, cb_container)

            self.rule_table.setItem(i, 1, QTableWidgetItem(rule.name))
            self.rule_table.setItem(i, 2, QTableWidgetItem(rule.extension))
            self.rule_table.setItem(i, 3, QTableWidgetItem(rule.target))
        self.rule_table.resizeRowsToContents()

    def _toggle_rule(self, index: int, state):
        if 0 <= index < len(self.rule_manager.rules):
            self.rule_manager.rules[index].enabled = bool(state)
            self.rule_manager.save()

    def _add_rule(self):
        dialog = RuleDialog(self)
        if dialog.exec_():
            rule = dialog.get_rule()
            self.rule_manager.add(rule)
            self._refresh_rule_table()
            self.statusBar().showMessage(f"已添加规则: {rule.name}")

    def _edit_rule(self):
        row = self.rule_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "提示", "请先选择一条规则")
            return
        rule = self.rule_manager.rules[row]
        dialog = RuleDialog(self, rule)
        if dialog.exec_():
            new_rule = dialog.get_rule()
            self.rule_manager.update(row, new_rule)
            self._refresh_rule_table()
            self.statusBar().showMessage(f"已更新规则: {new_rule.name}")

    def _delete_rule(self):
        row = self.rule_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "提示", "请先选择一条规则")
            return
        rule = self.rule_manager.rules[row]
        reply = QMessageBox.question(
            self, "确认删除",
            f"确定要删除规则 \"{rule.name}\" 吗？",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            self.rule_manager.delete(row)
            self._refresh_rule_table()
            self.statusBar().showMessage(f"已删除规则: {rule.name}")

    def _move_up(self):
        row = self.rule_table.currentRow()
        if row > 0:
            self.rule_manager.move_up(row)
            self._refresh_rule_table()
            self.rule_table.setCurrentCell(row - 1, 0)

    def _move_down(self):
        row = self.rule_table.currentRow()
        if row >= 0 and row < len(self.rule_manager.rules) - 1:
            self.rule_manager.move_down(row)
            self._refresh_rule_table()
            self.rule_table.setCurrentCell(row + 1, 0)

    # ---- Window events ----

    def closeEvent(self, event):
        event.ignore()
        self.hide()
        self.tray.showMessage(
            "下载分类助手",
            "程序仍在后台运行，点击托盘图标打开主窗口",
            QSystemTrayIcon.Information,
            2000,
        )

    def bring_to_front(self):
        self.showNormal()
        self.activateWindow()
        self.raise_()

    def quit_app(self):
        self._toggle_watcher(False)
        self.api_server.stop()
        if self.tray:
            self.tray.hide()
        QApplication.instance().quit()
