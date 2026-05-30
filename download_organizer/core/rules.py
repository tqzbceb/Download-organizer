"""Rule data model and JSON persistence."""

import json
import os
import logging
from dataclasses import dataclass, asdict
from typing import List

logger = logging.getLogger(__name__)

DEFAULT_RULES_FILE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "rules.json"
)

DEFAULT_RULES = [
    {"name": "视频", "extension": "mp4,mkv,avi,webm,mov,flv,wmv", "target": "Video"},
    {"name": "音频", "extension": "mp3,wav,flac,aac,ogg,wma,m4a", "target": "Music"},
    {"name": "图片", "extension": "jpg,jpeg,png,gif,bmp,webp,svg,ico", "target": "Images"},
    {"name": "文档", "extension": "pdf,doc,docx,xls,xlsx,ppt,pptx,txt,csv", "target": "Documents"},
    {"name": "压缩包", "extension": "zip,rar,7z,tar,gz,bz2", "target": "Archives"},
    {"name": "程序", "extension": "exe,msi,appimage,dmg,deb,rpm", "target": "Programs"},
]


@dataclass
class Rule:
    name: str
    extension: str  # comma-separated, e.g. "mp4,mkv,avi"
    target: str     # target folder name
    enabled: bool = True

    def extensions(self) -> List[str]:
        return [e.strip().lower() for e in self.extension.split(",") if e.strip()]

    def matches(self, filename: str) -> bool:
        ext = os.path.splitext(filename)[1].lower().lstrip(".")
        return ext in self.extensions()


class RuleManager:
    def __init__(self, rules_file: str = None):
        self.rules_file = rules_file or DEFAULT_RULES_FILE
        self.rules: List[Rule] = []
        self.load()

    def load(self):
        if os.path.exists(self.rules_file):
            try:
                with open(self.rules_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self.rules = [Rule(**item) for item in data]
                return
            except (json.JSONDecodeError, TypeError, OSError) as e:
                logger.error(f"Failed to load rules.json: {e}, using defaults")
        self.rules = [Rule(**r) for r in DEFAULT_RULES]
        self.save()

    def save(self):
        try:
            tmp = self.rules_file + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump([asdict(r) for r in self.rules], f,
                          ensure_ascii=False, indent=2)
            os.replace(tmp, self.rules_file)  # atomic on Windows
        except OSError as e:
            logger.error(f"Failed to save rules: {e}")

    def add(self, rule: Rule):
        self.rules.append(rule)
        self.save()

    def update(self, index: int, rule: Rule):
        if 0 <= index < len(self.rules):
            self.rules[index] = rule
            self.save()

    def delete(self, index: int):
        if 0 <= index < len(self.rules):
            del self.rules[index]
            self.save()

    def move_up(self, index: int):
        if 0 < index < len(self.rules):
            self.rules[index], self.rules[index - 1] = self.rules[index - 1], self.rules[index]
            self.save()

    def move_down(self, index: int):
        if 0 <= index < len(self.rules) - 1:
            self.rules[index], self.rules[index + 1] = self.rules[index + 1], self.rules[index]
            self.save()

    def find_rule(self, filename: str) -> Rule | None:
        for rule in self.rules:
            if rule.enabled and rule.matches(filename):
                return rule
        return None
