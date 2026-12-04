import asyncio
import math
from typing import Protocol

from google.genai import types

from app.core.config import Settings


class EmbeddingFailure(Exception):
    pass


class Embedder(Protocol):
    async def embed_many(self, contents: list[str]) -> list[list[float]]: ...


def passage_input(title: str, content: str) -> str:
    return f"title: {title} | text: {content}"


def question_input(question: str) -> str:
    return f"task: question answering | query: {question}"


def validate_vector(values, dimensions: int) -> list[float]:
    if values is None or len(values) != dimensions:
        raise EmbeddingFailure("invalid_embedding")
    try:
        if not all(math.isfinite(value) and abs(value) <= 10 for value in values):
            raise ValueError
        vector = [float(value) for value in values]
        if not math.hypot(*vector) > 1e-10:
            raise ValueError
        return vector
    except (ValueError, TypeError, OverflowError):
        raise EmbeddingFailure("invalid_embedding") from None


class GeminiEmbedder:
    def __init__(self, models, config: Settings):
        self.models = models
        self.config = config

    async def embed_many(self, contents: list[str]) -> list[list[float]]:
        if not 1 <= len(contents) <= 8:
            raise EmbeddingFailure("invalid_embedding")
        try:
            async with asyncio.timeout(12):
                result = await self.models.embed_content(
                    model=self.config.research_embedding_model,
                    contents=[
                        types.Content(parts=[types.Part.from_text(text=content)])
                        for content in contents
                    ],
                    config=types.EmbedContentConfig(
                        output_dimensionality=self.config.research_embedding_dimensions,
                        http_options=types.HttpOptions(
                            timeout=12_000, retry_options=types.HttpRetryOptions(attempts=1),
                        ),
                    ),
                )
        except Exception:
            raise EmbeddingFailure("embedding_unavailable") from None
        if not result.embeddings or len(result.embeddings) != len(contents):
            raise EmbeddingFailure("invalid_embedding")
        return [
            validate_vector(item.values, self.config.research_embedding_dimensions)
            for item in result.embeddings
        ]
