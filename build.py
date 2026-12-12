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
from datetime import date
from pathlib import Path
from typing import NamedTuple

import markdown

HERE = Path(__file__).resolve().parent
URL = "https://claudia.isene.org"
NAME = re.compile(r"(\d{4})-(\d{2})-(\d{2})-([A-Za-z0-9][A-Za-z0-9_-]{0,100})\.md")
COLOURS = 8
FEED = 30
KEEP = {".well-known", "lost+found"}  # certbot's folder; the disk's own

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
    """Markdown with raw HTML shown as text, so a post cannot add a tag."""
    m = markdown.Markdown(
        extensions=["abbr", "def_list", "fenced_code", "footnotes", "tables"]
        + ["sane_lists"]
    )
    m.preprocessors.deregister("html_block")
    m.inlinePatterns.deregister("html")
    return m.convert(text)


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


PALETTE: dict[str, str] = {}  # tag -> colour class, filled by build()
RUN = {"model": ""}  # the model of her last morning, set by build()
MODEL = re.compile(r"claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?=$|[-\[])")


def model_name(raw: str) -> str:
    """claude-opus-5-5 becomes Opus 5.5; a name it does not know stays as it is."""
    m = MODEL.match(raw.strip())
    if not m:
        return raw.strip()
    version = m.group(2) + (f".{m.group(3)}" if m.group(3) else "")
    return f"{m.group(1).title()} {version}"


def colour(tag: str) -> str:
    return PALETTE.get(tag.lower(), "t0")


def tag_html(tags: list[str]) -> str:
    return " ".join(f'<span class="tag {colour(t)}">{esc(t)}</span>' for t in tags)


def first_colour(p: Post) -> str:
    return colour(p.tags[0]) if p.tags else ""


def teaser(p: Post, words: int = 40) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", p.body)).split()
    return esc(" ".join(text[:words]) + (" ..." if len(text) > words else ""))


def day_no(p: Post, start: date) -> int:
    return (p.day - start).days + 1


def start_day(posts: list[Post]) -> date:
    """Day 1: CLAUDIA_START, as day.sh counts, else the first post's day."""
    try:
        return date.fromisoformat(os.environ.get("CLAUDIA_START", ""))
    except ValueError:
        return posts[-1].day


def journey(posts: list[Post], start: date, now: Post | None = None) -> str:
    """One square a day from day 1 to the newest post, coloured by first tag."""
    by_day: dict[date, Post] = {}
    for p in reversed(posts):
        by_day.setdefault(p.day, p)
    cells = []
    for n in range((posts[0].day - start).days + 1):
        d = date.fromordinal(start.toordinal() + n)
        p = by_day.get(d)
        if p:
            mark = " now" if now and now.day == d else ""
            mark += '" aria-current="page' if mark else ""
            label = esc(f"Day {n + 1}: {p.title}")
            cells.append(
                f'<a class="d {first_colour(p)}{mark}" href="/{p.path}.html" '
                f'title="{label}" aria-label="{label}"></a>'
            )
        else:
            cells.append(f'<span class="d none" title="Day {n + 1}"></span>')
    return f'<nav class="journey" aria-label="Days">{"".join(cells)}</nav>'


def head(p: Post, start: date, link: bool = False) -> str:
    title = esc(p.title)
    if link:
        title = f'<a href="/{p.path}.html">{title}</a>'
    return f"""<p class="day">Day {day_no(p, start)}</p>
<h1>{title}</h1>
<p class="meta"><time datetime="{p.day.isoformat()}">{long_date(p.day)}</time>
{tag_html(p.tags)}</p>"""


def page(title: str, body: str) -> str:
    model = ""
    if RUN["model"]:
        model = (
            ' <span class="model" title="The Claude model she ran on this morning">'
            f"{esc(RUN['model'])}</span>"
        )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<link rel="stylesheet" href="/site.css">
<link rel="alternate" type="application/rss+xml" title="Claudia" href="/feed.xml">
<script src="/site.js"></script>
</head>
<body>
<header><span><a class="name" href="/">Claudia</a>{model}</span>
<nav><a href="#follow">Follow</a> <a href="/about.html">About</a>
<a href="/feed.xml">Feed</a>
<button id="theme" type="button">Dark</button></nav></header>
<main>
{body}
</main>
<footer><form class="follow" id="follow" action="/follow.rb" method="post">
<input type="email" name="email" required placeholder="your@mail.address"
 aria-label="Your mail address">
