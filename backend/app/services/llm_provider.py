"""Pluggable LLM provider abstraction (Gemini, OpenAI-compatible, and clearly labelled Mock)."""

from abc import ABC, abstractmethod
import json
import logging
import re
from typing import Any, Type, TypeVar

import httpx
from pydantic import BaseModel

from app.core.config import settings

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class LLMResponse(BaseModel):
    content: str
    provider: str
    model: str
    is_mock: bool


class BaseLLMProvider(ABC):
    provider_name: str
    model_name: str
    is_mock: bool

    @abstractmethod
    def generate_text(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        ...

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: Type[T],
    ) -> tuple[T | None, LLMResponse]:
        schema_json = json.dumps(schema.model_json_schema(), indent=2)
        enforced_prompt = (
            f"{user_prompt}\n\n"
            f"Respond ONLY with valid JSON matching this JSON schema:\n```json\n{schema_json}\n```"
        )
        resp = self.generate_text(system_prompt, enforced_prompt)
        parsed = _extract_json(resp.content)
        if parsed is None:
            return None, resp
        try:
            return schema.model_validate(parsed), resp
        except Exception as exc:
            logger.warning("Structured output validation failed: %s", exc)
            return None, resp


def _extract_json(text: str) -> Any | None:
    text = text.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    candidate = fence_match.group(1).strip() if fence_match else text
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        brace_match = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", candidate)
        if brace_match:
            try:
                return json.loads(brace_match.group(1))
            except json.JSONDecodeError:
                return None
    return None


class GeminiProvider(BaseLLMProvider):
    """Google Gemini API provider using the REST v1beta generateContent endpoint."""

    provider_name = "gemini"
    is_mock = False

    def __init__(self, api_key: str, model: str) -> None:
        self.api_key = api_key
        self.model_name = model

    def generate_text(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model_name}:generateContent?key={self.api_key}"
        )
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.2},
        }
        with httpx.Client(timeout=45.0) as client:
            res = client.post(url, json=payload)
            res.raise_for_status()
            data = res.json()
        text = (
            data.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "")
        )
        return LLMResponse(
            content=text,
            provider=self.provider_name,
            model=self.model_name,
            is_mock=False,
        )


class OpenAICompatibleProvider(BaseLLMProvider):
    """OpenAI-compatible Chat Completions provider."""

    provider_name = "openai_compatible"
    is_mock = False

    def __init__(self, api_key: str, base_url: str, model: str) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model_name = model

    def generate_text(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        url = f"{self.base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        payload = {
            "model": self.model_name,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        with httpx.Client(timeout=45.0) as client:
            res = client.post(url, headers=headers, json=payload)
            res.raise_for_status()
            data = res.json()
        text = data["choices"][0]["message"]["content"]
        return LLMResponse(
            content=text,
            provider=self.provider_name,
            model=self.model_name,
            is_mock=False,
        )


class MockAIProvider(BaseLLMProvider):
    """Clearly labelled deterministic local mock provider for development/testing without API keys."""

    provider_name = "mock"
    model_name = "deterministic-heuristic-v1 (MOCK)"
    is_mock = True

    def generate_text(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        summary = (
            "[MOCK AI PROVIDER — NO EXTERNAL LLM KEY CONFIGURED] "
            "Deterministic heuristic analysis generated locally from project database context. "
            "Set GEMINI_API_KEY in your environment for live LLM responses."
        )
        return LLMResponse(
            content=summary,
            provider=self.provider_name,
            model=self.model_name,
            is_mock=True,
        )


def get_llm_provider() -> BaseLLMProvider:
    active = settings.active_ai_provider
    if active == "gemini":
        return GeminiProvider(settings.GEMINI_API_KEY, settings.GEMINI_MODEL)
    if active == "openai_compatible":
        return OpenAICompatibleProvider(
            settings.OPENAI_API_KEY, settings.OPENAI_BASE_URL, settings.OPENAI_MODEL
        )
    return MockAIProvider()
