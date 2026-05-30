"""Chrono-like notification popup for completed downloads."""

import os
import subprocess
import platform
import logging

from PyQt5.QtCore import Qt, QTimer, QPropertyAnimation, QRect, QEasingCurve, pyqtProperty, QSize
from PyQt5.QtGui import QFont, QIcon
from PyQt5.QtWidgets import (
    QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QApplication, QDesktopWidget, QSizePolicy, QStyle
)

logger = logging.getLogger(__name__)

# Icon paths — relative to project dir, with Qt fallback in _load_icon()
_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICON_OPEN_FILE = os.path.join(_BASE_DIR, "extension", "icons", "file-text (2).png")
ICON_OPEN_FOLDER = os.path.join(_BASE_DIR, "extension", "icons", "folder (1).png")


class NotificationPopup(QWidget):
    """Sliding popup notification à la Chrono Download Manager."""

    POPUP_WIDTH = 400
    POPUP_HEIGHT = 130
    MARGIN = 15
    DISPLAY_MS = 5000

    def __init__(self, filepath: str, target_dir: str, rule_name: str = ""):
        super().__init__(None)
        self.filepath = filepath
        self.target_dir = target_dir
        self.filename = os.path.basename(filepath)

        self._opacity = 1.0

        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(self.POPUP_WIDTH, self.POPUP_HEIGHT)

        self._setup_ui()
        self._position_bottom_right()

        # Slide-in animation
        self._slide_anim = QPropertyAnimation(self, b"geometry")
        self._slide_anim.setDuration(300)
        self._slide_anim.setEasingCurve(QEasingCurve.OutCubic)
        start_rect = QRect(
            self.desktop_rect.right() + 20,
            self._target_y,
            self.POPUP_WIDTH,
            self.POPUP_HEIGHT,
        )
        end_rect = QRect(
            self.desktop_rect.right() - self.POPUP_WIDTH - self.MARGIN,
            self._target_y,
            self.POPUP_WIDTH,
            self.POPUP_HEIGHT,
        )
        self._slide_anim.setStartValue(start_rect)
        self._slide_anim.setEndValue(end_rect)
        self._slide_anim.finished.connect(self._start_close_timer)

        # Fade-out animation
        self._fade_anim = QPropertyAnimation(self, b"opacity")
        self._fade_anim.setDuration(400)
        self._fade_anim.setStartValue(1.0)
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.finished.connect(self.close)

        self.show()
        self._slide_anim.start()

    def _setup_ui(self):
        # Composite font: Microsoft YaHei for CJK, Segoe UI for Latin/numbers
        font = QFont("Segoe UI", 10)
        font.setStyleHint(QFont.SansSerif)
        font_cjk = QFont("Microsoft YaHei", 10)
        font_cjk.setStyleHint(QFont.SansSerif)

        self.setStyleSheet("""
            NotificationPopup {
                background: transparent;
            }
            #container {
                background: #2b2b2b;
                border: 1px solid #444;
                border-radius: 8px;
            }
            #filename {
                color: #ffffff;
                font-size: 13px;
                font-weight: bold;
                font-family: "Segoe UI", "Microsoft YaHei", sans-serif;
            }
            #category {
                color: #8ab4f8;
                font-size: 11px;
                font-family: "Segoe UI", "Microsoft YaHei", sans-serif;
            }
            #done-label {
                color: #aaaaaa;
                font-size: 11px;
                font-family: "Segoe UI", "Microsoft YaHei", sans-serif;
            }
            QPushButton {
                background-color: #3c3c3c;
                color: #ffffff;
                border: 1px solid #555;
                border-radius: 4px;
                padding: 6px 14px;
                font-size: 12px;
                font-family: "Segoe UI", "Microsoft YaHei", sans-serif;
            }
            QPushButton:hover {
                background-color: #4a4a4a;
                border-color: #8ab4f8;
            }
            QPushButton:pressed {
                background-color: #555;
            }
        """)

        container = QWidget(self)
        container.setObjectName("container")
        container.setGeometry(0, 0, self.POPUP_WIDTH, self.POPUP_HEIGHT)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(4)

        # Filename (bold, elided)
        name_label = QLabel(self.filename)
        name_label.setObjectName("filename")
        name_label.setToolTip(self.filename)
        name_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        layout.addWidget(name_label)

        # Category tag
        cat_text = f"→ {self.target_dir}" if self.target_dir else ""
        cat_label = QLabel(cat_text)
        cat_label.setObjectName("category")
        layout.addWidget(cat_label)

        # "下载完成" label (replaces the old title + file size)
        done_label = QLabel("下载完成")
        done_label.setObjectName("done-label")
        layout.addWidget(done_label)

        layout.addStretch()

        # Buttons row with icons
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)
        btn_layout.addStretch()

        icon_size = QSize(18, 18)

        # Open file button
        open_btn = QPushButton(" 打开文件")
        file_icon = self._load_icon(ICON_OPEN_FILE, QStyle.SP_FileIcon)
        if file_icon is not None:
            open_btn.setIcon(file_icon)
            open_btn.setIconSize(icon_size)
        open_btn.clicked.connect(self._open_file)
        btn_layout.addWidget(open_btn)

        # Open folder button
        folder_btn = QPushButton(" 打开文件夹")
        folder_icon = self._load_icon(ICON_OPEN_FOLDER, QStyle.SP_DirOpenIcon)
        if folder_icon is not None:
            folder_btn.setIcon(folder_icon)
            folder_btn.setIconSize(icon_size)
        folder_btn.clicked.connect(self._open_folder)
        btn_layout.addWidget(folder_btn)

        layout.addLayout(btn_layout)

    @staticmethod
    def _load_icon(path: str, fallback_style_icon):
        """Load icon from file, with Qt built-in style icon as fallback."""
        if os.path.isfile(path):
            icon = QIcon(path)
            if not icon.isNull():
                return icon
            logger.debug(f"Icon file found but QIcon is null: {path}")
        else:
            logger.debug(f"Icon file not found: {path}")
        # Fallback to Qt built-in standard icon
        app = QApplication.instance()
        if app:
            pixmap = app.style().standardIcon(fallback_style_icon).pixmap(18, 18)
            if not pixmap.isNull():
                logger.debug(f"Using Qt built-in icon as fallback for {path}")
                return QIcon(pixmap)
        return None

    @property
    def desktop_rect(self):
        return QDesktopWidget().availableGeometry()

    @property
    def _target_y(self):
        return self.desktop_rect.bottom() - self.POPUP_HEIGHT - self.MARGIN

    def _position_bottom_right(self):
        x = self.desktop_rect.right() - self.POPUP_WIDTH - self.MARGIN
        y = self._target_y
        self.move(x, y)

    def _start_close_timer(self):
        QTimer.singleShot(self.DISPLAY_MS, self._start_fade)

    def _start_fade(self):
        self._fade_anim.start()

    def mousePressEvent(self, event):
        """Click anywhere fades faster."""
        self._start_fade()
        super().mousePressEvent(event)

    def _open_file(self):
        self._start_fade()
        try:
            if platform.system() == "Windows":
                os.startfile(self.filepath)
            elif platform.system() == "Darwin":
                subprocess.Popen(["open", self.filepath])
            else:
                subprocess.Popen(["xdg-open", self.filepath])
        except Exception as e:
            print(f"Failed to open file: {e}")

    def _open_folder(self):
        self._start_fade()
        try:
            if platform.system() == "Windows":
                subprocess.Popen(["explorer", "/select,", self.filepath])
            elif platform.system() == "Darwin":
                subprocess.Popen(["open", "-R", self.filepath])
            else:
                subprocess.Popen(["xdg-open", os.path.dirname(self.filepath)])
        except Exception as e:
            print(f"Failed to open folder: {e}")

    # ---- opacity property for fade animation ----
    def get_opacity(self):
        return self._opacity

    def set_opacity(self, val):
        self._opacity = val
        self.setWindowOpacity(val)

    opacity = pyqtProperty(float, get_opacity, set_opacity)
