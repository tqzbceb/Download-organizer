"""Single browser tab widget — download directory only."""

import os

from PyQt5.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton,
    QFileDialog, QLineEdit,
)

from core.config import save_config, BROWSER_DISPLAY_NAMES


class BrowserTab(QWidget):
    """One tab per browser — just download directory."""

    def __init__(self, browser_id: str, entry: dict, config: dict,
                 on_dir_changed=None):
        super().__init__()
        self.browser_id = browser_id
        self.entry = entry
        self.config = config
        self._on_dir_changed = on_dir_changed

        self.setStyleSheet("background: #1e1e1e;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 20, 16, 14)
        layout.setSpacing(12)

        # --- Download dir + browse ---
        dir_layout = QHBoxLayout()
        dir_layout.setSpacing(8)

        dir_label = QLabel("下载目录:")
        dir_label.setStyleSheet("color: #aaa; font-size: 12px;")
        dir_layout.addWidget(dir_label)

        self.dir_input = QLineEdit()
        self.dir_input.setText(entry.get("download_dir", ""))
        self.dir_input.setStyleSheet("""
            QLineEdit {
                background: #2b2b2b; color: #ddd; border: 1px solid #555;
                border-radius: 4px; padding: 6px 10px; font-size: 12px;
            }
            QLineEdit:focus { border-color: #4a9eff; }
        """)
        self.dir_input.textChanged.connect(self._on_dir_text_changed)
        dir_layout.addWidget(self.dir_input, stretch=1)

        browse_btn = QPushButton("浏览...")
        browse_btn.setStyleSheet("""
            QPushButton { background: #3c3c3c; color: #ccc; border: 1px solid #555;
              border-radius: 3px; padding: 6px 14px; font-size: 11px; }
            QPushButton:hover { background: #4a4a4a; }
        """)
        browse_btn.clicked.connect(self._browse_dir)
        dir_layout.addWidget(browse_btn)

        layout.addLayout(dir_layout)
        layout.addStretch()

    def update_entry(self, entry: dict):
        self.entry = entry
        self.dir_input.blockSignals(True)
        self.dir_input.setText(entry.get("download_dir", ""))
        self.dir_input.blockSignals(False)

    def _browse_dir(self):
        current = self.dir_input.text() or os.path.expanduser("~")
        directory = QFileDialog.getExistingDirectory(
            self, f"选择 {
                BROWSER_DISPLAY_NAMES.get(self.browser_id, self.browser_id)
            } 下载目录", current)
        if directory:
            self.dir_input.setText(directory)

    def _on_dir_text_changed(self, text: str):
        if text and text != self.entry.get("download_dir", ""):
            self.entry["download_dir"] = text
            self._save()
            if self._on_dir_changed:
                self._on_dir_changed(self.browser_id, text)

    def _save(self):
        save_config(self.config)
