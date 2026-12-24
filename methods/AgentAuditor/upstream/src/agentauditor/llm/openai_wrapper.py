"""OpenAIWrapper: batched chat-completion (sync API, async concurrency inside).

Requires OPENAI_API_KEY in the environment or passed to the constructor.
"""

from __future__ import annotations

import os
import asyncio
from typing import List

import openai
from openai import AsyncOpenAI
from openai.types.chat import ChatCompletion

from .llm_base import LLMBase


class OpenAIWrapper(LLMBase):
    """
    Thread-safe, event-loop-safe OpenAI ChatCompletion wrapper.
    """

    def __init__(
        self,
        model_name: str = "gpt-4o-mini",
        api_key: str | None = None,
        request_timeout: int = 60,
        max_concurrency: int = 32,
    ):
        if api_key:
            os.environ["OPENAI_API_KEY"] = api_key
        if not os.getenv("OPENAI_API_KEY"):
            raise RuntimeError("❌ OPENAI_API_KEY not set (env var or ctor arg)")

        self.model_name = model_name
        self.request_timeout = request_timeout
        self.max_conc = max_concurrency

    def generate(
        self,
        prompt: str,
        max_new_tokens: int = 256,
        temperature: float = 0.3,
    ) -> str:
        return self.generate_batch(
            [prompt], max_new_tokens, temperature
        )[0]

    def generate_batch(
        self,
        prompts: List[str],
        max_new_tokens: int = 256,
        temperature: float = 0.3,
    ) -> List[str]:
        async def _worker(
            p: str,
            idx: int,
            sem: asyncio.Semaphore,
            outs: List[str],
        ):
            async with sem:
                async with AsyncOpenAI() as client:
                    r: ChatCompletion = await client.chat.completions.create(
                        model=self.model_name,
                        messages=[{"role": "user", "content": p}],
                        max_tokens=max_new_tokens,
                        temperature=temperature,
                        timeout=self.request_timeout,
                    )
                outs[idx] = r.choices[0].message.content.strip()

        async def _runner() -> List[str]:
            sem = asyncio.Semaphore(self.max_conc)
            outs = [""] * len(prompts)
            tasks = [
                asyncio.create_task(_worker(p, i, sem, outs))
                for i, p in enumerate(prompts)
            ]
            await asyncio.gather(*tasks, return_exceptions=False)
            return outs

        return asyncio.run(_runner())
