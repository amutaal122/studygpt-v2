"""Fetch clean text for a library source. Network access lives here only, so tests can swap it out."""

import asyncio
import re
from html.parser import HTMLParser

import httpx

from app.config import get_settings
from app.library.sources import Source

NO_CONTACT = "Wikipedia needs a contact address: set STUDYGPT_LIBRARY_CONTACT (an email or a web page)"
_POLITE_DELAY_S = 1.0  # refresh runs one source at a time; this keeps us far below every source's limit
_CRAWL_DELAY_S = {"history.state.gov": 20.0, "www.archives.gov": 10.0}  # what their robots.txt asks for
GENERIC_AGENT = "open-study-library/1.0 (educational; open-licensed content only)"
MAX_BYTES = 1_500_000
_TIMEOUT = httpx.Timeout(20.0, connect=10.0)
WIKI_API = "https://en.wikipedia.org/w/api.php"

_FRONT_MATTER = re.compile(r"\A---\s*\n.*?\n---\s*\n", re.S)
_MACRO = re.compile(r"\{\{\s*[^}]*\}\}")
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_BLANKS = re.compile(r"\n{3,}")


class FetchError(Exception):
    pass


def user_agent(contact: str | None) -> str:
    """Wikimedia's robot policy (https://w.wiki/4wJS) wants automated clients to say who runs them."""
    who = " ".join((contact or "").split())
    return f"StudyGPT-Library/1.0 ({who or 'educational study app; open-licensed content only'})"


