"""The single wrapper around the LLM API. Every model call in JobPilot goes through here.

Provider: Google Gemini (free tier) via the ``google-genai`` SDK. To switch provider,
change only this file.

Never pass resume ``basics`` (name, email, phone, links) to these functions: free-tier
prompts may be used by Google to improve its products.
"""

import os
from functools import lru_cache
from typing import Any, Protocol, TypeVar

from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

DEFAULT_MODEL = "gemini-3.8-flash"
DEFAULT_FAST_MODEL = "gemini-3.5-flash-lite"

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """The LLM call failed or kept returning output that does not match the schema."""


class _Interactions(Protocol):
    def create(self, **kwargs: Any) -> Any: ...


class LLMClient(Protocol):
    """The part of ``google.genai.Client`` we use; tests pass a fake with this shape."""

    @property
    def interactions(self) -> _Interactions: ...


def model_name(*, fast: bool = False) -> str:
    load_dotenv()
    if fast:
        return os.environ.get("JOBPILOT_FAST_MODEL", DEFAULT_FAST_MODEL)
    return os.environ.get("JOBPILOT_MODEL", DEFAULT_MODEL)


@lru_cache(maxsize=1)
def _default_client() -> LLMClient:
    load_dotenv()
    if not os.environ.get("GEMINI_API_KEY"):
        raise LLMError("GEMINI_API_KEY is not set. Add it to .env (see .env.example).")
    from google import genai

    return genai.Client()


def complete_json(
    system: str,
    user: str,
    schema: type[T],
    *,
    fast: bool = False,
    client: LLMClient | None = None,
) -> T:
    """Ask the model for JSON matching ``schema`` and return it validated.

    Retries once if the reply is not valid JSON for the schema.
    ``fast=True`` uses the cheaper model (extraction); default is the main model.
    """
    client = client or _default_client()
    request = {
        "model": model_name(fast=fast),
        "system_instruction": system,
        "input": user,
        "response_format": {
            "type": "text",
            "mime_type": "application/json",
            "schema": schema.model_json_schema(),
        },
    }
    last_error: ValidationError | None = None
    for _attempt in range(2):
        text = _call(client, request)
        try:
            return schema.model_validate_json(text)
        except ValidationError as exc:
            last_error = exc
    raise LLMError(f"Model returned invalid {schema.__name__} JSON twice: {last_error}")


def _call(client: LLMClient, request: dict[str, Any]) -> str:
    try:
        interaction = client.interactions.create(**request)
    except Exception as exc:  # SDK/network errors: surface one clear error type
        raise LLMError(f"LLM request failed ({type(exc).__name__}): {exc}") from exc
    text = getattr(interaction, "output_text", None)
    if not text:
        raise LLMError("LLM returned an empty response.")
    return text
