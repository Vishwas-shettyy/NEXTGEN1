"""The single LLM wrapper (RULES.md §3, §4). Provider: Google Gemini over REST (httpx, no SDK).

API reference used (Dec 2026): POST https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent
- body: systemInstruction{parts[{text}]}, contents[{role, parts[{text}]}], generationConfig{temperature, responseMimeType}
- response text: candidates[].content.parts[].text; an empty `candidates` means the prompt was blocked
  (see promptFeedback.blockReason).
The JSON schema is given in the prompt (CODE.md §5.2) and enforced here with Pydantic, not with a
provider-specific schema field.
NOTE: Gemini silently ignores `temperature` on Gemini 3.6 Flash and newer. The default model,
gemini-3.5-flash-lite, still honours temperature 0. Either way, verify.py is the real gate.
"""

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AiLog

log = logging.getLogger(__name__)

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
TIMEOUT_S = 60.0
MAX_ATTEMPTS = 2  # first try + one retry on invalid JSON / schema


@dataclass
class LlmJsonResult:
    data: dict[str, Any]  # parsed JSON object (schema-valid if `valid`, else the last parseable attempt)
    valid: bool  # passed the Pydantic schema as a whole
    log_id: int  # ai_logs row of the attempt that produced `data`


def _http_client() -> httpx.Client:
    """Factory so tests can swap in an httpx.MockTransport."""
    return httpx.Client(timeout=TIMEOUT_S)


def llm_available() -> bool:
    s = get_settings()
    return s.llm_provider.strip().lower() == "gemini" and bool(s.llm_api_key.strip())


def _model() -> str:
    return get_settings().llm_model.strip() or DEFAULT_GEMINI_MODEL


def _call_gemini(client: httpx.Client, system: str, user: str) -> str:
    s = get_settings()
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
    }
    resp = client.post(
        GEMINI_URL.format(model=_model()),
        headers={"x-goog-api-key": s.llm_api_key.strip()},
        json=body,
    )
    resp.raise_for_status()
    payload = resp.json()
    candidates = payload.get("candidates") or []
    if not candidates:
        reason = (payload.get("promptFeedback") or {}).get("blockReason", "no candidates")
        raise RuntimeError(f"Gemini returned no answer ({reason})")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts)
    if not text:
        raise RuntimeError(f"Gemini returned empty text (finishReason={candidates[0].get('finishReason')})")
    return text


def _parse_json_object(text: str) -> dict[str, Any] | None:
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def complete_json(
    system: str,
    user: str,
    schema: type[BaseModel],
    *,
    db: Session,
    document_id: int | None = None,
    client_factory: Callable[[], httpx.Client] | None = None,
) -> LlmJsonResult | None:
    """Ask the LLM for a JSON object matching `schema`.

    Returns None if no provider/key is configured or the API call fails (the app then falls back to
    manual entry; RULES.md §3 "Works without AI"). Retries once if the answer is not valid JSON or
    does not match the schema. Every attempt is written to ai_logs.
    """
    if not llm_available():
        return None
    factory = client_factory or _http_client
    prompt_for_log = f"SYSTEM:\n{system}\n\nUSER:\n{user}"
    last: LlmJsonResult | None = None

    with factory() as client:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                text = _call_gemini(client, system, user)
            except (httpx.HTTPError, RuntimeError, ValueError) as exc:
                # Never log the request URL/headers (they hold the key); the status + message is enough.
                detail = f"{type(exc).__name__}: {exc}"
                if isinstance(exc, httpx.HTTPStatusError):
                    detail = f"HTTP {exc.response.status_code}: {exc.response.text[:500]}"
                row = _log(db, document_id, prompt_for_log, f"ERROR {detail}", valid=False)
                log.warning("LLM call failed (ai_logs id=%s): %s", row.id, detail)
                return last  # an API failure is not retried; keep an earlier parseable attempt if any
            data = _parse_json_object(text)
            valid = False
            if data is not None:
                try:
                    schema.model_validate(data)
                    valid = True
                except ValidationError:
                    valid = False
            row = _log(db, document_id, prompt_for_log, text, valid=valid)
            if data is not None:
                last = LlmJsonResult(data=data, valid=valid, log_id=row.id)
            if valid:
                return last
            log.info("LLM answer invalid on attempt %s (ai_logs id=%s)", attempt, row.id)
    return last


def _log(db: Session, document_id: int | None, prompt: str, response: str, *, valid: bool) -> AiLog:
    row = AiLog(document_id=document_id, model=f"gemini:{_model()}", prompt=prompt, response=response, valid=valid)
    db.add(row)
    db.commit()
    return row
