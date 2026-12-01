"""POST /uploads: PDF → text → LLM proposal → evidence verification → stored draft (CODE.md §5).
GET /documents/{id}/file: stream the stored PDF to its owner."""

import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user
from app.errors import ApiError
from app.models import AiLog, Document, User
from app.schemas import DocumentKind, UploadOut
from app.services.extract import allowed_material_ids, run_extraction
from app.services.pdf_text import PdfError, extract_text
from app.services.verify import empty_extraction, verify_extraction

router = APIRouter(tags=["uploads"])

MAX_UPLOAD_BYTES = 15 * 1024 * 1024
_CHUNK = 1024 * 1024
_BACKEND_DIR = Path(__file__).resolve().parents[2]

MSG_SCANNED = (
    "This PDF looks scanned, so we can't read it automatically. Please enter the values manually."
)
MSG_NO_AI = "We couldn't read the values automatically this time. Please enter them manually."
MSG_PARTIAL = "Please check the values below. Anything we couldn't find in the document is marked for you to enter."

_ROLE_FOR_KIND = {"supplier_sds": "supplier", "buyer_requirement": "buyer"}


def upload_dir() -> Path:
    path = Path(get_settings().upload_dir)
    if not path.is_absolute():
        path = _BACKEND_DIR / path
    path.mkdir(parents=True, exist_ok=True)
    return path


async def _read_limited(file: UploadFile) -> bytes:
    data = bytearray()
    while chunk := await file.read(_CHUNK):
        data.extend(chunk)
        if len(data) > MAX_UPLOAD_BYTES:
            raise ApiError(413, "file_too_large", "This PDF is larger than 15 MB. Please upload a smaller file.")
    return bytes(data)


# exclude_unset: a supplier upload doesn't return the buyer-only keys (and vice versa) as null.
# Explicit nulls inside a field ("value": null = "Not in document") are kept.
@router.post("/uploads", response_model=UploadOut, status_code=201, response_model_exclude_unset=True)
async def upload(
    file: Annotated[UploadFile, File()],
    kind: Annotated[DocumentKind, Form()],
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UploadOut:
    needed_role = _ROLE_FOR_KIND[kind]
    if user.role not in (needed_role, "both"):
        raise ApiError(403, "wrong_role", f"Only {needed_role} accounts can upload this kind of document.")

    filename = Path(file.filename or "document.pdf").name
    if file.content_type not in ("application/pdf", "application/x-pdf") and not filename.lower().endswith(".pdf"):
        raise ApiError(415, "not_a_pdf", "Please upload a PDF file.")
    data = await _read_limited(file)
    if not data.startswith(b"%PDF-"):
        raise ApiError(415, "not_a_pdf", "Please upload a PDF file.")
    try:
        pdf = extract_text(data)
    except PdfError as exc:
        raise ApiError(422, "unreadable_pdf", str(exc)) from None

    storage_path = upload_dir() / f"{uuid.uuid4()}.pdf"
    storage_path.write_bytes(data)

    doc = Document(
        user_id=user.id,
        kind=kind,
        filename=filename,
        storage_path=str(storage_path),
        page_count=pdf.page_count,
        text_extracted=pdf.text_extracted,
        raw_text=pdf.pages,
    )
    db.add(doc)
    db.commit()

    message: str | None
    extraction: dict[str, Any]
    if not pdf.text_extracted:
        extraction, message = empty_extraction(kind), MSG_SCANNED
    else:
        result = run_extraction(pdf, kind, db=db, document_id=doc.id)
        if result is None:
            extraction, message = empty_extraction(kind), MSG_NO_AI
        else:
            extraction = verify_extraction(result.data, pdf, kind, allowed_material_ids())
            message = MSG_PARTIAL if extraction["dropped_fields"] or _has_missing(extraction) else None
            log_row = db.get(AiLog, result.log_id)
            if log_row is not None:
                log_row.dropped_fields = extraction["dropped_fields"]

    doc.extraction = extraction
    db.commit()
    return UploadOut(
        document_id=doc.id,
        kind=kind,
        filename=filename,
        page_count=pdf.page_count,
        text_extracted=pdf.text_extracted,
        extraction=extraction,  # type: ignore[arg-type]  # validated into ExtractionOut by Pydantic
        message=message,
    )


def _has_missing(extraction: dict[str, Any]) -> bool:
    return any(
        isinstance(v, dict) and v.get("value") is None for k, v in extraction["fields"].items() if k != "material_id"
    )


@router.get("/documents/{document_id}/file")
def document_file(document_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> FileResponse:
    doc = db.get(Document, document_id)
    # Owner only for now. Phase 7 adds "matched counterparty" (CODE.md §8). 404 (not 403) so ids can't be probed.
    if doc is None or doc.user_id != user.id or not doc.storage_path or not Path(doc.storage_path).is_file():
        raise ApiError(404, "document_not_found", "We couldn't find that document.")
    return FileResponse(
        doc.storage_path,
        media_type="application/pdf",
        filename=doc.filename or "document.pdf",
        content_disposition_type="inline",
    )
