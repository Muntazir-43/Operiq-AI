"""Deterministic fake embedder and fake LLM provider for fast, repeatable RAG tests."""

import hashlib
import math
import re

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class DeterministicTestEmbedder:
    """Bag-of-tokens hashed unit-vector embedder (zero network, cosine-meaningful)."""

    def __init__(self, dim: int = 128) -> None:
        self._dim = dim
        self._model_name = "test-deterministic-hash-embedder"

    @property
    def model_name(self) -> str:
        return self._model_name

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self._dim
        tokens = _TOKEN_RE.findall(text.lower())
        for tok in tokens:
            if len(tok) <= 2:
                continue
            digest = hashlib.sha256(tok.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:2], "big") % self._dim
            sign = 1.0 if (digest[2] % 2 == 0) else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0.0:
            vec[0] = 1.0
            return vec
        return [v / norm for v in vec]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]

    def embed_query(self, query: str) -> list[float]:
        return self._embed_one(query)


class DeterministicFakeLLM:
    """Fake LLM returning configurable responses while recording prompts for assertions."""

    def __init__(self, fixed_response: str | None = None) -> None:
        self._fixed_response = fixed_response
        self.calls: list[tuple[str, str]] = []

    @property
    def model_name(self) -> str:
        return "fake-deterministic-llm"

    async def generate(self, *, system_prompt: str, user_prompt: str) -> str:
        self.calls.append((system_prompt, user_prompt))
        if self._fixed_response is not None:
            return self._fixed_response
        # Extract first sentence from first <source_document> block and cite [1]
        match = re.search(
            r'<source_document id="1"[^>]*>\n(.*?)\n</source_document>',
            user_prompt,
            flags=re.DOTALL,
        )
        excerpt = match.group(1).strip().splitlines()[0] if match else "Authorized company policy."
        return f"According to company documentation, {excerpt} [1]"
