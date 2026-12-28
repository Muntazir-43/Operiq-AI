"""Chat Completions adapter for the agent's approved Gemini endpoint."""

from typing import Any
from urllib.parse import urlsplit

import httpx
from langchain_core.language_models import LanguageModelInput
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatResult
from langchain_openai import ChatOpenAI
from openai import BaseModel as OpenAIModel

from app.core.config import Settings


def gemini_configured(settings: Settings) -> bool:
    try:
        endpoint = urlsplit(settings.llm_base_url)
    except ValueError:
        return False
    return (
        settings.llm_configured
        and endpoint.scheme == "https"
        and endpoint.netloc == "generativelanguage.googleapis.com"
        and endpoint.path.rstrip("/") == "/v1beta/openai"
        and not endpoint.query
        and not endpoint.fragment
        and settings.llm_model.startswith("gemini-")
    )


class GeminiChatOpenAI(ChatOpenAI):
    """Preserve Gemini's opaque tool continuation metadata in stateless Chat Completions."""

    def _create_chat_result(
        self,
        response: dict[str, Any] | OpenAIModel,
        generation_info: dict[str, Any] | None = None,
    ) -> ChatResult:
        result = super()._create_chat_result(response, generation_info)
        raw = response if isinstance(response, dict) else response.model_dump(warnings=False)
        for choice, generation in zip(raw.get("choices", []), result.generations, strict=True):
            signatures: dict[str, str] = {}
            for call in choice["message"].get("tool_calls") or []:
                google = (call.get("extra_content") or {}).get("google") or {}
                signature = google.get("thought_signature")
                if isinstance(signature, str) and isinstance(call.get("id"), str):
                    signatures[call["id"]] = signature
            if signatures:
                generation.message.additional_kwargs["gemini_tool_signatures"] = signatures
        return result

    def _get_request_payload(
        self,
        input_: LanguageModelInput,
        *,
        stop: list[str] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        signatures: dict[str, str] = {}
        for message in self._convert_input(input_).to_messages():
            if isinstance(message, AIMessage):
                signatures.update(message.additional_kwargs.get("gemini_tool_signatures", {}))
        for message in payload.get("messages", []):
            for call in message.get("tool_calls") or []:
                if signature := signatures.get(call.get("id", "")):
                    call["extra_content"] = {"google": {"thought_signature": signature}}
        return payload


def build_model(settings: Settings, client: httpx.AsyncClient) -> ChatOpenAI:
    return GeminiChatOpenAI(
        model=settings.llm_model,
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        temperature=settings.llm_temperature,
        timeout=settings.llm_timeout_seconds,
        max_retries=0,
        max_completion_tokens=1200,
        use_responses_api=False,
        http_async_client=client,
    )
