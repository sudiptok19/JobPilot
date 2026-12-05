from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import BaseModel

from jobpilot import llm
from jobpilot.llm import LLMError, complete_json


class Answer(BaseModel):
    skills: list[str]


class FakeClient:
    """Mimics google.genai.Client().interactions.create(...)."""

    def __init__(self, outputs: list[Any]) -> None:
        self.outputs = list(outputs)
        self.requests: list[dict[str, Any]] = []
        self.interactions = self

    def create(self, **kwargs: Any) -> Any:
        self.requests.append(kwargs)
        out = self.outputs.pop(0)
        if isinstance(out, Exception):
            raise out
        return SimpleNamespace(output_text=out)


def test_returns_validated_model() -> None:
    client = FakeClient(['{"skills": ["Python"]}'])
    assert complete_json("sys", "user", Answer, client=client) == Answer(skills=["Python"])


def test_request_shape(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOBPILOT_MODEL", "main-model")
    monkeypatch.setenv("JOBPILOT_FAST_MODEL", "fast-model")
    client = FakeClient(['{"skills": []}', '{"skills": []}'])
    complete_json("be careful", "hello", Answer, client=client)
    complete_json("be careful", "hello", Answer, fast=True, client=client)
    first, second = client.requests
    assert first["model"] == "main-model" and second["model"] == "fast-model"
    assert first["system_instruction"] == "be careful"
    assert first["input"] == "hello"
    assert first["response_format"]["mime_type"] == "application/json"
    assert first["response_format"]["schema"] == Answer.model_json_schema()


def test_retries_once_on_invalid_json() -> None:
    client = FakeClient(["not json", '{"skills": ["SQL"]}'])
    assert complete_json("s", "u", Answer, client=client).skills == ["SQL"]
    assert len(client.requests) == 2


def test_gives_up_after_two_invalid_replies() -> None:
    client = FakeClient(['{"wrong": 1}', "still not json"])
    with pytest.raises(LLMError, match="invalid Answer JSON twice"):
        complete_json("s", "u", Answer, client=client)


def test_api_errors_become_llm_error() -> None:
    client = FakeClient([RuntimeError("429 quota exceeded")])
    with pytest.raises(LLMError, match="429 quota exceeded"):
        complete_json("s", "u", Answer, client=client)


def test_empty_reply_is_an_error() -> None:
    with pytest.raises(LLMError, match="empty"):
        complete_json("s", "u", Answer, client=FakeClient([""]))


def test_missing_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "load_dotenv", lambda *a, **k: None)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    llm._default_client.cache_clear()
    with pytest.raises(LLMError, match="GEMINI_API_KEY is not set"):
        complete_json("s", "u", Answer)
    llm._default_client.cache_clear()
