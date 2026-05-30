"""File organizing engine — moves files to categorized folders."""

import os
import shutil
import logging

from .rules import RuleManager

logger = logging.getLogger(__name__)


class FileOrganizer:
    """Applies rules to sort files into subdirectories."""

    def __init__(self, base_dir: str, rule_manager: RuleManager):
        self.base_dir = base_dir
        self.rule_manager = rule_manager

    def organize(self, filepath: str) -> tuple | None:
        """
        Move file to categorized folder based on rules.
        Returns (dest_path, target_dir, rule_name) or None.
        """
        if not os.path.exists(filepath):
            return None

        filename = os.path.basename(filepath)

        if os.path.isdir(filepath):
            return None

        # Only process files directly in the monitored base directory
        parent_dir = os.path.dirname(os.path.abspath(filepath))
        if parent_dir != os.path.abspath(self.base_dir):
            return None

        rule = self.rule_manager.find_rule(filename)
        if not rule:
            return None

        # Sanitize target folder name — prevent path traversal
        target = os.path.basename(rule.target) or rule.target

        target_dir = os.path.join(self.base_dir, target)
        try:
            os.makedirs(target_dir, exist_ok=True)
        except OSError as e:
            logger.error(f"Cannot create target directory {target_dir}: {e}")
            return None

        # Handle name conflicts
        dest_path = os.path.join(target_dir, filename)
        if os.path.exists(dest_path):
            name, ext = os.path.splitext(filename)
            counter = 1
            while os.path.exists(dest_path):
                dest_path = os.path.join(target_dir, f"{name} ({counter}){ext}")
                counter += 1

        try:
            shutil.move(filepath, dest_path)
            logger.info(f"Organized: {filename} -> {target}/")
            return (dest_path, target_dir, rule.name)
        except OSError as e:
            logger.error(f"Failed to move {filename}: {e}")
            return None
