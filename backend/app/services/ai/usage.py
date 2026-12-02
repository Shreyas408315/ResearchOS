from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from time import monotonic
from uuid import UUID

from app.schemas.ai import EstimatedCost, TokenUsage
from app.services.ai.catalog import Deployment, Task, Tier
from app.services.ai.errors import Fault
from app.services.ai.providers.base import ProviderResult


def estimate_cost(
    usage: TokenUsage,
    deployment: Deployment | None,
    revision: str | None,
) -> EstimatedCost:
    price = deployment.pricing if deployment else None
    estimate = EstimatedCost(pricing_revision=revision if price else None)
    if not price or usage.input_tokens is None or usage.output_tokens is None:
        return estimate
    cached = usage.cached_input_tokens or 0
    if cached > usage.input_tokens or (
        cached and price.cached_input_per_million is None
    ):
        return estimate
    observed_text_tokens = usage.input_tokens + usage.output_tokens
    reasoning = usage.reasoning_tokens
    if reasoning is None:
        # Without a separate reasoning count, an unexplained total can include billable tokens.
        if usage.total_tokens is None or usage.total_tokens != observed_text_tokens:
            return estimate
        reasoning = 0
    if (
        usage.total_tokens is not None
        and usage.total_tokens != observed_text_tokens + reasoning
    ):
        return estimate
    billed = (
        (usage.input_tokens - cached) * price.input_per_million
        + cached * (price.cached_input_per_million or Decimal(0))
        + (usage.output_tokens + reasoning) * price.output_per_million
    )
    return estimate.model_copy(
        update={
            "amount": (billed / Decimal(1_000_000)).quantize(
                Decimal("0.000000000001"),
                rounding=ROUND_HALF_UP,
            ),
        }
    )


@dataclass(slots=True)
class RequestUsage:
    request_id: UUID
    user_id: UUID
    task: Task
    logical_model: Tier
    started: float
    primary_model: str | None = None
    deployment: Deployment | None = None
    fallback_model: str | None = None
    attempts: int = 0
    retries: int = 0
    tokens: TokenUsage = field(default_factory=TokenUsage)
    provider_latency_ms: int | None = None
    provider_model_version: str | None = None
    cost: EstimatedCost = field(default_factory=EstimatedCost)
    fault: Fault | None = None
    outcome: str = "running"

    def latency_ms(self) -> int:
        return round((monotonic() - self.started) * 1000)

    def complete(self, fault: Fault | None, revision: str | None) -> None:
        self.fault = fault
        self.outcome = (
            "succeeded"
            if fault is None
            else "ambiguous"
            if fault is Fault.AMBIGUOUS
            else "failed"
        )
        self.cost = estimate_cost(self.tokens, self.deployment, revision)

    def receive(self, result: ProviderResult) -> None:
        self.tokens = result.usage
        self.provider_latency_ms = result.latency_ms
        self.provider_model_version = result.model_version
