"""OCR for scanned PDF pages, via the Tesseract command-line program (no Python OCR dependency).

Tesseract must be installed on the machine (and in the Docker image) with the language packs wanted,
for example `tesseract-ocr tesseract-ocr-eng tesseract-ocr-urd tesseract-ocr-ara`. Without it, scanned
documents fail with a clear message instead of silently producing nothing.
"""

import logging
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

log = logging.getLogger("studygpt.ocr")
_LANGS = re.compile(r"^[A-Za-z0-9_]+(\+[A-Za-z0-9_]+)*$")  # tesseract codes like eng, urd, chi_sim; joined by +


class Ocr:
    """Reads the text of one rendered PDF page. Thread-safe: holds only settings and a cached language check."""

    def __init__(self, languages: str = "eng", dpi: int = 200, max_pages: int = 100, timeout_s: float = 90.0,
                 binary: str | None = None):
        if not _LANGS.fullmatch(languages):
            raise ValueError(f"Invalid OCR languages: {languages!r}")
        self.wanted = languages.split("+")
        self.dpi, self.max_pages, self.timeout_s = dpi, max_pages, timeout_s
        self._binary = binary or shutil.which("tesseract")
        self._langs: str | None = None
        self._checked = False

    def _installed(self) -> set[str]:
        out = subprocess.run([self._binary, "--list-langs"], capture_output=True, text=True, timeout=30)
        return {ln.strip() for ln in out.stdout.splitlines()[1:] if ln.strip()}  # first line is a header

    @property
    def languages(self) -> str | None:
        """The wanted languages that are actually installed, joined for tesseract; None when OCR cannot run."""
        if not self._checked:
            self._checked = True
            if self._binary:
                try:
                    have = self._installed()
                    use = [lang for lang in self.wanted if lang in have]
                    missing = [lang for lang in self.wanted if lang not in have]
                    if missing:
                        log.warning("ocr: language pack(s) not installed: %s", ", ".join(missing))
                    self._langs = "+".join(use) or None
                except (OSError, subprocess.SubprocessError):
                    log.exception("ocr: could not query tesseract")
            else:
                log.warning("ocr: tesseract is not installed; scanned documents cannot be read")
        return self._langs

    @property
    def available(self) -> bool:
        return self.languages is not None

    def read_page(self, page) -> str:
        """OCR one pymupdf page. Returns "" when nothing was recognised or tesseract failed on this page."""
        if not self.available:
            return ""
        png = page.get_pixmap(dpi=self.dpi).tobytes("png")
        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp) / "page.png"
            img.write_bytes(png)
            try:
                r = subprocess.run([self._binary, str(img), "stdout", "-l", self.languages, "--psm", "3"],
                                   capture_output=True, text=True, encoding="utf-8", timeout=self.timeout_s)
            except subprocess.TimeoutExpired:
                log.warning("ocr: page timed out after %ss", self.timeout_s)
                return ""
        if r.returncode != 0:
            log.warning("ocr: tesseract exited with %s", r.returncode)
            return ""
        return r.stdout.strip()
