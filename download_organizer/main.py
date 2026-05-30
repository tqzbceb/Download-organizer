#!/usr/bin/env python3
"""下载分类助手 — Desktop download organizer with Chrono-like notifications.

Monitors your Downloads folder, categorizes files by rules, and shows
a popup notification when downloads complete.
"""

import sys
import os
import logging
import socket
import threading
import ctypes

# Add project root to path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt5.QtWidgets import QApplication, QSystemTrayIcon
from PyQt5.QtCore import Qt, pyqtSignal, QObject
from PyQt5.QtGui import QIcon

from core.config import APP_ICON
from ui.main_window import MainWindow

# Dedicated port for single-instance lock (separate from API port 9876)
INSTANCE_PORT = 19876
INSTANCE_HOST = "127.0.0.1"


class _WakeupListener(QObject):
    """Qt-signal bridge: emits when a second instance wakes us up."""
    wakeup = pyqtSignal()


def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def main():
    setup_logging()

    # Tell Windows this process is "下载分类助手", not "python.exe"
    # Must be called BEFORE QApplication for notifications/taskbar to pick it up
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DownloadOrganizer")

    # ── Single-instance lock via TCP port binding (atomic at OS level) ──
    instance_sock = _acquire_instance_lock()
    if instance_sock is None:
        # Another instance is already running — tell it to show and exit
        logging.info("Another instance is already running. Exiting.")
        sys.exit(0)

    # Parse CLI args
    import argparse
    parser = argparse.ArgumentParser(description="下载分类助手")
    parser.add_argument("--tray", action="store_true", help="启动后最小化到系统托盘")
    args = parser.parse_args()

    # Enable high-DPI scaling
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    app = QApplication(sys.argv)
    app.setApplicationName("下载分类助手")
    app.setOrganizationName("DownloadOrganizer")
    if os.path.exists(APP_ICON):
        app.setWindowIcon(QIcon(APP_ICON))

    window = MainWindow()

    # Start wakeup listener thread — receives "show" from second-instance attempts
    wakeup_bridge = _WakeupListener()
    wakeup_bridge.wakeup.connect(window.bring_to_front)
    threading.Thread(
        target=_wakeup_listener,
        args=(instance_sock, wakeup_bridge),
        daemon=True,
    ).start()

    if args.tray:
        # Start minimized to tray — must show() first so Qt initializes the window
        # handle, otherwise showNormal() won't work later from the tray menu.
        window.show()
        window.hide()
        window.tray.showMessage(
            "下载分类助手",
            "程序已在后台运行，点击托盘图标打开主窗口",
            QSystemTrayIcon.Information,
            2000,
        )
    else:
        window.show()

    exit_code = app.exec_()
    sys.exit(exit_code)


def _acquire_instance_lock() -> socket.socket | None:
    """Try to bind the instance port. Returns socket on success, None if already taken."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    # SO_EXCLUSIVEADDRUSE prevents other processes from stealing the port
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        sock.bind((INSTANCE_HOST, INSTANCE_PORT))
        sock.listen(1)
        return sock
    except OSError:
        # Port is in use — another instance is running
        sock.close()
        # Wake up the existing instance
        try:
            wake_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            wake_sock.settimeout(1)
            wake_sock.connect((INSTANCE_HOST, INSTANCE_PORT))
            wake_sock.sendall(b"show")
            wake_sock.close()
        except OSError:
            pass
        return None


def _wakeup_listener(server_sock: socket.socket, bridge: _WakeupListener):
    """Background thread: accept wake-up connections from second instances."""
    while True:
        try:
            conn, _ = server_sock.accept()
            try:
                conn.recv(1024)
            except OSError:
                pass
            conn.close()
            bridge.wakeup.emit()
        except OSError:
            break


if __name__ == "__main__":
    main()
