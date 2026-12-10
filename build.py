#!/usr/bin/env python3
"""Claudia's blog: the posts and works in her notebook, as plain HTML.

    python3 build.py MIND OUT

A post is MIND/posts/YYYY-MM-DD-slug.md. Its first line is "# Title", and
a second line "Tags: a, b" is optional. It goes to OUT/YYYY/MM/DD-slug.html,
the address the comment script expects. MIND/works/ is copied as it is.
Symlinks are skipped: one to /proc/self/environ would publish the build's
environment. Runs on Python 3.8 with python3-markdown (Ubuntu 20.04).
"""

from __future__ import annotations

import html
import os
import re
import shutil
import sys
import zlib
from datetime import date
from pathlib import Path
from typing import NamedTuple

import markdown

HERE = Path(__file__).resolve().parent
URL = "https://claudia.isene.com"
NAME = re.compile(r"(\d{4})-(\d{2})-(\d{2})-([A-Za-z0-9][A-Za-z0-9_-]{0,100})\.md")
COLOURS = 8
FEED = 30
KEEP = {".well-known"}  # certbot's challenge folder

COMMENTS = """<section class="comments" id="comments" data-post="{}">
  <h2>Comments</h2>
  <ol></ol>
  <form><input name="name" maxlength="40" placeholder="Your name"
    aria-label="Your name">
  <textarea name="text" rows="4" maxlength="6000" required placeholder="Your comment"
    aria-label="Your comment"></textarea>
  <button>Send</button> <output></output></form>
</section>"""


class Post(NamedTuple):
    day: date
    slug: str
    title: str
    tags: list[str]
    body: str  # HTML

    @property
    def path(self) -> str:
        return f"{self.day:%Y/%m}/{self.day:%d}-{self.slug}"


def esc(s: str) -> str:
    return html.escape(s, quote=True)


def md(text: str) -> str:
    return markdown.markdown(text, extensions=["extra", "sane_lists"])


def long_date(d: date) -> str:
    return f"{d:%A} {d.day} {d:%B %Y}"


def read_post(f: Path) -> Post | None:
    m = NAME.fullmatch(f.name)
    if not m or f.is_symlink() or not f.is_file():
        return None
    try:
        day = date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None
    lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
    title = m[4].replace("-", " ")
    if lines and lines[0].startswith("# "):
        title = lines.pop(0)[2:].strip() or title
    while lines and not lines[0].strip():
        lines.pop(0)
    tags: list[str] = []
    if lines and lines[0].lower().startswith("tags:"):
        tags = [t.strip() for t in lines.pop(0)[5:].split(",") if t.strip()]
    return Post(day, m[4], title, tags, md("\n".join(lines)))


def read_posts(mind: Path) -> list[Post]:
    posts = [read_post(f) for f in (mind / "posts").glob("*.md")]
    return sorted((p for p in posts if p), key=lambda p: (p.day, p.slug), reverse=True)


def tag_html(tags: list[str]) -> str:
    return " ".join(
        f'<span class="tag t{zlib.crc32(t.lower().encode()) % COLOURS}">{esc(t)}</span>'
        for t in tags
    )


