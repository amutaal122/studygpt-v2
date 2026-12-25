"""The curated list of library sources. Only openly licensed text belongs here."""

from dataclasses import dataclass

WIKI_LICENSE = ("CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/", "Wikipedia contributors")
MDN_LICENSE = ("CC BY-SA 2.5", "https://creativecommons.org/licenses/by-sa/2.5/", "MDN contributors")
_MDN_RAW = "https://raw.githubusercontent.com/mdn/content/main/files/en-us/"
_MDN_PAGE = "https://developer.mozilla.org/en-US/docs/"


@dataclass(frozen=True)
class Source:
    slug: str
    kind: str  # wikipedia | markdown
    title: str
    subject: str
    url: str  # the human-readable page students are shown
    license: str
    license_url: str
    attribution: str
    fetch_ref: str  # wikipedia: the exact page title; markdown: the raw file URL


def _wiki(subject: str, page: str) -> Source:
    slug = "wiki-" + page.lower().replace(" ", "-").replace("'", "")
    return Source(slug, "wikipedia", page, subject, "https://en.wikipedia.org/wiki/" + page.replace(" ", "_"),
                  *WIKI_LICENSE, fetch_ref=page)


def _mdn(subject: str, title: str, path: str) -> Source:
    return Source("mdn-" + path.lower().replace("/", "-").replace("_", "-"), "markdown", title, subject,
                  _MDN_PAGE + path, *MDN_LICENSE, fetch_ref=f"{_MDN_RAW}{path.lower()}/index.md")


SOURCES: tuple[Source, ...] = (
    _wiki("Biology", "Photosynthesis"),
    _wiki("Biology", "Cellular respiration"),
    _wiki("Biology", "Mitosis"),
    _wiki("Biology", "DNA replication"),
    _wiki("Physics", "Newton's laws of motion"),
    _wiki("Physics", "Conservation of energy"),
    _wiki("Physics", "Electromagnetism"),
    _wiki("Maths", "Pythagorean theorem"),
    _wiki("Maths", "Derivative"),
    _wiki("Maths", "Probability"),
    _wiki("Chemistry", "Periodic table"),
    _wiki("Chemistry", "Chemical bond"),
    _wiki("Chemistry", "Acid–base reaction"),
    _wiki("History", "French Revolution"),
    _wiki("History", "Industrial Revolution"),
    _wiki("Economics", "Supply and demand"),
    _wiki("Economics", "Inflation"),
    _wiki("Computing", "Algorithm"),
    _mdn("Computing", "JavaScript Guide: Functions", "Web/JavaScript/Guide/Functions"),
    _mdn("Computing", "HTTP overview", "Web/HTTP/Overview"),
)
