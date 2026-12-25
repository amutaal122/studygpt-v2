"""Fetch clean text for a library source. Network access lives here only, so tests can swap it out."""

import asyncio
import re

import httpx

from app.config import get_settings
from app.library.sources import Source

NO_CONTACT = "Wikipedia needs a contact address: set STUDYGPT_LIBRARY_CONTACT (an email or a web page)"
_POLITE_DELAY_S = 1.0  # refresh runs one source at a time; this keeps us far below every source's limit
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


async def fetch_source(src: Source) -> str:
    """Default fetcher used in production: returns the cleaned text of one source."""
    contact = get_settings().library_contact
    if src.kind == "wikipedia" and not (contact or "").strip():
        raise FetchError(NO_CONTACT)  # it would be refused: do not send the request at all
    await asyncio.sleep(_POLITE_DELAY_S)
    async with httpx.AsyncClient(headers={"User-Agent": user_agent(contact)}, timeout=_TIMEOUT, follow_redirects=True) as client:
        if src.kind == "wikipedia":
            return await fetch_wikipedia(client, src)
        if src.kind == "markdown":
            return await fetch_markdown(client, src)
    raise FetchError(f"unknown source kind: {src.kind}")
