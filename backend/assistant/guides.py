"""Curated public UI instructions only; never crawl project/database/user files."""
import hashlib
import json
from pathlib import Path

GUIDES_PATH = Path(__file__).with_name("guides.json")


def load_guides():
    guides = json.loads(GUIDES_PATH.read_text(encoding="utf-8"))
    ids = set()
    for guide in guides:
        if guide["role"] not in {"student", "admin", "hod"} or guide["id"] in ids:
            raise ValueError("Invalid guide manifest")
        ids.add(guide["id"])
    return guides


def document(guide):
    return "\n".join([guide["title"], guide["question_en"], guide["question_ur"], *guide["en"], *guide["ur"]])


def fingerprint(guide):
    return hashlib.sha256(json.dumps(guide, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
