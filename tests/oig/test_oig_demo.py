"""Keep the captions, chapter links and acceptance record in sync with the movie."""

from pathlib import Path
import json
import re
import shutil
import subprocess

import pytest
from fraud_buster.oig import demo


def test_packaged_demo():
    result = demo.verify()
    assert result == dict(chapters=11, cues=55, leads=11)
    if shutil.which("ffprobe"):
        info = json.loads(
            subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-of",
                    "json",
                    "-show_chapters",
                    "-show_streams",
                    str(demo.ROOT / "OIG-Deep-Dive.mp4"),
                ]
            )
        )
        streams = info["streams"]
        assert [s["codec_name"] for s in streams[:3]] == ["h264", "aac", "mov_text"]
        assert (
            max(float(s["duration"]) for s in streams[:3])
            - min(float(s["duration"]) for s in streams[:3])
            < 1
        )
        assert len(info["chapters"]) == result["chapters"]


@pytest.mark.parametrize(
    "text",
    [
        "no cues",
        "00:01:02.123 --> 00:01:02.000\nhello",
        "00:00:01.123 --> 00:00:03.456\na\n\n00:00:02.000 --> 00:00:04.000\nb",
    ],
)
def test_caption_drift(text):
    with pytest.raises(ValueError):
        demo.cues(text)


@pytest.mark.parametrize(
    "unsafe",
    [
        "user@example.test",
        "/Users/sample/work",
        "Bearer abc",
        "id 1234567890",
        "postgresql://host",
    ],
)
def test_reject_private_material(unsafe):
    with pytest.raises(ValueError):
        demo.check_text(unsafe)


def test_local_links():
    root = Path("docs/automation/demo/oig-deep-dive")
    for p in [
        *root.glob("*.md"),
        root.parent / "README.md",
        root.parents[1] / "oig.md",
        Path("README.md"),
    ]:
        for link in re.findall(r"\]\(([^)]+)\)", p.read_text()):
            if not link.startswith(("http", "#")) and (
                p.parent == root or "oig" in link.lower()
            ):
                assert (p.parent / link.split("#")[0]).exists(), link


@pytest.mark.parametrize(
    "failure", ["checksum", "chapters", "duration", "memory", "outreach"]
)
def test_delivery_guards(failure, monkeypatch, tmp_path):
    shutil.copytree(demo.ROOT, tmp_path / "demo")
    root = tmp_path / "demo"
    monkeypatch.setattr(demo, "ROOT", root)
    inventory = json.loads((root / "media.json").read_text())
    if failure == "checksum":
        inventory["files"]["Transcript.md"] = "0" * 64
    if failure == "duration":
        inventory["duration"] = 10.0
    if failure == "chapters":
        (root / "Transcript.md").write_text("No chapters")
    if failure in ("memory", "outreach"):
        data = json.loads((root / "receipt.json").read_text())
        if failure == "memory":
            data["peak_rss_bytes"] = "private"
        else:
            data["stable"]["external_requests"] = 1
        (root / "receipt.json").write_text(json.dumps(data))
    if failure != "checksum":
        inventory["files"] = {k: demo.digest(root / k) for k in inventory["files"]}
    (root / "media.json").write_text(json.dumps(inventory))
    with pytest.raises(ValueError):
        demo.verify()
