"""Auto-detect browser download directories and manage app config."""

import os
import sys
import json
import time
import winreg

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CONFIG_FILE = os.path.join(_BASE_DIR, "config.json")
APP_ICON = os.path.join(_BASE_DIR, "app_icon.png")
APP_ICON_ICO = os.path.join(_BASE_DIR, "app_icon.ico")

AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_VALUE = "DownloadOrganizer"

# Browser ID → (LocalAppData subfolder, Chrome/Chromium profile folder name)
BROWSER_PREFS = {
    "edge":     ("Microsoft", "Edge"),
    "chrome":   ("Google", "Chrome"),
    "brave":    ("BraveSoftware", "Brave-Browser"),
    "chromium": ("Chromium", "Application"),
}

BROWSER_DISPLAY_NAMES = {
    "edge": "Edge",
    "chrome": "Chrome",
    "brave": "Brave",
    "chromium": "Chromium",
}


def detect_browser_dir(browser_id: str) -> str | None:
    """Detect download directory for a specific browser from its prefs file."""
    if browser_id not in BROWSER_PREFS:
        return None
    vendor, app = BROWSER_PREFS[browser_id]
    local_appdata = os.environ.get("LOCALAPPDATA", "")
    prefs_path = os.path.join(local_appdata, vendor, app, "User Data", "Default", "Preferences")
    try:
        with open(prefs_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        ddir = data.get("download", {}).get("default_directory")
        if ddir and os.path.isdir(ddir):
            return ddir
    except Exception:
        pass
    return None


def detect_all_browser_dirs() -> dict[str, str]:
    """Scan all known browsers and return {browser_id: download_dir}."""
    result = {}
    for browser_id in BROWSER_PREFS:
        d = detect_browser_dir(browser_id)
        if d:
            result[browser_id] = d
    return result


def detect_installed_browsers() -> list[str]:
    """Return browser IDs that are installed (Preferences file exists)."""
    local_appdata = os.environ.get("LOCALAPPDATA", "")
    installed = []
    for browser_id, (vendor, app) in BROWSER_PREFS.items():
        prefs = os.path.join(local_appdata, vendor, app, "User Data", "Default", "Preferences")
        if os.path.isfile(prefs):
            installed.append(browser_id)
    return installed


def sync_installed_browsers(cfg: dict):
    """Ensure every installed browser has a config entry with download_dir.

    Call at startup. Does NOT remove browsers — only adds or updates.
    """
    changed = False
    cfg.setdefault("browsers", {})
    for browser_id in detect_installed_browsers():
        ddir = detect_browser_dir(browser_id)
        if not ddir:
            continue
        existing = cfg["browsers"].get(browser_id, {})
        if not existing.get("download_dir"):
            cfg["browsers"][browser_id] = {
                "download_dir": ddir,
                "enabled": existing.get("enabled", True),
            }
            changed = True
        elif existing.get("download_dir") != ddir:
            # Download dir changed in browser settings — update
            cfg["browsers"][browser_id]["download_dir"] = ddir
            changed = True
    if changed:
        save_config(cfg)


def detect_download_dir() -> str:
    """Auto-detect any browser download directory, with fallback to ~/Downloads."""
    user = os.environ.get("USERPROFILE", os.path.expanduser("~"))
    # Try Chrome first, then Edge
    for bid in ("chrome", "edge"):
        d = detect_browser_dir(bid)
        if d:
            return d
    return os.path.join(user, "Downloads")


def load_config() -> dict:
    """Load config; auto-detect browser dirs on first run. Migrates old format."""
    cfg = {}
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception:
            cfg = {}

    # Migrate old single-dir format
    if "download_dir" in cfg:
        old_dir = cfg.pop("download_dir")
        cfg["browsers"] = {"edge": {"download_dir": old_dir, "enabled": True}}
        cfg["autostart"] = cfg.get("autostart", False)
        save_config(cfg)

    # Set defaults for missing keys
    cfg.setdefault("autostart", False)
    cfg.setdefault("browsers", {})

    # Ensure every browser entry has an enabled flag
    for entry in cfg["browsers"].values():
        entry.setdefault("enabled", True)

    # Auto-discover installed browsers at startup
    sync_installed_browsers(cfg)

    # Sync autostart
    if cfg["autostart"]:
        _register_autostart()
    else:
        _unregister_autostart()

    return cfg


def register_browser(browser_id: str) -> dict | None:
    """Register a browser identified by its extension.

    Called when an extension reports its browser identity via API.
    Auto-detects the download directory and adds the browser to config.
    Returns the browser entry (with download_dir) or None if detection failed.
    """
    if browser_id not in BROWSER_PREFS:
        return None
    ddir = detect_browser_dir(browser_id)
    if not ddir:
        return None
    cfg = load_config()
    cfg.setdefault("browsers", {})
    existing = cfg["browsers"].get(browser_id, {})
    cfg["browsers"][browser_id] = {
        "download_dir": ddir,
        "enabled": existing.get("enabled", True),
        "last_seen": time.time(),
    }
    save_config(cfg)
    return cfg["browsers"][browser_id]


def touch_browser(browser_id: str):
    """Update the last_seen timestamp for an already-registered browser."""
    cfg = load_config()
    if browser_id in cfg.get("browsers", {}):
        cfg["browsers"][browser_id]["last_seen"] = time.time()
        save_config(cfg)


def cleanup_stale_browsers(timeout_seconds: float = 180) -> list[str]:
    """Remove browsers that haven't reported in within the timeout.

    Returns list of browser_ids that were removed.
    """
    cfg = load_config()
    now = time.time()
    removed = []
    for bid in list(cfg.get("browsers", {}).keys()):
        entry = cfg["browsers"][bid]
        last_seen = entry.get("last_seen", 0)
        if now - last_seen > timeout_seconds:
            del cfg["browsers"][bid]
            removed.append(bid)
    if removed:
        save_config(cfg)
    return removed


def get_enabled_browser_dirs(cfg: dict) -> dict[str, str]:
    """Return {browser_id: download_dir} for enabled browsers only."""
    result = {}
    for bid, entry in cfg.get("browsers", {}).items():
        if entry.get("enabled", True) and entry.get("download_dir"):
            result[bid] = entry["download_dir"]
    return result


def save_config(cfg: dict):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def _get_pythonw_path() -> str:
    """Get pythonw.exe path (no-console Python) from current executable."""
    exe = sys.executable
    if exe.lower().endswith("pythonw.exe"):
        return exe
    base = os.path.dirname(exe)
    pythonw = os.path.join(base, "pythonw.exe")
    if os.path.isfile(pythonw):
        return pythonw
    return exe


def _get_main_py_path() -> str:
    """Get absolute path to main.py."""
    return os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "main.py",
    )


def _register_autostart():
    """Write the Run registry key for auto-start on login."""
    pythonw = _get_pythonw_path()
    main_py = _get_main_py_path()
    command = f'"{pythonw}" "{main_py}" --tray'
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_SET_VALUE)
        winreg.SetValueEx(key, AUTOSTART_VALUE, 0, winreg.REG_SZ, command)
        winreg.CloseKey(key)
    except OSError:
        pass


def _unregister_autostart():
    """Remove the Run registry key if it exists."""
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_SET_VALUE)
        winreg.DeleteValue(key, AUTOSTART_VALUE)
        winreg.CloseKey(key)
    except FileNotFoundError:
        pass
    except OSError:
        pass


def is_autostart_enabled() -> bool:
    """Check if the autostart registry key exists."""
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_READ)
        winreg.QueryValueEx(key, AUTOSTART_VALUE)
        winreg.CloseKey(key)
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return False


def set_autostart(enabled: bool):
    """Enable or disable auto-start on login."""
    cfg = load_config()
    cfg["autostart"] = enabled
    save_config(cfg)
    if enabled:
        _register_autostart()
    else:
        _unregister_autostart()
