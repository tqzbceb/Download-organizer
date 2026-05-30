"""Windows 11 native Toast Notification with action buttons.

Uses WinRT directly from Python (no PowerShell subprocess).
Button clicks go through `dlmgr://` protocol -> toast_handler.py.
Icons generated at runtime with Pillow.
"""

import os
import sys
import subprocess
import tempfile
import urllib.parse
import logging

logger = logging.getLogger(__name__)

APP_ID = "DownloadOrganizer"
TEMP_DIR = os.path.join(tempfile.gettempdir(), "DownloadOrganizer")
from core.config import APP_ICON as _APP_ICON_FILE

PROTOCOL_NAME = "dlmgr"


def _generate_icons():
    """Generate 48x48 PNG icons. Returns {name: absolute_path}."""
    os.makedirs(TEMP_DIR, exist_ok=True)
    paths = {}

    from PIL import Image, ImageDraw

    for name in ("file", "folder", "app"):
        path = os.path.join(TEMP_DIR, f"{name}.png")
        if os.path.exists(path):
            os.remove(path)

        if name == "app" and os.path.isfile(_APP_ICON_FILE):
            img = Image.open(_APP_ICON_FILE).resize((48, 48), Image.LANCZOS)
            if img.mode != "RGBA":
                img = img.convert("RGBA")
        else:
            img = Image.new("RGBA", (48, 48), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)

            if name == "file":
                d.rounded_rectangle([6, 3, 42, 45], radius=3, fill=(255, 255, 255, 240))
                d.polygon([(32, 3), (42, 13), (32, 13)], fill=(200, 200, 200, 200))
            elif name == "folder":
                d.rectangle([6, 16, 22, 22], fill=(255, 200, 60, 255))
                d.rectangle([6, 14, 42, 42], fill=(255, 180, 50, 255))
            elif name == "app":
                # Fallback geometric icon if app PNG not found
                d.ellipse([2, 2, 46, 46], fill=(0, 120, 215, 255))
                d.rectangle([20, 10, 28, 30], fill=(255, 255, 255, 255))
                d.polygon([(12, 25), (36, 25), (24, 38)], fill=(255, 255, 255, 255))

        img.save(path, "PNG")
        paths[name] = path

    return paths


def _register_protocol():
    """Register dlmgr:// URL protocol (HKCU, no admin)."""
    try:
        import win32api
        import win32con

        handler = os.path.join(os.path.dirname(os.path.abspath(__file__)), "toast_handler.py")
        py_exe = sys.executable.replace("pythonw.exe", "python.exe")
        if not os.path.exists(handler):
            return False

        key = win32api.RegCreateKey(win32con.HKEY_CURRENT_USER,
                                     f"Software\\Classes\\{PROTOCOL_NAME}")
        win32api.RegSetValueEx(key, "", 0, win32con.REG_SZ, f"URL:{PROTOCOL_NAME} Protocol")
        win32api.RegSetValueEx(key, "URL Protocol", 0, win32con.REG_SZ, "")
        win32api.RegCloseKey(key)

        cmd_key = win32api.RegCreateKey(
            win32con.HKEY_CURRENT_USER,
            f"Software\\Classes\\{PROTOCOL_NAME}\\shell\\open\\command",
        )
        win32api.RegSetValueEx(cmd_key, "", 0, win32con.REG_SZ,
                                f'"{py_exe}" "{handler}" "%1"')
        win32api.RegCloseKey(cmd_key)

        logger.info(f"Protocol {PROTOCOL_NAME} registered")
        return True
    except Exception as e:
        logger.warning(f"Protocol registration failed: {e}")
        return False


def _build_xml(filepath: str, browser_name: str, icons: dict) -> str:
    """Build toast XML with action buttons."""
    filename = os.path.basename(filepath)
    safe_name = filename.replace("&", "&amp;").replace("<", "&lt;") \
                        .replace(">", "&gt;").replace('"', "&quot;")
    safe_browser = browser_name.replace("&", "&amp;").replace("<", "&lt;") \
                                .replace(">", "&gt;")

    encoded = urllib.parse.quote(filepath)
    open_file_uri = f"{PROTOCOL_NAME}://openfile?path={encoded}"
    open_folder_uri = f"{PROTOCOL_NAME}://openfolder?path={encoded}"

    fi = icons["file"]
    fdi = icons["folder"]
    ai = icons["app"]

    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<toast>\n"
        "  <visual>\n"
        '    <binding template="ToastGeneric">\n'
        f'      <image placement="appLogoOverride" src="{ai}" hint-crop="circle"/>\n'
        f"      <text>{safe_name}</text>\n"
        "      <text>下载完成</text>\n"
        f"      <text>通过{safe_browser}</text>\n"
        "    </binding>\n"
        "  </visual>\n"
        "  <actions>\n"
        '    <action content="打开文件" activationType="protocol"'
        f' arguments="{open_file_uri}" imageUri="{fi}"/>\n'
        '    <action content="打开文件夹" activationType="protocol"'
        f' arguments="{open_folder_uri}" imageUri="{fdi}"/>\n'
        "  </actions>\n"
        "</toast>"
    )


_REGISTERED = False


def show_toast(filepath: str, browser_name: str = "Chrome"):
    """Show Windows Toast with two action buttons."""
    global _REGISTERED

    try:
        from winrt.windows.ui.notifications import (
            ToastNotificationManager,
            ToastNotification,
        )
        from winrt.windows.data.xml.dom import XmlDocument

        if not _REGISTERED:
            _register_protocol()
            _REGISTERED = True

        icons = _generate_icons()
        xml_str = _build_xml(filepath, browser_name, icons)

        xml = XmlDocument()
        xml.load_xml(xml_str)

        notifier = ToastNotificationManager.get_default() \
            .create_toast_notifier_with_id(APP_ID)

        toast = ToastNotification(xml)
        notifier.show(toast)

        logger.info(f"Toast shown: {os.path.basename(filepath)} via {browser_name}")
        return True

    except Exception as e:
        logger.error(f"Toast failed: {e}")
        return False
