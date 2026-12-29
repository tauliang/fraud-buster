"""Offline acceptance checks for the masked demo shipped in a source checkout."""

import json
import re
from pathlib import Path

from .release import digest


ROOT = Path(__file__).resolve().parents[3] / "docs/automation/demo/oig-deep-dive"


def check_text(value):
    markers = r"(?i)(?<![a-z0-9])\d{10}(?![a-z0-9])|/Users/|/private/|/home/|@|postgres(?:ql)?://|Bearer\s|eyJ[\w-]+\."
    if re.search(markers, value):
        raise ValueError("Review the public artifact for sensitive content")


def cues(value):
    def seconds(stamp):
        h, m, s = stamp.split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)

    previous = 0
    blocks = re.findall(r"(?m)^([\d:.]+) --> ([\d:.]+)\n([^\n]+)", value)
    if not blocks:
        raise ValueError("No captions")
    for start, end, _ in blocks:
        if not previous <= seconds(start) < seconds(end):
            raise ValueError("Captions overlap or run backwards")
        previous = seconds(end)
    return len(blocks), previous


def verify():
    inventory = json.loads((ROOT / "media.json").read_text())
    for name, fingerprint in inventory["files"].items():
        if (
            not re.fullmatch(r"[A-Za-z0-9.-]+", name)
            or digest(ROOT / name) != fingerprint
        ):
            raise ValueError("Demo file changed")
    for path in ROOT.iterdir():
        if path.suffix in {".md", ".json", ".vtt"}:
            value = path.read_text()
            if path.name == "receipt.json":
                # Peak resident memory in bytes can also have ten digits.
                receipt = json.loads(value)
                if type(receipt.pop("peak_rss_bytes")) is not int:
                    raise ValueError("Invalid resource measurement")
                value = json.dumps(receipt)
            check_text(value)
    total, end = cues((ROOT / "OIG-Deep-Dive.vtt").read_text())
    if abs(end - inventory["duration"]) > 1:
        raise ValueError("Caption duration differs")
    chapters = re.findall(
        r"\| (\d\d:\d\d:\d\d) \| ([^|]+) \|", (ROOT / "Chapters.md").read_text()
    )
    transcript = (ROOT / "Transcript.md").read_text()
    for stamp, chapter in chapters:
        if f"## {stamp} · {chapter}" not in transcript:
            raise ValueError("Chapter missing from transcript")
    record = json.loads((ROOT / "receipt.json").read_text())["stable"]
    if record["external_requests"] or record["open_reviews"] != record["unsent_drafts"]:
        raise ValueError("Unexpected historical case outcome")
    return dict(chapters=len(chapters), cues=total, leads=record["open_reviews"])


if __name__ == "__main__":
    print(json.dumps(verify()))
