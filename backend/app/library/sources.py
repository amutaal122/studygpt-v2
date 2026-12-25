"""The curated list of library sources. Only openly licensed text belongs here."""

from dataclasses import dataclass

WIKI_LICENSE = ("CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/", "Wikipedia contributors")
MDN_LICENSE = ("CC BY-SA 2.5", "https://creativecommons.org/licenses/by-sa/2.5/", "MDN contributors")
_CC0 = ("CC0 1.0", "https://creativecommons.org/publicdomain/zero/1.0/")
_US_GOV = "Public domain (US government work)"  # license_url is the agency's own statement of it
HISTORIAN_LICENSE = (*_CC0, "Office of the Historian, U.S. Department of State")
ARCHIVES_LICENSE = (*_CC0, "U.S. National Archives and Records Administration")
DOE_LICENSE = (_US_GOV, "https://www.energy.gov/web-policies", "U.S. Department of Energy, Office of Science")
GENOME_LICENSE = (_US_GOV, "https://www.genome.gov/about-nhgri/Policies-Guidance/Copyright",
                  "Courtesy: National Human Genome Research Institute")
SEER_LICENSE = (_US_GOV, "https://www.cancer.gov/policies/copyright-reuse",
                "SEER Training Modules, National Cancer Institute")
BLS_LICENSE = (_US_GOV, "https://www.bls.gov/opub/copyright-information.htm", "U.S. Bureau of Labor Statistics")
QUANTECON_LICENSE = ("CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/",
                     "Thomas J. Sargent and John Stachurski, QuantEcon")
IMS_LICENSE = ("CC BY-SA 3.0", "https://creativecommons.org/licenses/by-sa/3.0/",
               "Mine Çetinkaya-Rundel and Johanna Hardin, Introduction to Modern Statistics")
_MDN_RAW = "https://raw.githubusercontent.com/mdn/content/main/files/en-us/"
_MDN_PAGE = "https://developer.mozilla.org/en-US/docs/"


@dataclass(frozen=True)
class Source:
    slug: str
    kind: str  # wikipedia | markdown | html
    title: str
    subject: str
    url: str  # the human-readable page students are shown
    license: str
    license_url: str
    attribution: str
    fetch_ref: str  # wikipedia: the exact page title; markdown: the raw file URL; html: the page itself


def _wiki(subject: str, page: str) -> Source:
    slug = "wiki-" + page.lower().replace(" ", "-").replace("'", "").replace("(", "").replace(")", "")
    return Source(slug, "wikipedia", page, subject, "https://en.wikipedia.org/wiki/" + page.replace(" ", "_"),
                  *WIKI_LICENSE, fetch_ref=page)


def _mdn(subject: str, title: str, path: str) -> Source:
    return Source("mdn-" + path.lower().replace("/", "-").replace("_", "-"), "markdown", title, subject,
                  _MDN_PAGE + path, *MDN_LICENSE, fetch_ref=f"{_MDN_RAW}{path.lower()}/index.md")


def _page(slug: str, subject: str, title: str, url: str, license: tuple[str, str, str]) -> Source:
    return Source(slug, "html", title, subject, url, *license, fetch_ref=url)


def _doe(subject: str, title: str, path: str) -> Source:
    return _page("doe-" + path, subject, title, "https://www.energy.gov/science/doe-explains" + path, DOE_LICENSE)


def _genome(title: str, path: str) -> Source:
    return _page("genome-" + path.lower(), "Biology", title,
                 f"https://www.genome.gov/about-genomics/fact-sheets/{path}-Fact-Sheet", GENOME_LICENSE)


def _seer(title: str, path: str) -> Source:
    return _page("seer-" + path.replace("/", "-").replace("_", "-"), "Biology", title,
                 f"https://training.seer.cancer.gov/anatomy/{path}.html", SEER_LICENSE)


def _historian(title: str, path: str) -> Source:
    return _page("historian-" + path.replace("/", "-"), "History", title,
                 "https://history.state.gov/milestones/" + path, HISTORIAN_LICENSE)


def _archives(title: str, path: str) -> Source:
    return _page("archives-" + path, "History", title,
                 "https://www.archives.gov/milestone-documents/" + path, ARCHIVES_LICENSE)


def _quantecon(subject: str, title: str, page: str) -> Source:
    return _page("quantecon-" + page.replace("_", "-"), subject, title,
                 f"https://intro.quantecon.org/{page}.html", QUANTECON_LICENSE)


