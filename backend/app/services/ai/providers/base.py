from dataclasses import dataclass
from typing import Protocol

from app.schemas.ai import TokenUsage


@dataclass(frozen=True, slots=True)
class ProviderResult:
    text: str
    model_id: str
    usage: TokenUsage
    latency_ms: int
    request_id: str | None = None
    finish_reason: str | None = None
    model_version: str | None = None


class TextProvider(Protocol):
    async def generate(
        self,
        *,
        model_id: str,
        content: str,
        system_instruction: str,
        timeout: float,
        output_limit: int,
    ) -> ProviderResult: ...
