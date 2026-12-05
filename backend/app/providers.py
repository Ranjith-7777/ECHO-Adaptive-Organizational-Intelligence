from __future__ import annotations

import hashlib
import math
import os
import re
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
    def __init__(self, *, base_url: str, model: str, api_key_env: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key_env = api_key_env

    def _headers(self) -> dict[str, str]:
        key = os.getenv(self.api_key_env)
        if not key:
            raise RuntimeError(f"Configured provider requires the {self.api_key_env} environment variable")
        return {"Authorization": f"Bearer {key}"}

    def embed(self, text: str) -> list[float]:
        response = httpx.post(
            f"{self.base_url}/embeddings",
            headers=self._headers(),
            json={"model": self.model, "input": text},
            timeout=30,
        )
        response.raise_for_status()
        return response.json()["data"][0]["embedding"]

    def complete(self, *, system: str, user: str) -> str:
        response = httpx.post(
            f"{self.base_url}/chat/completions",
            headers=self._headers(),
            json={"model": self.model, "temperature": 0, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
            timeout=45,
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"].strip()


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
        embedder = OpenAICompatibleProvider(base_url=settings.embedding_base_url, model=settings.embedding_model, api_key_env=settings.provider_api_key_env)
    else:
        embedder = LocalHashEmbedder()

    llm: DisabledLLM | OpenAICompatibleProvider
    if settings.llm_provider == "openai_compatible":
        if not settings.llm_model:
            raise RuntimeError("ECHO_LLM_MODEL is required for an openai_compatible LLM")
        llm = OpenAICompatibleProvider(base_url=settings.llm_base_url, model=settings.llm_model, api_key_env=settings.provider_api_key_env)
    else:
        llm = DisabledLLM()
    return ProviderBundle(embedder=embedder, llm=llm, embedding_name=settings.embedding_provider, llm_name=settings.llm_provider)


def cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right):
        return 0.0
    return sum(a * b for a, b in zip(left, right))

