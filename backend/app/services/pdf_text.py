"""PDF → text per page as lines (CODE.md §5.1)."""

from dataclasses import dataclass
from typing import Any

import pymupdf

MIN_TEXT_CHARS = 50  # below this the PDF is treated as scanned / no text layer


class PdfError(Exception):
    """The file is not a readable PDF."""


@dataclass
class PdfText:
    page_count: int
    pages: list[dict[str, Any]]  # [{"page": 1, "lines": ["...", ...]}]; line_no = index + 1
    text_extracted: bool

    def page_text(self, page: int) -> str | None:
        for p in self.pages:
            if p["page"] == page:
                return "\n".join(p["lines"])
        return None

    def full_text(self) -> str:
        return "\n".join("\n".join(p["lines"]) for p in self.pages)


def extract_text(data: bytes) -> PdfText:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except (pymupdf.FileDataError, pymupdf.EmptyFileError, RuntimeError) as exc:
        raise PdfError("This file could not be opened as a PDF.") from exc
    with doc:
        if doc.needs_pass:
            raise PdfError("This PDF is password-protected. Please upload a version without a password.")
        pages: list[dict[str, Any]] = []
        total_chars = 0
        for index, page in enumerate(doc, start=1):
            lines = [line.strip() for line in page.get_text("text").splitlines()]
            lines = [line for line in lines if line]
            total_chars += sum(len(line) for line in lines)
            pages.append({"page": index, "lines": lines})
        return PdfText(page_count=doc.page_count, pages=pages, text_extracted=total_chars >= MIN_TEXT_CHARS)
