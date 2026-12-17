"""Provider-agnostic OpenAI-compatible async LLM client (configured for Groq via .env)."""

import logging
from typing import Protocol

from openai import APIConnectionError, APIError, APITimeoutError, AsyncOpenAI, RateLimitError

from app.core.config import Settings
from app.core.errors import ExternalServiceError

logger = logging.getLogger(__name__)


class LLMProvider(Protocol):
    """Protocol for LLM text generation so tests can inject deterministic fakes."""

    @property
    def model_name(self) -> str: ...

    async def generate(self, *, system_prompt: str, user_prompt: str) -> str: ...


class OpenAICompatibleLLMService:
    """Async OpenAI-compatible LLM adapter supporting Groq, Gemini, OpenAI, or Ollama."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: AsyncOpenAI | None = None

    @property
    def model_name(self) -> str:
        return self._settings.llm_model

    def _get_client(self) -> AsyncOpenAI:
        if not self._settings.llm_configured:
            raise ExternalServiceError(
                "LLM provider API key is not configured. Set LLM_API_KEY in your .env file."
            )
        if self._client is None:
            self._client = AsyncOpenAI(
                api_key=self._settings.llm_api_key.get_secret_value(),
                base_url=self._settings.llm_base_url,
                timeout=self._settings.llm_timeout_seconds,
                max_retries=2,
            )
        return self._client

    async def generate(self, *, system_prompt: str, user_prompt: str) -> str:
        """Generate a completion using configured model, temperature, and timeouts."""
        client = self._get_client()
        try:
            response = await client.chat.completions.create(
                model=self._settings.llm_model,
                temperature=self._settings.llm_temperature,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
        except (APITimeoutError, APIConnectionError) as exc:
            logger.warning("LLM provider timeout/connection failure: %s", exc.__class__.__name__)
            raise ExternalServiceError(
                "The AI language model timed out or could not be reached. Please try again."
            ) from exc
        except RateLimitError as exc:
            logger.warning("LLM provider rate limit hit.")
            raise ExternalServiceError(
                "The AI provider rate limit was reached. Please wait a moment and retry."
            ) from exc
        except APIError as exc:
            logger.error("LLM provider API error (status=%s)", getattr(exc, "status_code", None))
            raise ExternalServiceError(
                "The AI language model returned an error while generating a response."
            ) from exc

        content = response.choices[0].message.content if response.choices else None
        if not content or not content.strip():
            raise ExternalServiceError("The AI language model returned an empty response.")
        return content.strip()

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None
