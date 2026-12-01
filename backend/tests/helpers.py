"""Test helpers: synthetic PDFs and a mocked Gemini HTTP API. Not real company documents."""

import json
from collections.abc import Callable
from typing import Any

import httpx
import pymupdf

# A synthetic supplier test report (TEST FIXTURE: not a real document).
SUPPLIER_LINES_P1 = [
    "TEST FIXTURE - Certificate of Analysis",
    "Product: Boiler fly ash (Class F)",
    "Available quantity: 320 tonnes per month",
    "Ex-works price: Rs 1,200 per tonne",
    "Chemical composition",
    "SiO2: 58.0 %",
    "LOI: 4.2 %",
]
SUPPLIER_LINES_P2 = [
    "Moisture content: 0.8 %",
    "Hazard statement: H373 May cause damage to organs through prolonged exposure",
]


def make_pdf(pages: list[list[str]]) -> bytes:
    doc = pymupdf.open()
    for lines in pages:
        page = doc.new_page()
        y = 72.0
        for line in lines:
            page.insert_text((72, y), line, fontsize=11)
            y += 18
    data = doc.tobytes()
    doc.close()
    return data


def supplier_pdf() -> bytes:
    return make_pdf([SUPPLIER_LINES_P1, SUPPLIER_LINES_P2])


def scanned_pdf() -> bytes:
    """A PDF with an image only (no text layer), like a scan."""
    doc = pymupdf.open()
    page = doc.new_page()
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 50, 50), False)
    pix.clear_with(200)
    page.insert_image(pymupdf.Rect(72, 72, 272, 272), pixmap=pix)
    data = doc.tobytes()
    doc.close()
    return data


def gemini_response(payload: dict[str, Any] | str) -> dict[str, Any]:
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP"}]}


class FakeGemini:
    """httpx transport that answers generateContent with the queued texts, recording every request."""

    def __init__(self, *answers: dict[str, Any] | str, status: int = 200) -> None:
        self.answers = list(answers)
        self.status = status
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"code": self.status, "message": "boom"}})
        return httpx.Response(200, json=gemini_response(self.answers.pop(0)))

    def factory(self) -> Callable[[], httpx.Client]:
        return lambda: httpx.Client(transport=httpx.MockTransport(self.handler))

    def body(self, i: int = 0) -> dict[str, Any]:
        return json.loads(self.requests[i].content)
