"""File system watcher that detects newly downloaded files."""

import os
import time
import logging
from pathlib import Path

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

from .organizer import FileOrganizer
from .rules import RuleManager

logger = logging.getLogger(__name__)


class DownloadHandler(FileSystemEventHandler):
    """Watches for new files and triggers organization."""

    STABILITY_WAIT = 2.0   # seconds to wait for file to stabilize
    STABILITY_CHECKS = 3   # number of size checks

    def __init__(self, download_dir: str, organizer: FileOrganizer, callback=None):
        self.download_dir = download_dir
        self.organizer = organizer
        self.callback = callback  # fn(src_path, target_path, rule_name)
        self._processing = set()  # avoid duplicate processing

    def on_created(self, event):
        if event.is_directory:
            return
        self._handle_file(event.src_path)

    def on_moved(self, event):
        """Handle the rename from .crdownload / .tmp to final name."""
        if event.is_directory:
            return
        dest = event.dest_path
        # Only process if the destination is in our download directory
        if not dest.startswith(self.download_dir):
            return
        # Skip temporary download extensions
        if any(dest.lower().endswith(ext) for ext in (".crdownload", ".tmp", ".part")):
            return
        self._handle_file(dest)

    def _handle_file(self, filepath: str):
        if filepath in self._processing:
            return

        # Skip if it's a temp file
        basename = os.path.basename(filepath)
        if basename.startswith(".") or basename.startswith("~"):
            return

        ext = os.path.splitext(filepath)[1].lower()
        if not ext or ext in (".crdownload", ".tmp", ".part", ".download"):
            return

        self._processing.add(filepath)
        try:
            # Wait for file to finish writing
            if self._wait_for_stable(filepath):
                result = self.organizer.organize(filepath)
                if result:
                    src, target_dir, rule_name = result
                    logger.info(f"Moved: {src} -> {target_dir}")
                    if self.callback:
                        self.callback(src, target_dir, rule_name)
        finally:
            self._processing.discard(filepath)

    def _wait_for_stable(self, filepath: str) -> bool:
        """Wait until file size stabilizes (download finished)."""
        try:
            prev_size = -1
            for i in range(self.STABILITY_CHECKS):
                if not os.path.exists(filepath):
                    return False
                cur_size = os.path.getsize(filepath)
                if cur_size == prev_size and cur_size > 0:
                    return True
                prev_size = cur_size
                time.sleep(self.STABILITY_WAIT)
            # After checks, if file still exists, assume it's done
            return os.path.exists(filepath)
        except OSError:
            return False


class DownloadWatcher:
    """Manages the watchdog observer for download directory."""

    def __init__(self, download_dir: str, rule_manager: RuleManager, callback=None):
        self.download_dir = download_dir
        self.observer = Observer()
        self.handler = DownloadHandler(
            download_dir=download_dir,
            organizer=FileOrganizer(download_dir, rule_manager),
            callback=callback,
        )
        self._running = False

    def start(self):
        os.makedirs(self.download_dir, exist_ok=True)
        self.observer.schedule(self.handler, self.download_dir, recursive=False)
        self.observer.start()
        self._running = True
        logger.info(f"Watching: {self.download_dir}")

    def stop(self):
        if self._running:
            self.observer.stop()
            self.observer.join()
            self._running = False
            logger.info("Watcher stopped.")

    @property
    def is_running(self) -> bool:
        return self._running
