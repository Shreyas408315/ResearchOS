import asyncio
import os

import pytest
from app.core.config import settings
from app.services.ai.errors import AIError
from app.services.ai.providers.gemini import GeminiProvider


def test_live_gemini_text_generation():
    if os.getenv("AI_LIVE_TESTS") != "1":
        pytest.skip("Set AI_LIVE_TESTS=1 to run a billable Gemini request.")
    config = settings()
    if not config.gemini_api_key or not config.gemini_model_fast:
        pytest.skip("Live Gemini requires GEMINI_API_KEY and GEMINI_MODEL_FAST.")

    async def run():
        provider = GeminiProvider(config.gemini_api_key.get_secret_value())
        try:
            timeout = min(
                15, config.ai_total_timeout_seconds, config.ai_provider_timeout_seconds
            )
            async with asyncio.timeout(timeout):
                result = await provider.generate(
                    model_id=config.gemini_model_fast,
                    content="Reply with the word ready.",
                    system_instruction="Answer with one word.",
                    timeout=timeout,
                    output_limit=min(64, config.ai_max_output_tokens),
                )
            assert bool(result.text.strip())
        except AIError as error:
            pytest.fail(
                "Live Gemini request failed (" + error.fault.code + ").", pytrace=False
            )
        except TimeoutError:
            pytest.fail("Live Gemini request timed out.", pytrace=False)
        finally:
            await provider.aclose()

    asyncio.run(run())
