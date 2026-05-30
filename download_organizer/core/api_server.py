"""HTTP API server for browser extension integration.

Runs a lightweight HTTP server on a background thread so the Chrome extension
can POST download-complete events directly to the desktop app.
"""

import os
import json
import re
import platform
import subprocess
import logging
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
from threading import Thread

from PyQt5.QtCore import QObject, pyqtSignal

from .organizer import FileOrganizer
from .rules import Rule, RuleManager
from .config import register_browser as config_register_browser, touch_browser

logger = logging.getLogger(__name__)

API_HOST = "127.0.0.1"
API_PORT = 9876


class ApiSignals(QObject):
    """Qt signals bridge from HTTP thread to Qt main thread."""
    download_complete = pyqtSignal(str, str, str, dict)  # filepath, target_dir, rule_name, metadata
    rules_changed = pyqtSignal()  # emitted when rules are mutated via API
    browser_registered = pyqtSignal(str, dict)  # browser_id, entry


class ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class ApiRequestHandler(BaseHTTPRequestHandler):
    """Handles API requests from the browser extension."""

    # Class-level references set by ApiServer.start()
    organizer: FileOrganizer = None
    rule_manager: RuleManager = None
    signals: ApiSignals = None
    download_dir: str = ""          # fallback (first enabled browser)
    browser_dirs: dict[str, str] = {}  # browser_id → download_dir

    # Simple path routing
    _ROUTES = {
        "GET": {
            "/api/health": "_handle_health",
            "/api/rules": "_handle_get_rules",
            "/api/browser-config": "_handle_browser_config",
        },
        "POST": {
            "/api/download-complete": "_handle_download_complete",
            "/api/show-in-folder": "_handle_show_in_folder",
            "/api/open-file": "_handle_open_file",
            "/api/register-browser": "_handle_register_browser",
            "/api/heartbeat": "_handle_heartbeat",
            "/api/rules": "_handle_add_rule",
        },
    }

    def _route(self, method: str, path: str) -> str | None:
        """Match path to handler, supporting /api/rules/<index> and /api/rules/<index>/move."""
        routes = self._ROUTES.get(method, {})
        if path in routes:
            return routes[path]
        # Pattern: /api/rules/<int>
        m = re.match(r"^/api/rules/(\d+)$", path)
        if m:
            self._route_index = int(m.group(1))
            if method == "GET":
                return "_handle_get_rule"
            if method == "PUT":
                return "_handle_update_rule"
            if method == "DELETE":
                return "_handle_delete_rule"
        # Pattern: /api/rules/<int>/move
        m = re.match(r"^/api/rules/(\d+)/move$", path)
        if m:
            self._route_index = int(m.group(1))
            if method == "POST":
                return "_handle_move_rule"
        return None

    def do_OPTIONS(self):
        if not self._request_origin_allowed():
            self._send_error(403, "forbidden_origin")
            return
        self._set_cors_headers()
        self.send_response(200)
        self.end_headers()

    def do_GET(self):
        if not self._request_origin_allowed():
            self._send_error(403, "forbidden_origin")
            return
        handler = self._route("GET", self.path)
        if handler:
            getattr(self, handler)()
        else:
            self._send_error(404, "not_found")

    def do_POST(self):
        if not self._request_origin_allowed():
            self._send_error(403, "forbidden_origin")
            return
        handler = self._route("POST", self.path)
        if handler:
            getattr(self, handler)()
        else:
            self._send_error(404, "not_found")

    def do_PUT(self):
        if not self._request_origin_allowed():
            self._send_error(403, "forbidden_origin")
            return
        handler = self._route("PUT", self.path)
        if handler:
            getattr(self, handler)()
        else:
            self._send_error(404, "not_found")

    def do_DELETE(self):
        if not self._request_origin_allowed():
            self._send_error(403, "forbidden_origin")
            return
        handler = self._route("DELETE", self.path)
        if handler:
            getattr(self, handler)()
        else:
            self._send_error(404, "not_found")

    # ---- Helpers ----

    def _read_body(self) -> dict | None:
        try:
            length = int(self.headers.get("Content-Length", 0))
            if length == 0:
                return None
            body = self.rfile.read(length)
            return json.loads(body)
        except (json.JSONDecodeError, ValueError):
            return None

    def _send_error(self, code: int, msg: str):
        self.send_response(code)
        self._send_json({"error": msg})

    @staticmethod
    def _is_allowed_origin(origin: str | None) -> bool:
        """Allow browser extensions and non-browser local clients only."""
        if not origin:
            return True
        return origin.startswith(("chrome-extension://", "moz-extension://"))

    def _request_origin_allowed(self) -> bool:
        return self._is_allowed_origin(self.headers.get("Origin"))

    # ---- Health ----

    def _handle_health(self):
        self.send_response(200)
        self._send_json({"status": "ok"})

    # ---- Rules CRUD ----

    def _handle_get_rules(self):
        rules = []
        for r in self.rule_manager.rules:
            rules.append({
                "name": r.name,
                "extension": r.extension,
                "target": r.target,
                "enabled": r.enabled,
            })
        self.send_response(200)
        self._send_json({"rules": rules})

    def _handle_get_rule(self):
        idx = self._route_index
        if idx < 0 or idx >= len(self.rule_manager.rules):
            self._send_error(404, "rule_not_found")
            return
        r = self.rule_manager.rules[idx]
        self.send_response(200)
        self._send_json({
            "name": r.name, "extension": r.extension,
            "target": r.target, "enabled": r.enabled,
        })

    def _handle_add_rule(self):
        data = self._read_body()
        if not data or not data.get("name") or not data.get("extension"):
            self._send_error(400, "missing_fields")
            return
        rule = Rule(
            name=data["name"],
            extension=data["extension"],
            target=data.get("target", data["name"]),
            enabled=data.get("enabled", True),
        )
        self.rule_manager.add(rule)
        self.signals.rules_changed.emit()
        self.send_response(200)
        self._send_json({"status": "ok", "index": len(self.rule_manager.rules) - 1})

    def _handle_update_rule(self):
        idx = self._route_index
        if idx < 0 or idx >= len(self.rule_manager.rules):
            self._send_error(404, "rule_not_found")
            return
        data = self._read_body()
        if not data:
            self._send_error(400, "invalid_body")
            return
        old = self.rule_manager.rules[idx]
        rule = Rule(
            name=data.get("name", old.name),
            extension=data.get("extension", old.extension),
            target=data.get("target", old.target),
            enabled=data.get("enabled", old.enabled),
        )
        self.rule_manager.update(idx, rule)
        self.signals.rules_changed.emit()
        self.send_response(200)
        self._send_json({"status": "ok"})

    def _handle_delete_rule(self):
        idx = self._route_index
        if idx < 0 or idx >= len(self.rule_manager.rules):
            self._send_error(404, "rule_not_found")
            return
        self.rule_manager.delete(idx)
        self.signals.rules_changed.emit()
        self.send_response(200)
        self._send_json({"status": "ok"})

    def _handle_move_rule(self):
        idx = self._route_index
        data = self._read_body()
        direction = (data or {}).get("direction", "down")
        if direction == "up":
            self.rule_manager.move_up(idx)
        else:
            self.rule_manager.move_down(idx)
        self.signals.rules_changed.emit()
        self.send_response(200)
        self._send_json({"status": "ok"})

    # ---- Download complete ----

    @classmethod
    def _resolve_path(cls, filename: str, browser: str | None = None) -> str:
        """Convert filename from extension to absolute path using per-browser dir."""
        if os.path.isabs(filename):
            return filename
        # Keep subdirectory (e.g. "Video/movie.mp4") but sanitize
        safe = filename.replace("\\", "/").lstrip("/")
        if ".." in safe:
            safe = os.path.basename(filename)
        if browser and browser in cls.browser_dirs:
            return os.path.normpath(os.path.join(cls.browser_dirs[browser], safe))
        if cls.download_dir:
            return os.path.normpath(os.path.join(cls.download_dir, safe))
        return filename

    def _handle_download_complete(self):
        try:
            data = self._read_body()
            if not data:
                self._send_error(400, "invalid_body")
                return

            filename = data.get("filename", "")
            if not filename:
                self._send_error(400, "missing_filename")
                return

            browser = data.get("browser", "")
            filepath = self._resolve_path(filename, browser)
            basename = os.path.basename(filepath)

            # Search per-browser dir first if browser is known, then all enabled dirs
            search_dirs = []
            if browser and browser in self.browser_dirs:
                search_dirs.append(self.browser_dirs[browser])
            search_dirs.extend(d for bid, d in self.browser_dirs.items()
                               if d not in search_dirs)
            if self.download_dir and self.download_dir not in search_dirs:
                search_dirs.append(self.download_dir)

            resolved = None
            found_dir = None
            for sdir in search_dirs:
                candidate = self._find_file(filepath, sdir)
                if candidate:
                    resolved = candidate
                    found_dir = sdir
                    break

            if resolved:
                target_dir = os.path.basename(os.path.dirname(resolved))
                rule = self.organizer.rule_manager.find_rule(basename)
                rule_name = rule.name if rule else target_dir

                if resolved == filepath and target_dir == os.path.basename(found_dir):
                    # File in root download dir — not yet organized, do it now
                    result = self.organizer.organize(filepath)
                    if result:
                        dest_path, td, rn = result
                        self.signals.download_complete.emit(dest_path, td, rn, data)
                        logger.info(f"API organized: {basename} -> {rn}")
                        self.send_response(200)
                        self._send_json({"status": "organized", "target": td, "rule": rn})
                        return

                # File already in a subfolder (extension routed or watcher did it)
                self.signals.download_complete.emit(resolved, target_dir, rule_name, data)
                logger.info(f"API notified: {basename} -> {target_dir}")
                self.send_response(200)
                self._send_json({"status": "ok", "target": target_dir, "rule": rule_name})
                return

            # File not found at all
            self.send_response(200)
            self._send_json({"status": "file_not_found", "path": filepath})
            logger.info(f"API download-complete: not found yet: {basename} at {filepath}")

        except json.JSONDecodeError:
            self._send_error(400, "invalid_json")
        except Exception as e:
            logger.error(f"API download-complete error: {e}")
            self._send_error(500, str(e))

    # ---- Register browser ----

    def _handle_register_browser(self):
        """Extension calls this on startup to register its browser identity.
        Desktop auto-detects the download directory for that browser."""
        try:
            data = self._read_body()
            if not data:
                self._send_error(400, "invalid_body")
                return
            browser = data.get("browser", "")
            if not browser:
                self._send_error(400, "missing_browser")
                return
            if browser not in self.browser_dirs:
                # New browser — auto-detect download dir and register
                entry = config_register_browser(browser)
                if entry:
                    self.browser_dirs[browser] = entry["download_dir"]
                    self.signals.browser_registered.emit(browser, entry)
                    self.send_response(200)
                    self._send_json({"status": "registered", "browser": browser,
                                     "download_dir": entry["download_dir"]})
                else:
                    self.send_response(200)
                    self._send_json({"status": "detection_failed", "browser": browser})
            else:
                # Already known — refresh heartbeat
                touch_browser(browser)
                self.send_response(200)
                self._send_json({"status": "already_registered", "browser": browser,
                                 "download_dir": self.browser_dirs[browser]})
        except Exception as e:
            logger.error(f"API register-browser error: {e}")
            self._send_error(500, str(e))

    # ---- Browser config ----

    def _handle_browser_config(self):
        """Extension polls this to know which browsers are enabled."""
        cfg = {}
        for bid, ddir in self.browser_dirs.items():
            cfg[bid] = {"enabled": True, "download_dir": ddir}
        # Also include disabled browsers from the full config
        try:
            from .config import load_config
            full = load_config()
            for bid, entry in full.get("browsers", {}).items():
                if bid not in cfg and entry.get("download_dir"):
                    cfg[bid] = {
                        "enabled": entry.get("enabled", True),
                        "download_dir": entry["download_dir"],
                    }
        except Exception:
            pass
        self.send_response(200)
        self._send_json({"browsers": cfg})

    # ---- Heartbeat ----

    def _handle_heartbeat(self):
        """Extension pings this every 30s so desktop knows it's alive."""
        try:
            data = self._read_body()
            browser = (data or {}).get("browser", "")
            if browser:
                touch_browser(browser)
            self.send_response(200)
            self._send_json({"status": "ok"})
        except Exception as e:
            logger.error(f"API heartbeat error: {e}")
            self._send_error(500, str(e))

    # ---- Show in folder ----

    @staticmethod
    def _find_file(path: str, download_dir: str) -> str | None:
        """Resolve file path, searching subdirectories if needed."""
        if os.path.exists(path):
            return path
        # File may have been organized into a subfolder
        basename = os.path.basename(path)
        for root, dirs, files in os.walk(download_dir):
            if basename in files:
                return os.path.join(root, basename)
        return None

    @classmethod
    def _allowed_roots(cls) -> list[str]:
        roots = []
        for root in [cls.download_dir, *cls.browser_dirs.values()]:
            if root and root not in roots:
                roots.append(root)
        return roots

    @staticmethod
    def _is_path_inside(path: str, root: str) -> bool:
        try:
            abs_path = os.path.abspath(path)
            abs_root = os.path.abspath(root)
            return os.path.commonpath([abs_path, abs_root]) == abs_root
        except (OSError, ValueError):
            return False

    @classmethod
    def _resolve_allowed_file(cls, path: str) -> str | None:
        """Resolve a requested file only if it stays inside a download root."""
        if not path:
            return None

        roots = cls._allowed_roots()
        if not roots:
            return None

        if os.path.isabs(path):
            resolved = os.path.normpath(path)
            if os.path.exists(resolved) and any(cls._is_path_inside(resolved, root) for root in roots):
                return resolved
            return None

        safe = path.replace("\\", "/").lstrip("/")
        if ".." in safe.split("/"):
            safe = os.path.basename(path)

        for root in roots:
            candidate = cls._find_file(os.path.join(root, safe), root)
            if candidate and cls._is_path_inside(candidate, root):
                return candidate
        return None

    @staticmethod
    def _open_explorer_select(resolved: str):
        """Open Explorer with file selected, then FORCE to front."""
        import ctypes, time
        from ctypes import wintypes

        norm = os.path.normpath(resolved)
        subprocess.Popen(
            ["explorer", "/select,", norm],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

        time.sleep(0.5)
        user32 = ctypes.windll.user32

        # ── Nuclear option: disable foreground lock ──
        # Windows normally prevents background processes from stealing focus.
        # Temporarily setting lock timeout to 0 disables that restriction.
        SPI_GETFOREGROUNDLOCKTIMEOUT = 0x2000
        SPI_SETFOREGROUNDLOCKTIMEOUT = 0x2001
        orig = wintypes.DWORD()
        user32.SystemParametersInfoW(SPI_GETFOREGROUNDLOCKTIMEOUT, 0, ctypes.byref(orig), 0)
        user32.SystemParametersInfoW(SPI_SETFOREGROUNDLOCKTIMEOUT, 0, ctypes.c_void_p(0), 0)

        try:
            hwnd = user32.FindWindowW("CabinetWClass", None)
            if hwnd:
                user32.ShowWindow(hwnd, 9)          # SW_RESTORE
                user32.BringWindowToTop(hwnd)
                user32.SetForegroundWindow(hwnd)
                user32.SetFocus(hwnd)
                user32.FlashWindow(hwnd, True)
        finally:
            # Restore original foreground lock timeout (default = 200000 ms)
            user32.SystemParametersInfoW(SPI_SETFOREGROUNDLOCKTIMEOUT, 0, orig, 0)

    def _handle_show_in_folder(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length)
            data = json.loads(body)
            path = data.get("path", "")
            resolved = self._resolve_allowed_file(path)

            if not resolved:
                self.send_response(400)
                self._send_json({"error": "invalid_path", "path": path})
                return

            if platform.system() == "Windows":
                self._open_explorer_select(resolved)
            elif platform.system() == "Darwin":
                subprocess.Popen(["open", "-R", resolved])
            else:
                subprocess.Popen(["xdg-open", os.path.dirname(resolved)])

            self.send_response(200)
            self._send_json({"status": "ok"})
        except Exception as e:
            logger.error(f"API show-in-folder error: {e}")
            self.send_response(500)
            self._send_json({"error": str(e)})

    # ---- Open file ----

    def _handle_open_file(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length)
            data = json.loads(body)
            path = data.get("path", "")
            resolved = self._resolve_allowed_file(path)

            if not resolved:
                self.send_response(400)
                self._send_json({"error": "invalid_path", "path": path})
                return

            if platform.system() == "Windows":
                os.startfile(resolved)
            elif platform.system() == "Darwin":
                subprocess.Popen(["open", resolved])
            else:
                subprocess.Popen(["xdg-open", resolved])

            self.send_response(200)
            self._send_json({"status": "ok"})
        except Exception as e:
            logger.error(f"API open-file error: {e}")
            self.send_response(500)
            self._send_json({"error": str(e)})

    # ---- Helpers ----

    def _send_json(self, data: dict):
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self._set_cors_headers()
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def _set_cors_headers(self):
        origin = self.headers.get("Origin")
        if self._is_allowed_origin(origin) and origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def log_message(self, fmt, *args):
        logger.debug("HTTP %s - %s", self.command, fmt % args)


class ApiServer:
    """Manages the background HTTP server lifecycle."""

    def __init__(self, host: str = API_HOST, port: int = API_PORT):
        self.host = host
        self.port = port
        self.signals = ApiSignals()
        self._server: ThreadedHTTPServer | None = None
        self._thread: Thread | None = None

    def start(self, organizer: FileOrganizer, rule_manager: RuleManager,
              download_dir: str, browser_dirs: dict[str, str] | None = None):
        if self._server:
            logger.warning("API server already running")
            return

        try:
            self._server = ThreadedHTTPServer((self.host, self.port), ApiRequestHandler)
            # Inject dependencies into the handler CLASS (BaseHTTPRequestHandler
            # creates a fresh instance per request, so class attrs are the way)
            ApiRequestHandler.organizer = organizer
            ApiRequestHandler.rule_manager = rule_manager
            ApiRequestHandler.signals = self.signals
            ApiRequestHandler.download_dir = download_dir
            ApiRequestHandler.browser_dirs = browser_dirs or {}

            self._thread = Thread(target=self._server.serve_forever, daemon=True)
            self._thread.start()
            logger.info(f"HTTP API running on {self.host}:{self.port}")
        except OSError as e:
            self._server = None
            logger.error(f"Failed to start API server on {self.host}:{self.port}: {e}")
            raise

    def stop(self):
        if self._server:
            logger.info("Stopping HTTP API server...")
            self._server.shutdown()
            self._server.server_close()
            self._server = None
            self._thread = None
            logger.info("HTTP API server stopped.")

    @property
    def is_running(self) -> bool:
        return self._server is not None
