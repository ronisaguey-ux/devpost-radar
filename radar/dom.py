"""Minimal HTML extraction built on html.parser — no dependencies.

Devpost pages are large and mostly server-rendered.  We only need four things
from them: the title, the eligibility panel, the prize block, and the flattened
text of the rules page.  A tolerant, purpose-built parser is both smaller and
more predictable here than pulling in a full DOM library.
"""
from __future__ import annotations

import html
import re
from html.parser import HTMLParser

# Tags whose contents are never prose we want.
_DEAD = {"script", "style", "noscript", "svg", "template"}
# Tags that imply a line break when flattened to text.
_BLOCK = {
    "p", "div", "li", "tr", "br", "section", "article", "header", "footer",
    "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "table", "blockquote",
}


class _Flattener(HTMLParser):
    """Flatten a document to text, optionally capturing one element subtree."""

    def __init__(self, capture_id: str | None = None, capture_tag: str = "ul"):
        super().__init__(convert_charrefs=True)
        self._capture_id = capture_id
        self._capture_tag = capture_tag
        self._depth = 0
        self._capturing = False
        self._captured_depth = 0
        self.captured: list[str] = []
        self.chunks: list[str] = []
        self._dead = 0
        self.title: str | None = None
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in _DEAD:
            self._dead += 1
            return
        if self._dead:
            return
        if tag == "title":
            self._in_title = True
        if self._capturing:
            # track nesting so we know when the captured element closes
            self._depth += 1
        elif self._capture_id and tag == self._capture_tag:
            d = dict(attrs)
            if d.get("id") == self._capture_id:
                self._capturing = True
                self._captured_depth = 0
                self._depth = 0
        if tag in _BLOCK:
            self.chunks.append("\n")

    def handle_startendtag(self, tag, attrs):
        if tag in _BLOCK and not self._dead:
            self.chunks.append("\n")

    def handle_endtag(self, tag):
        if tag in _DEAD:
            self._dead = max(0, self._dead - 1)
            return
        if self._dead:
            return
        if tag == "title":
            self._in_title = False
        if self._capturing:
            if self._depth == 0:
                self._capturing = False
            else:
                self._depth -= 1
        if tag in _BLOCK:
            self.chunks.append("\n")

    def handle_data(self, data):
        if self._dead:
            return
        if self._in_title:
            self.title = (self.title or "") + data
        if self._capturing:
            self.captured.append(data)
        self.chunks.append(data)


def to_text(markup: str) -> str:
    """Flatten markup to normalised plain text."""
    p = _Flattener()
    p.feed(markup)
    return _normalise("".join(p.chunks))


def _normalise(raw: str) -> str:
    text = html.unescape(raw)
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()


def title_of(markup: str) -> str:
    p = _Flattener()
    p.feed(markup)
    t = (p.title or "").strip()
    # Devpost titles are "<Event name>: <tagline> - Devpost"
    t = re.sub(r"\s*[-|]\s*Devpost\s*$", "", t, flags=re.I)
    return t.split(":")[0].strip() if ":" in t else t


def element_by_id(markup: str, element_id: str, tag: str = "ul") -> str | None:
    """Return the inner text of the first <tag id="element_id"> subtree."""
    p = _Flattener(capture_id=element_id, capture_tag=tag)
    p.feed(markup)
    if not p.captured:
        return None
    return _normalise("".join(p.captured))


def list_items(markup: str, list_id: str) -> list[str]:
    """Extract the <li> items of the list carrying `list_id`."""
    start = re.search(
        r'<ul[^>]*id=["\']%s["\'][^>]*>' % re.escape(list_id), markup, re.I
    )
    if not start:
        return []
    # Walk forward balancing <ul>/</ul> so nested lists do not end us early.
    i = start.end()
    depth = 1
    for m in re.finditer(r"</?ul\b[^>]*>", markup[i:], re.I):
        depth += -1 if m.group(0).startswith("</") else 1
        if depth == 0:
            inner = markup[i : i + m.start()]
            break
    else:
        inner = markup[i : i + 8000]

    items: list[str] = []
    for m in re.finditer(r"<li\b[^>]*>(.*?)</li>", inner, re.S | re.I):
        text = _normalise(re.sub(r"<[^>]+>", " ", m.group(1)))
        if text:
            items.append(text)
    return items


def strip_tags(markup: str) -> str:
    return _normalise(re.sub(r"<[^>]+>", " ", markup))


CURRENCY_RE = re.compile(r"\$\s?([\d][\d,]*(?:\.\d+)?)")


def money_amounts(markup_or_text: str) -> list[float]:
    """Every dollar figure present, largest first, deduplicated."""
    values = set()
    for m in CURRENCY_RE.finditer(markup_or_text):
        try:
            values.add(float(m.group(1).replace(",", "")))
        except ValueError:
            continue
    return sorted(values, reverse=True)
