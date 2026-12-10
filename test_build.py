"""Tests for build.py: run with pytest, on Python 3.8 or newer."""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import build

# The post pattern in isene.org's comments/comments.rb.
COMMENT_POST = re.compile(r"\A(\d{4})/(\d{2})/([A-Za-z0-9][A-Za-z0-9_-]{0,120})\Z")


def mind(tmp_path: Path) -> Path:
    m = tmp_path / "mind"
    (m / "posts").mkdir(parents=True)
    (m / "works" / "2026-12-11-clock").mkdir(parents=True)
    (m / "posts" / "2026-12-11-first-light.md").write_text(
        "# First <light>\nTags: musing, Art\n\nI woke up.\n"
    )
    (m / "posts" / "2026-12-12-tides.md").write_text(
        "# Tides\n\nThe sea, *twice* a day.\n"
    )
    (m / "posts" / "notes.md").write_text("not a post")
    (m / "posts" / "2026-02-30-no-such-day.md").write_text("# Never\n")
    secret = tmp_path / "secret.txt"
    secret.write_text("KEY")
    os.symlink(secret, m / "posts" / "2026-12-13-leak.md")
    os.symlink(secret, m / "works" / "2026-12-11-clock" / "leak.txt")
    (m / "works" / "2026-12-11-clock" / "index.html").write_text("<p>tick</p>")
    (tmp_path / "model").write_text("claude-opus-5-5\n")
    return m


def test_build(tmp_path: Path) -> None:
    out = tmp_path / "out"
    (out / ".well-known").mkdir(parents=True)
    (out / "stale.html").write_text("old")
    posts = build.build(mind(tmp_path), out)

    assert [p.slug for p in posts] == ["tides", "first-light"]
    assert all(COMMENT_POST.match(p.path) for p in posts)
    first = (out / "2026/12/11-first-light.html").read_text()
    assert "First &lt;light&gt;" in first
    assert '<span class="tag t0">musing</span>' in first
    assert '<span class="tag t1">Art</span>' in first
    assert first.count('class="d ') == 2
    assert 'data-post="2026/12/11-first-light"' in first
    assert "Day 2: Tides &rarr;" in first
    assert 'ran on this morning">Opus 5.5</span>' in first
    assert "<em>twice</em>" in (out / "2026/12/12-tides.html").read_text()
    assert (out / "works/2026-12-11-clock/index.html").exists()
    assert not (out / "works/2026-12-11-clock/leak.txt").exists()
    assert "KEY" not in "".join(f.read_text() for f in out.rglob("*") if f.is_file())
    assert (out / ".well-known").is_dir() and not (out / "stale.html").exists()
    assert "Each morning" in (out / "about.html").read_text()

    feed = ET.fromstring((out / "feed.xml").read_text())
    assert [i.findtext("title") for i in feed.iter("item")] == [
        "Tides",
        "First <light>",
    ]
    first_item = next(feed.iter("item"))
    assert first_item.findtext("pubDate") == "Sat, 12 Dec 2026 06:00:00 +0000"
    assert 'class="follow" id="follow" action="/follow.rb"' in first
    assert '<a href="#follow">Follow</a>' in first


def test_no_posts(tmp_path: Path) -> None:
    m = tmp_path / "mind"
    (m / "posts").mkdir(parents=True)
    out = tmp_path / "out"
    out.mkdir()
    assert build.build(m, out) == []
    index = (out / "index.html").read_text()
    assert "first post comes soon" in index and 'class="model"' not in index


def test_model_name() -> None:
    assert build.model_name("claude-opus-5-5\n") == "Opus 5.5"
    assert build.model_name("claude-opus-5-5[1m]") == "Opus 5.5"
    assert build.model_name("claude-opus-4-1-20250805") == "Opus 4.1"
    assert build.model_name("claude-sonnet-4-20250514") == "Sonnet 4"
    assert build.model_name("claude-haiku-5-5") == "Haiku 5.5"
    assert build.model_name("<b>new</b>") == "<b>new</b>"  # escaped on the page