def clean_markdown(raw: str) -> str:
    """Drop front-matter, MDN macros ({{jsxref("x")}}), HTML comments; keep link text and headings."""
    text = _FRONT_MATTER.sub("", raw, count=1)
    text = _HTML_COMMENT.sub("", text)
    text = _MACRO.sub("", text)
    text = _LINK.sub(r"\1", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    return _BLANKS.sub("\n\n", text).strip()


_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
_FURNITURE = re.compile(r"breadcrumb|banner|caption|credit|headerlink|footnotes|\bshare\b|social|skip-?link|toolbar"
                        r"|(?<!no-)sidebar|\bcell_\w+", re.I)
_LINE_NOISE = re.compile(r"(?:image|photo|illustration|graphic) (?:courtesy|credit|by)\b.*|(?:page )?last (?:updated|modified|reviewed)\b.*"
                         r"|this was last updated\b.*|on this page|see also|solution|share on:?|questions & answers"
                         r"|scientific terms can be confusing\b.*", re.I)
_INVISIBLE = re.compile(r"[\u200b\ufeff\u25b8\u21a9\ufe0e]")  # zero-width characters, and the arrows that open or go back
# Sections that are about the page, not the subject. "Suggested Citation" carries today's date: kept, it would make
# the text differ on every fetch and the source would be embedded again each day.
_SECTION_NOISE = re.compile(r"suggested citation|note to readers|acknowledge?ments?|teach with this document\.?|related contents?|references|resources?(?: and related terms)?"
                            r"|(?:\d+(?:\.\d+)*\.? )?exercises?(?: \d+(?:\.\d+)*)?", re.I)


class _PageText(HTMLParser):
    """Collects headings, paragraphs and list items as markdown-like blocks, leaving out page furniture."""

    SKIP = {"title", "script", "style", "noscript", "template", "nav", "header", "footer", "aside", "form", "button",
            "select", "svg", "figure", "table", "iframe", "pre", "summary"}
    BLOCK = {"p", "li", "ul", "ol", "dl", "dt", "dd", "div", "section", "article", "main", "body", "blockquote",
             "h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[tuple[bool, str]] = []  # (inside <main>, text)
        self._skip: list[str] = []  # open tags, from the skipped element down
        self._main = self._link = self._linked = 0
        self._prefix, self._buf = "", ""

    def flush(self) -> None:
        text = " ".join(_INVISIBLE.sub("", self._buf).split())
        # a block that is nothing but a link is a menu entry, not prose
        if text and (self._prefix.startswith("#") or self._linked < len("".join(text.split()))):
            self.blocks.append((self._main > 0, self._prefix + text))
        self._buf, self._prefix, self._linked = "", "", 0

    def _is_furniture(self, tag: str, attrs) -> bool:
        a = dict(attrs)
        return (tag in self.SKIP or "hidden" in a or a.get("role") in {"navigation", "banner"}
                or (tag not in {"html", "body", "main", "article"}
                    and bool(_FURNITURE.search(f"{a.get('class') or ''} {a.get('id') or ''}"))))

    def handle_starttag(self, tag, attrs) -> None:
        if tag not in _VOID and (self._skip or self._is_furniture(tag, attrs)):
            self._skip.append(tag)
        if self._skip:
            return
        if tag in self.BLOCK:
            self.flush()
            if tag[0] == "h":
                self._prefix = "#" * int(tag[1]) + " "
            elif tag == "li":
                self._prefix = "- "
        if tag == "main":
            self._main += 1
        elif tag == "a":
            self._link += 1
        elif tag == "br":
            self._buf += " "
        elif tag == "sup":
            self._buf += "^"

    def handle_endtag(self, tag) -> None:
        if self._skip:
            if tag in self._skip:  # also closes anything left open inside it
                del self._skip[len(self._skip) - 1 - self._skip[::-1].index(tag):]
            return
        if tag in self.BLOCK:
            self.flush()
        if tag == "main":
            self._main = max(0, self._main - 1)
        elif tag == "a":
            self._link = max(0, self._link - 1)

    def handle_data(self, data) -> None:
        if not self._skip:
            self._buf += data
            if self._link:
                self._linked += len("".join(data.split()))


def _level(block: str) -> int:
    """1-6 for a heading, 0 for anything else."""
    m = re.match(r"(#{1,6}) ", block)
    return len(m.group(1)) if m else 0


def _tidy(blocks: list[str]) -> list[str]:
    """Drop noise lines, sections about the page itself, repeated text and headings with nothing under them."""
    kept: list[str] = []
    dropping = 0  # level of the noise section being left out
    for block in blocks:
        level = _level(block)
        if level and (not dropping or level <= dropping):
            dropping = level if _SECTION_NOISE.fullmatch(block.lstrip("# ").rstrip(" :")) else 0
        if dropping or _LINE_NOISE.fullmatch(block.lstrip("- ")) or (
                (level == 1 or len(block) > 80) and block in kept):  # some pages carry a phone and a desktop copy
            continue
        kept.append(block)
    out: list[str] = []
    for block in reversed(kept):
        level, below = _level(block), _level(out[-1]) if out else 1
        if level and (not out or 0 < below <= level):
            continue
        out.append(block)
    return out[::-1]


def clean_html(raw: str) -> str:
    """The readable text of a page: what is inside <main> when the page has one, otherwise the whole body."""
    page = _PageText()
    page.feed(raw)
    page.close()
    page.flush()
    main = [text for inside, text in page.blocks if inside]
    return "\n\n".join(_tidy(main or [text for _, text in page.blocks]))


def _capped(r: httpx.Response) -> bytes:
    if len(r.content) > MAX_BYTES:
        raise FetchError("source is larger than the size cap")
    return r.content


async def fetch_wikipedia(client: httpx.AsyncClient, src: Source) -> str:
    r = await client.get(WIKI_API, params={
        "action": "query", "prop": "extracts", "explaintext": 1, "exsectionformat": "wiki",
        "redirects": 1, "titles": src.fetch_ref, "format": "json", "formatversion": 2})
    r.raise_for_status()
    _capped(r)
    pages = r.json().get("query", {}).get("pages", [])
    text = (pages[0].get("extract") if pages else "") or ""
    if not text.strip():
        raise FetchError("no text returned for this page")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


async def fetch_markdown(client: httpx.AsyncClient, src: Source) -> str:
    r = await client.get(src.fetch_ref)
    r.raise_for_status()
    text = clean_markdown(_capped(r).decode("utf-8", errors="replace"))
    if not text:
        raise FetchError("no text found in this file")
    return text


async def fetch_html(client: httpx.AsyncClient, src: Source) -> str:
    r = await client.get(src.fetch_ref)
    r.raise_for_status()
    text = clean_html(_capped(r).decode("utf-8", errors="replace"))
    if not text:
        raise FetchError("no text found on this page")
    return text


async def fetch_source(src: Source) -> str:
    """Default fetcher used in production: returns the cleaned text of one source."""
    contact = get_settings().library_contact
    if src.kind == "wikipedia" and not (contact or "").strip():
        raise FetchError(NO_CONTACT)  # it would be refused: do not send the request at all
    host = "" if src.kind == "wikipedia" else httpx.URL(src.fetch_ref).host
    await asyncio.sleep(_CRAWL_DELAY_S.get(host, _POLITE_DELAY_S))
    # only Wikimedia asks who runs the client: nobody else is told the contact address or the product name
    agent = user_agent(contact) if src.kind == "wikipedia" else GENERIC_AGENT
    async with httpx.AsyncClient(headers={"User-Agent": agent}, timeout=_TIMEOUT, follow_redirects=True) as client:
        if src.kind == "wikipedia":
            return await fetch_wikipedia(client, src)
        if src.kind == "markdown":
            return await fetch_markdown(client, src)
        if src.kind == "html":
            return await fetch_html(client, src)
    raise FetchError(f"unknown source kind: {src.kind}")
