"""Keep the short public-data walkthrough usable offline."""

import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

from fraud_buster.oig.demo import check_text, cues

ROOT = Path(__file__).resolve().parents[3]
DEMO = ROOT / "docs/demo"
VIDEO = DEMO / "Fraud-Buster.mp4"


def test_demo_captions_and_transcript():
    captions = (DEMO / "Fraud-Buster.vtt").read_text(encoding="utf-8")
    transcript = (DEMO / "Transcript.md").read_text(encoding="utf-8")
    check_text(captions)
    check_text(transcript)
    assert captions.startswith("WEBVTT\n")
    count, end = cues(captions)
    assert count == 83 and 299 <= end <= 300
    spoken = " ".join(
        line for line in captions.splitlines()[1:] if line and " --> " not in line
    )
    sections = re.split(r"^## .*\n", transcript, flags=re.MULTILINE)[1:]
    assert len(sections) == 15
    assert spoken == " ".join(part.strip() for part in sections)
    assert "docs/demo/Fraud-Buster.mp4" in (ROOT / "README.md").read_text()


def test_overview_movie_and_chapters():
    with VIDEO.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    assert checksum == (DEMO / "Fraud-Buster.mp4.sha256").read_text().split()[0]
    if not shutil.which("ffprobe"):
        return
    info = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-of", "json", "-show_chapters", "-show_streams", str(VIDEO)
    ]))
    streams = {s["codec_type"]: s for s in info["streams"]}
    assert streams["video"]["codec_name"] == "h264"
    assert (streams["video"]["width"], streams["video"]["height"]) == (1920, 1080)
    assert streams["audio"]["codec_name"] == "aac"
    assert streams["subtitle"]["tags"]["language"] == "eng"
    for kind in ("video", "audio", "subtitle"):
        assert abs(float(streams[kind]["duration"]) - 300) < 0.5
    transcript = (DEMO / "Transcript.md").read_text(encoding="utf-8")
    headings = re.findall(r"^## (.*)$", transcript, re.MULTILINE)
    assert len(info["chapters"]) == len(headings) == 15
    for chapter, heading in zip(info["chapters"], headings, strict=True):
        minute, second = divmod(int(float(chapter["start_time"])), 60)
        assert heading == f'{minute:02}:{second:02} · {chapter["tags"]["title"]}'
