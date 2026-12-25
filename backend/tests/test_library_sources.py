"""The source list and the web page cleaner. Offline: every request goes to a fake transport."""

import re

import httpx
import pytest

from app.config import get_settings
from app.library import connectors
from app.library.connectors import clean_html
from app.library.sources import SOURCES

PAGE = """<!DOCTYPE html><html><head><title>Cells | Site</title><style>p{}</style></head>
<body class="no-sidebars"><nav><p>Menu text here</p></nav>
<div class="usa-banner"><div><p>An official website<br>of the government</div></div>
<main id="page-body" class="no-sidebar">
<div class="breadcrumb"><a href="/">Home</a> &gt; Biology</div>
<h1>Cells</h1>
<h2>Note to Readers</h2><p>This page is retired.</p>
<h1>Cells</h1>
<figure><figcaption>A cell</figcaption></figure><p>Image courtesy of A. Photographer</p>
<p>A cell has a <a href="/m">membrane</a> &amp; a nucleus; 10<sup>13</sup> of them.</p>
<ul><li>Animal cells</li><li><a href="/x">Another page</a></li></ul>
<h2>Empty heading</h2>
<h2>Division</h2><h3>Mitosis</h3><p>One cell becomes two.</p>
<table><tr><td>layout</td></tr></table><script>var a = "<p>no</p>";</script>
<p>Last updated: 1 May</p>
<h2>Suggested Citation</h2><p>Cells. Cited %s.</p>
</main><footer><p>Contact us</p></footer></body></html>"""


def test_clean_html_keeps_the_prose_and_leaves_out_page_furniture():
    assert clean_html(PAGE % "25 December 2026").split("\n\n") == [
        "# Cells",
        "A cell has a membrane & a nucleus; 10^13 of them.",
        "- Animal cells",
        "## Division",
        "### Mitosis",
        "One cell becomes two.",
    ]


def test_the_text_of_a_page_does_not_change_with_the_day_it_is_fetched():
    assert clean_html(PAGE % "25 December 2026") == clean_html(PAGE % "26 December 2026")


def test_a_noise_section_ends_at_the_next_heading_of_its_level():
    out = clean_html("<h2>Exercises</h2><p>Do this.</p><h3>Hint</h3><p>Try.</p><h2>Summary</h2><p>Cells divide.</p>")
    assert out == "## Summary\n\nCells divide."


def test_a_long_paragraph_printed_twice_is_kept_once():
    text = "Chromosomes are thread-like structures located inside the nucleus of animal and plant cells."
    assert clean_html(f"<p>{text}</p><div><p>{text}</p></div>") == text


@pytest.fixture
def web(monkeypatch):
    """Records requests and sleeps instead of using the network."""
    seen: dict[str, list] = {"requests": [], "sleeps": []}
    real_client = httpx.AsyncClient

    def handler(request: httpx.Request) -> httpx.Response:
        seen["requests"].append(request)
        if request.url.host == "en.wikipedia.org":
            return httpx.Response(200, json={"query": {"pages": [{"extract": "Some text."}]}})
        return httpx.Response(200, text="<p>Some text.</p>")

    async def sleep(seconds):
        seen["sleeps"].append(seconds)

    monkeypatch.setattr(connectors.httpx, "AsyncClient",
                        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(connectors.asyncio, "sleep", sleep)
    monkeypatch.setattr(get_settings(), "library_contact", "owner@example.org")
    return seen


async def test_only_wikipedia_is_told_the_contact_address(web):
    for src in SOURCES:
        await connectors.fetch_source(src)
    assert len(web["requests"]) == len(SOURCES)
    for request in web["requests"]:
        told = "owner@example.org" in str(request.url) + str(request.headers)
        assert told == (request.url.host == "en.wikipedia.org"), request.url
        if not told:
            assert request.headers["user-agent"] == connectors.GENERIC_AGENT
            assert "studygpt" not in (str(request.url) + str(request.headers)).lower()


async def test_sites_that_ask_for_a_crawl_delay_get_it(web):
    waits = {}
    for host in ("history.state.gov", "www.archives.gov", "www.energy.gov"):
        await connectors.fetch_source(next(s for s in SOURCES if host in s.url))
        waits[host] = web["sleeps"][-1]
    assert waits == {"history.state.gov": 20.0, "www.archives.gov": 10.0, "www.energy.gov": 1.0}


async def test_a_page_without_text_is_an_error(monkeypatch, web):
    monkeypatch.setattr(connectors, "clean_html", lambda raw: "")
    with pytest.raises(connectors.FetchError, match="no text"):
        await connectors.fetch_source(next(s for s in SOURCES if s.kind == "html"))


def test_sources_are_unique_https_and_free_to_adapt_and_sell():
    assert len({s.slug for s in SOURCES}) == len({s.url for s in SOURCES}) == len(SOURCES)
    for s in SOURCES:
        assert re.fullmatch(r"[^\s/]+", s.slug) and len(s.slug) <= 120, s.slug  # column sizes in models.py
        assert len(s.license) <= 40 and len(s.attribution) <= 255 and len(s.title) <= 255, s.slug
        assert s.url.startswith("https://") and s.license_url.startswith("https://"), s.slug
        assert not re.search(r"\b(NC|ND)\b|non-?commercial|no-?deriv", s.license, re.I), s.slug
        assert not re.search(r"by-(nc|nd|sa-nc)", s.license_url), s.slug


def test_the_library_has_every_subject_without_wikipedia():
    count: dict[str, int] = {}
    for s in SOURCES:
        if s.kind != "wikipedia":
            count[s.subject] = count.get(s.subject, 0) + 1
    assert set(count) == {"Biology", "Physics", "Maths", "Chemistry", "History", "Economics", "Computing"}
    assert min(count.values()) >= 3 and count["Computing"] <= sum(count.values()) / 4