def _ims(title: str, page: str) -> Source:
    return _page("ims-" + page, "Maths", title, f"https://openintro-ims.netlify.app/{page}.html", IMS_LICENSE)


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
    _wiki("Biology", "Cell (biology)"),
    _wiki("Biology", "Natural selection"),
    _wiki("Biology", "Meiosis"),
    _wiki("Physics", "Ohm's law"),
    _wiki("Physics", "Laws of thermodynamics"),
    _wiki("Physics", "Kinematics"),
    _wiki("Maths", "Quadratic equation"),
    _wiki("Maths", "Integral"),
    _wiki("Maths", "Trigonometry"),
    _wiki("Chemistry", "Stoichiometry"),
    _wiki("Chemistry", "Redox"),
    _wiki("Chemistry", "Mole (unit)"),
    _wiki("History", "Partition of India"),
    _wiki("Economics", "Gross domestic product"),
    _wiki("Computing", "Data structure"),
    _wiki("Computing", "Operating system"),
    _mdn("Computing", "JavaScript Guide: Functions", "Web/JavaScript/Guide/Functions"),
    _mdn("Computing", "HTTP overview", "Web/HTTP/Guides/Overview"),
    _mdn("Computing", "JavaScript Guide: Loops and iteration", "Web/JavaScript/Guide/Loops_and_iteration"),
    _mdn("Computing", "JavaScript Guide: Working with objects", "Web/JavaScript/Guide/Working_with_objects"),
    _mdn("Computing", "JavaScript Guide: Closures", "Web/JavaScript/Guide/Closures"),
    _mdn("Computing", "JavaScript Guide: Control flow and error handling",
         "Web/JavaScript/Guide/Control_flow_and_error_handling"),
    _mdn("Computing", "A typical HTTP session", "Web/HTTP/Guides/Session"),
    _doe("Physics", "Gravity", "gravity"),
    _doe("Physics", "Relativity", "relativity"),
    _doe("Physics", "Quantum mechanics", "quantum-mechanics"),
    _doe("Physics", "The electromagnetic force", "the-electromagnetic-force"),
    _doe("Physics", "Photons", "photons"),
    _doe("Physics", "Nuclear fission", "nuclear-fission"),
    _doe("Physics", "Radioactivity", "radioactivity"),
    _doe("Chemistry", "Catalysts", "catalysts"),
    _doe("Chemistry", "Isotopes", "isotopes"),
    _doe("Chemistry", "Electrons", "electrons"),
    _doe("Chemistry", "Atomic nuclei", "nuclei"),
    _doe("Chemistry", "Batteries", "batteries"),
    _doe("Biology", "The carbon cycle", "the-carbon-cycle"),
    _genome("DNA", "Deoxyribonucleic-Acid"),
    _genome("Chromosomes", "Chromosomes"),
    _genome("Biological pathways", "Biological-Pathways"),
    _seer("Cell structure", "cells_tissues_membranes/cells/structure"),
    _seer("Cell function", "cells_tissues_membranes/cells/function"),
    _seer("Structure of the heart", "cardiovascular/heart/structure"),
    _seer("Nerve tissue", "nervous/tissue"),
    _quantecon("Maths", "Geometric series", "geom_series"),
    _quantecon("Maths", "Complex numbers and trigonometry", "complex_and_trig"),
    _quantecon("Maths", "Linear equations and matrix algebra", "linear_equations"),
    _ims("Statistics: Introduction to data", "data-hello"),
    _ims("Statistics: Sampling and study design", "data-design"),
    _ims("Statistics: Exploring numerical data", "explore-numerical"),
    _ims("Statistics: Linear regression with one predictor", "model-slr"),
    _quantecon("Economics", "Introduction to supply and demand", "intro_supply_demand"),
    _page("bls-cpi-questions", "Economics", "Consumer Price Index: questions and answers",
          "https://www.bls.gov/cpi/questions-and-answers.htm", BLS_LICENSE),
    _page("bls-measuring-unemployment", "Economics", "How the US government measures unemployment",
          "https://www.bls.gov/cps/cps_htgm.htm", BLS_LICENSE),
    _historian("The United States and the French Revolution", "1784-1800/french-rev"),
    _historian("The United States and the Haitian Revolution", "1784-1800/haitian-rev"),
    _historian("US entry into World War I", "1914-1920/wwi"),
    _historian("The League of Nations", "1914-1920/league"),
    _historian("The formation of the United Nations", "1937-1945/un"),
    _historian("The Cuban Missile Crisis", "1961-1968/cuban-missile-crisis"),
    _historian("The India-Pakistan War of 1965", "1961-1968/india-pakistan-war"),
    _archives("The Emancipation Proclamation", "emancipation-proclamation"),
    _archives("The US Bill of Rights", "bill-of-rights"),
)
