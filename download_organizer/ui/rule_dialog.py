"""Dialog for adding/editing a classification rule."""

import os

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QMessageBox,
)

from core.rules import Rule


class RuleDialog(QDialog):
    def __init__(self, parent=None, rule: Rule = None):
        super().__init__(parent)
        self.rule = rule
        self._result = None
        self.setWindowTitle("添加规则" if rule is None else "编辑规则")
        self.setFixedSize(420, 280)
        self.setModal(True)

        self._setup_ui()
        if rule:
            self._populate(rule)

        self.setStyleSheet("""
            QDialog {
                background: #1e1e1e;
            }
            QLabel {
                color: #ccc;
                font-size: 12px;
            }
            QLineEdit {
                background: #2b2b2b;
                color: #ddd;
                border: 1px solid #444;
                border-radius: 4px;
                padding: 8px 10px;
                font-size: 13px;
            }
            QLineEdit:focus {
                border-color: #4a9eff;
            }
        """)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        name_label = QLabel("规则名称:")
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("例如: 视频")
        layout.addWidget(name_label)
        layout.addWidget(self.name_input)

        ext_label = QLabel("文件扩展名 (逗号分隔):")
        self.ext_input = QLineEdit()
        self.ext_input.setPlaceholderText("例如: mp4,mkv,avi,webm")
        layout.addWidget(ext_label)
        layout.addWidget(self.ext_input)

        folder_label = QLabel("目标文件夹名称:")
        self.folder_input = QLineEdit()
        self.folder_input.setPlaceholderText("例如: Video")
        layout.addWidget(folder_label)
        layout.addWidget(self.folder_input)

        layout.addStretch()

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        cancel_btn = QPushButton("取消")
        cancel_btn.setStyleSheet("""
            QPushButton {
                background: #444;
                color: #ccc;
                border: none;
                border-radius: 4px;
                padding: 8px 24px;
                font-size: 12px;
            }
            QPushButton:hover { background: #555; }
        """)
        cancel_btn.clicked.connect(self.reject)

        save_btn = QPushButton("保存")
        save_btn.setStyleSheet("""
            QPushButton {
                background: #4a9eff;
                color: white;
                border: none;
                border-radius: 4px;
                padding: 8px 24px;
                font-size: 12px;
                font-weight: bold;
            }
            QPushButton:hover { background: #3a8eef; }
        """)
        save_btn.clicked.connect(self._validate_and_accept)

        btn_layout.addWidget(cancel_btn)
        btn_layout.addWidget(save_btn)
        layout.addLayout(btn_layout)

    def _populate(self, rule: Rule):
        self.name_input.setText(rule.name)
        self.ext_input.setText(rule.extension)
        self.folder_input.setText(rule.target)

    def _validate_and_accept(self):
        name = self.name_input.text().strip()
        ext = self.ext_input.text().strip()
        folder = self.folder_input.text().strip()

        if not name:
            QMessageBox.warning(self, "提示", "请输入规则名称")
            return
        if not ext:
            QMessageBox.warning(self, "提示", "请输入文件扩展名")
            return
        if not folder:
            QMessageBox.warning(self, "提示", "请输入目标文件夹名称")
            return
        # Reject path traversal in folder name
        if os.path.basename(folder) != folder or folder in (".", ".."):
            QMessageBox.warning(self, "提示", "文件夹名称不能包含路径分隔符")
            return

        self._result = Rule(name=name, extension=ext, target=folder)
        self.accept()

    def get_rule(self) -> Rule:
        return self._result
