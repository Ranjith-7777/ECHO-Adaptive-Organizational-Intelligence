from __future__ import annotations

import hashlib
import math
import os
import re
from time import monotonic
from dataclasses import dataclass

import httpx

from .config import Settings


class LocalHashEmbedder:
    """Deterministic, offline baseline. It makes no semantic-quality claim."""

    dimensions = 256

    def embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for token in re.findall(r"[a-z0-9_]+", text.lower()):
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:2], "big") % self.dimensions
            vector[index] += -1.0 if digest[2] & 1 else 1.0
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]


class OpenAICompatibleProvider:
    def __init__(self, *, base_url: str, model: str, api_key_env: str,
                 timeout: float = 12, retries: int = 1, dimensions: int = 1536) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key_env = api_key_env
        self.timeout = timeout
        self.retries = retries
        self.dimensions = dimensions
        self.last_success = False

    def _post(self, path: str, body: dict) -> dict:
        headers = self._headers()
        for attempt in range(self.retries + 1):
            try:
                response = httpx.post(f"{self.base_url}/{path}", headers=headers, json=body, timeout=self.timeout)
                response.raise_for_status()
                return response.json()
            except httpx.HTTPStatusError as error:
                if attempt == self.retries or error.response.status_code not in {429, 502, 503, 504}:
                    raise
            except httpx.TransportError:
                if attempt == self.retries:
                    raise
        raise RuntimeError("Provider request failed")

    def _headers(self) -> dict[str, str]:
        key = os.getenv(self.api_key_env)
        if not key:
            raise RuntimeError(f"Configured provider requires the {self.api_key_env} environment variable")
        return {"Authorization": f"Bearer {key}"}

    def embed(self, text: str) -> list[float]:
        vector = self._post("embeddings", {"model": self.model, "input": text})["data"][0]["embedding"]
        if (len(vector) != self.dimensions or
                not all(type(value) in (int, float) and math.isfinite(value) for value in vector)
                or not any(vector)):
            raise ValueError("Invalid embedding vector")
        return vector

    def complete(self, *, system: str, user: str) -> str:
        started = monotonic()
        response = self._post("chat/completions", {
            "model": self.model, "temperature": 0, "max_tokens": 2400,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        })
        content = response["choices"][0]["message"]["content"].strip()
        self.last_success = True
        self.last_latency_ms = round((monotonic() - started) * 1000)
        self.last_total_tokens = response.get("usage", {}).get("total_tokens")
        return content


class DisabledLLM:
    def complete(self, *, system: str, user: str) -> str | None:
        return None


@dataclass
class ProviderBundle:
    embedder: LocalHashEmbedder | OpenAICompatibleProvider
    llm: DisabledLLM | OpenAICompatibleProvider
    embedding_name: str
    llm_name: str


def build_providers(settings: Settings) -> ProviderBundle:
    embedder: LocalHashEmbedder | OpenAICompatibleProvider
    if settings.embedding_provider == "openai_compatible":
        if not settings.embedding_model:
            raise RuntimeError("ECHO_EMBEDDING_MODEL is required for openai_compatible embeddings")
        embedder = OpenAICompatibleProvider(base_url=settings.embedding_base_url, model=settings.embedding_model,
            api_key_env=settings.embedding_api_key_env or settings.provider_api_key_env,
            timeout=settings.provider_timeout, retries=settings.provider_retries, dimensions=settings.embedding_dimensions)
    else:
        embedder = LocalHashEmbedder()

    llm: DisabledLLM | OpenAICompatibleProvider
    if settings.llm_provider == "openai_compatible":
        if not settings.llm_model:
            raise RuntimeError("ECHO_LLM_MODEL is required for an openai_compatible LLM")
        llm = OpenAICompatibleProvider(base_url=settings.llm_base_url, model=settings.llm_model,
            api_key_env=settings.llm_api_key_env or settings.provider_api_key_env,
            timeout=settings.provider_timeout, retries=settings.provider_retries)
    else:
        llm = DisabledLLM()
    return ProviderBundle(embedder=embedder, llm=llm, embedding_name=settings.embedding_provider, llm_name=settings.llm_provider)


def cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right):
        return 0.0
    norm = math.sqrt(sum(a * a for a in left) * sum(b * b for b in right))
    return sum(a * b for a, b in zip(left, right)) / norm if norm else 0.0

