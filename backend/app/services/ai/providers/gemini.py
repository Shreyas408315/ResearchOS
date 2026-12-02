import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from time import monotonic

import httpx2
from app.schemas.ai import TokenUsage
from app.services.ai.catalog import MAX_OUTPUT_CHARS, MODEL_ID
from app.services.ai.errors import AIError, Fault
from app.services.ai.providers.base import ProviderResult
from google import genai
from google.genai import errors, types


def retry_after(value: str | None) -> float | None:
    if not value:
        return None
    value = value.strip()
    if value.isascii() and value.isdecimal():
        digits = value.lstrip("0")
        return float(digits or "0") if len(digits) <= 10 else 10_000_000_000.0
    try:
        when = parsedate_to_datetime(value)
        return max(0.0, (when - datetime.now(UTC)).total_seconds())
    except (ValueError, OverflowError, TypeError):
        return None


def retry_info(payload: object) -> float | None:
    if not isinstance(payload, dict):
        return None
    error = payload.get("error", payload)
    if not isinstance(error, dict) or not isinstance(error.get("details"), list):
        return None
    delays = []
    for detail in error["details"]:
        if (
            not isinstance(detail, dict)
            or detail.get("@type") != "type.googleapis.com/google.rpc.RetryInfo"
        ):
            continue
        duration = detail.get("retryDelay")
        if isinstance(duration, str) and re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,9})?s", duration):
            delays.append(float(duration[:-1]))
    return max(delays, default=None)


def classify_api_error(error: errors.APIError) -> AIError:
    headers = getattr(error.response, "headers", {})
    pause = retry_after(headers.get("retry-after"))
    if error.code == 429:
        hints = (pause, retry_info(error.details))
        pause = max((hint for hint in hints if hint is not None), default=None)
        return AIError(Fault.RATE_LIMIT, transient=True, retry_after=pause)
    if error.code in (408, 504):
        return AIError(Fault.AMBIGUOUS)
    if error.code in (500, 502, 503):
        return AIError(Fault.UPSTREAM, transient=True, retry_after=pause)
    if error.code in (401, 403, 404):
        return AIError(Fault.UNAVAILABLE)
    return AIError(Fault.UPSTREAM)


class GeminiProvider:
    def __init__(self, api_key: str):
        self.client = genai.Client(
            api_key=api_key,
            enterprise=False,
            http_options=types.HttpOptions(
                api_version="v1",
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
        self.aio = self.client.aio

    async def aclose(self) -> None:
        try:
            await self.aio.aclose()
        finally:
            self.client.close()

    async def generate(
        self,
        *,
        model_id: str,
        content: str,
        system_instruction: str,
        timeout: float,
        output_limit: int,
    ) -> ProviderResult:
        started = monotonic()
        try:
            response = await self.aio.models.generate_content(
                model=model_id,
                contents=content,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    max_output_tokens=output_limit,
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(
                        disable=True
                    ),
                    http_options=types.HttpOptions(timeout=max(1, int(timeout * 1000))),
                ),
            )
        except errors.APIError as error:
            raise classify_api_error(error) from None
        except (httpx2.ConnectError, httpx2.ConnectTimeout, httpx2.PoolTimeout):
            raise AIError(Fault.UPSTREAM, transient=True) from None
        except (
            httpx2.TimeoutException,
            httpx2.NetworkError,
            httpx2.RemoteProtocolError,
        ):
            raise AIError(Fault.AMBIGUOUS) from None
        except Exception:
            raise AIError(Fault.UPSTREAM) from None
        return normalize(response, model_id, round((monotonic() - started) * 1000))


def normalize(
    response: types.GenerateContentResponse,
    model_id: str,
    latency_ms: int,
) -> ProviderResult:
    metadata = response.usage_metadata
    usage = (
        TokenUsage(
            input_tokens=metadata.prompt_token_count,
            output_tokens=metadata.candidates_token_count,
            total_tokens=metadata.total_token_count,
            cached_input_tokens=metadata.cached_content_token_count,
            reasoning_tokens=metadata.thoughts_token_count,
        )
        if metadata
        else TokenUsage()
    )
    candidate = response.candidates[0] if response.candidates else None
    finish = candidate.finish_reason if candidate else None
    feedback = response.prompt_feedback
    if (
        feedback and feedback.block_reason not in (None, "BLOCKED_REASON_UNSPECIFIED")
    ) or finish in {
        "SAFETY",
        "RECITATION",
        "BLOCKLIST",
        "PROHIBITED_CONTENT",
        "SPII",
        "MODEL_ARMOR",
    }:
        raise AIError(Fault.CONTENT, usage=usage)
    # The SDK's text property may log details about non-text parts. Pick visible text directly.
    parts = candidate.content.parts if candidate and candidate.content else None
    text = "".join(
        part.text for part in (parts or ()) if part.text and not part.thought
    ).strip()
    if (
        not text
        or len(text) > MAX_OUTPUT_CHARS
        or finish not in (None, "STOP", "MAX_TOKENS")
    ):
        raise AIError(Fault.UPSTREAM, usage=usage)
    version = response.model_version
    return ProviderResult(
        text,
        model_id,
        usage,
        latency_ms,
        request_id=response.response_id,
        finish_reason=finish.value if finish else None,
        model_version=version if version and MODEL_ID.fullmatch(version) else None,
    )