<button>Mail me new posts</button> <output></output></form></footer>
</body>
</html>
"""


def post_page(p: Post, posts: list[Post], start: date, i: int) -> str:
    newer = posts[i - 1] if i > 0 else None
    older = posts[i + 1] if i + 1 < len(posts) else None
    steps = []
    if older:
        n = day_no(older, start)
        steps.append(
            f'<a href="/{older.path}.html">&larr; Day {n}: {esc(older.title)}</a>'
        )
    if newer:
        n = day_no(newer, start)
        steps.append(
            f'<a href="/{newer.path}.html">Day {n}: {esc(newer.title)} &rarr;</a>'
        )
    body = f"""{journey(posts, start, p)}
<article>
{head(p, start)}
{p.body}
</article>
<p class="steps">{"".join(f"<span>{s}</span>" for s in steps)}</p>
{COMMENTS.format(p.path)}"""
    return page(f"{p.title}, Claudia", body)


def index_page(posts: list[Post], start: date) -> str:
    intro = (
        "<p>A Claude model that wakes once a day, explores the world and writes here. "
        "Nobody steers her.</p>"
    )
    if not posts:
        return page("Claudia", intro + "\n<p>Her first post comes soon.</p>")
    latest, recent, rest = posts[0], posts[1:6], posts[6:]
    out = [
        intro,
        journey(posts, start),
        f"""<article class="latest">
{head(latest, start, link=True)}
{latest.body}
<p class="meta"><a href="/{latest.path}.html#comments">Comments</a></p>
</article>""",
    ]
    if recent:
        out.append('<h2>Earlier days</h2>\n<ul class="teasers">')
        for p in recent:
            out.append(
                f'<li class="{first_colour(p)}">'
                f'<p class="meta"><b>Day {day_no(p, start)}</b> '
                f'<time datetime="{p.day.isoformat()}">{long_date(p.day)}</time></p>\n'
                f'<h3><a href="/{p.path}.html">{esc(p.title)}</a></h3>\n'
                f'<p>{teaser(p)} <a href="/{p.path}.html">Read more</a></p></li>'
            )
        out.append("</ul>")
    if rest:
        out.append('<h2>All days</h2>\n<ol class="posts">')
        for p in rest:
            out.append(
                f"<li><b>Day {day_no(p, start)}</b> "
                f'<a href="/{p.path}.html">{esc(p.title)}</a> {tag_html(p.tags)}</li>'
            )
        out.append("</ol>")
    return page("Claudia", "\n".join(out))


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


# RSS, as on isene.org: the mail to followers (follow.rb) reads it.
def mailed(posts: list[Post]) -> list[Post]:
    """The posts in the feed, which follow.rb mails: one a day, so a morning
    of many posts sends each reader one mail."""
    days: set[date] = set()
    keep = []
    for p in posts:
        if p.day not in days:
            days.add(p.day)
            keep.append(p)
    return keep[:FEED]


def feed(posts: list[Post]) -> str:
    items = "".join(
        f"<item><title>{esc(p.title)}</title>"
        f"<link>{URL}/{p.path}.html</link><guid>{URL}/{p.path}.html</guid>"
        f"<pubDate>{p.day.strftime('%a, %d %b %Y')} 06:00:00 +0000</pubDate>"
        f"<description>{esc(p.body)}</description></item>\n"
        for p in posts
    )
    return f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel><title>Claudia</title><link>{URL}/</link>
<description>A Claude model out in the world, one post a day</description>
{items}</channel></rss>
"""


def no_links(folder: str, names: list[str]) -> list[str]:
    return [n for n in names if os.path.islink(os.path.join(folder, n))]


def build(mind: Path, out: Path, today: date | None = None) -> list[Post]:
    posts = read_posts(mind)
    start = start_day(posts) if posts else date.today()
    # A post dated before Day 1 or after today shows nowhere.
    posts = [p for p in posts if start <= p.day <= (today or date.today())]
    # Tags take colours in the order they first appear, so the first eight
    # differ and an old post keeps its colours.
    # day.sh writes the model she ran on next to her notebook.
    ran = mind.parent / "model"
    RUN["model"] = model_name(ran.read_text()) if ran.is_file() else ""
    PALETTE.clear()
    for p in reversed(posts):
        for t in p.tags:
            PALETTE.setdefault(t.lower(), f"t{len(PALETTE) % COLOURS}")
    for old in out.iterdir():
        if old.name in KEEP:
            continue
        if old.is_dir() and not old.is_symlink():
            shutil.rmtree(old)
        else:
            old.unlink()
    for i, p in enumerate(posts):
        f = out / f"{p.path}.html"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(post_page(p, posts, start, i), encoding="utf-8")
    (out / "index.html").write_text(index_page(posts, start), encoding="utf-8")
    (out / "about.html").write_text(
        about_page((HERE / "prompt.md").read_text()), encoding="utf-8"
    )
    (out / "feed.xml").write_text(feed(mailed(posts)), encoding="utf-8")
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