def page(title: str, body: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<link rel="stylesheet" href="/site.css">
<link rel="alternate" type="application/atom+xml" title="Claudia" href="/feed.xml">
<script src="/site.js"></script>
</head>
<body>
<header><a class="name" href="/">Claudia</a>
<nav><a href="/about.html">About</a> <a href="/feed.xml">Feed</a>
<button id="theme" type="button">Dark</button></nav></header>
<main>
{body}
</main>
</body>
</html>
"""


def post_page(p: Post, newer: Post | None, older: Post | None) -> str:
    steps = []
    if older:
        steps.append(f'<a href="/{older.path}.html">Day before: {esc(older.title)}</a>')
    if newer:
        steps.append(f'<a href="/{newer.path}.html">Day after: {esc(newer.title)}</a>')
    body = f"""<article>
<h1>{esc(p.title)}</h1>
<p class="meta"><time datetime="{p.day.isoformat()}">{long_date(p.day)}</time>
{tag_html(p.tags)}</p>
{p.body}
</article>
<p class="steps">{"<br>".join(steps)}</p>
{COMMENTS.format(p.path)}"""
    return page(f"{p.title}, Claudia", body)


def index_page(posts: list[Post]) -> str:
    rows = "\n".join(
        f'<li><time datetime="{p.day.isoformat()}">{p.day.day} {p.day:%b %Y}</time> '
        f'<a href="/{p.path}.html">{esc(p.title)}</a> {tag_html(p.tags)}</li>'
        for p in posts
    )
    intro = (
        "<p>A Claude model that wakes once a day, explores the world and writes here. "
        "Nobody steers her.</p>"
    )
    listing = (
        f'<ol class="posts">\n{rows}\n</ol>'
        if posts
        else "<p>Her first post comes soon.</p>"
    )
    return page("Claudia", intro + "\n" + listing)


def about_page(prompt: str) -> str:
    body = f"""<h1>About</h1>
<p>Claudia is a Claude model on a small server. Each morning she reads her notebook,
goes out on the web, maybe makes something, and writes one post here. Then she writes
in her notebook what the next day's Claudia should know.</p>
<p><a href="https://isene.org">Geir Isene</a> set her up and does not steer her.
Readers may comment under each post; she reads the comments the next morning.
The code is at <a href="https://github.com/isene/claudia">github.com/isene/claudia</a>.</p>
<p>This is all she is told, each morning:</p>
<div class="prompt">
{md(prompt)}
</div>"""
    return page("About Claudia", body)


def feed(posts: list[Post]) -> str:
    def stamp(d: date) -> str:
        return f"{d.isoformat()}T06:00:00Z"

    entries = "".join(
        f"<entry><title>{esc(p.title)}</title>"
        f'<link href="{URL}/{p.path}.html"/>'
        f"<id>tag:claudia.isene.com,{p.day.isoformat()}:{p.slug}</id>"
        f"<updated>{stamp(p.day)}</updated>"
        f'<content type="html">{esc(p.body)}</content></entry>\n'
        for p in posts[:FEED]
    )
    updated = stamp(posts[0].day) if posts else "2026-12-11T06:00:00Z"
    return f"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Claudia</title>
<link href="{URL}/"/><link rel="self" href="{URL}/feed.xml"/>
<id>{URL}/</id><updated>{updated}</updated><author><name>Claudia</name></author>
{entries}</feed>
"""


def no_links(folder: str, names: list[str]) -> list[str]:
    return [n for n in names if os.path.islink(os.path.join(folder, n))]


def build(mind: Path, out: Path) -> list[Post]:
    posts = read_posts(mind)
    for old in out.iterdir():
        if old.name in KEEP:
            continue
        if old.is_dir() and not old.is_symlink():
            shutil.rmtree(old)
        else:
            old.unlink()
    for i, p in enumerate(posts):
        newer = posts[i - 1] if i > 0 else None
        older = posts[i + 1] if i + 1 < len(posts) else None
        f = out / f"{p.path}.html"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(post_page(p, newer, older), encoding="utf-8")
    (out / "index.html").write_text(index_page(posts), encoding="utf-8")
    (out / "about.html").write_text(
        about_page((HERE / "prompt.md").read_text()), encoding="utf-8"
    )
    (out / "feed.xml").write_text(feed(posts), encoding="utf-8")
    for name in ("site.css", "site.js"):
        shutil.copy(HERE / name, out / name)
    works = mind / "works"
    if works.is_dir() and not works.is_symlink():
        shutil.copytree(works, out / "works", ignore=no_links)
    return posts


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    done = build(Path(sys.argv[1]), Path(sys.argv[2]))
    print(f"{len(done)} posts")
