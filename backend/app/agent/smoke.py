"""Opt-in, synthetic-only Gemini compatibility check. Run with python -m app.agent.smoke."""

import asyncio
from time import perf_counter
from typing import Annotated
from uuid import uuid4

import httpx
from langchain.agents import create_agent
from langchain.tools import tool
from langchain_core.messages import HumanMessage
from langsmith import tracing_context
from pydantic import Field

from app.agent.provider import build_model, gemini_configured
from app.core.config import get_settings


async def main() -> int:
    settings = get_settings()
    if not gemini_configured(settings):
        print("BLOCKED: the Gemini OpenAI-compatible endpoint, model and key are required.")
        return 1

    receipt = uuid4().hex
    calls = 0
    seen: list[int] = []
    start = perf_counter()

    async def count_attempt(_request: httpx.Request) -> None:
        nonlocal calls
        if calls >= 2:
            raise RuntimeError("Synthetic smoke exceeded its two-call budget")
        calls += 1

    @tool
    def lookup_demo_receipt(order: Annotated[int, Field(ge=1, le=99)]) -> str:
        """Look up the receipt token for a synthetic order number."""
        seen.append(order)
        return receipt

    try:
        async with (
            asyncio.timeout(45),
            httpx.AsyncClient(event_hooks={"request": [count_attempt]}) as client,
        ):
            graph = create_agent(
                build_model(settings, client),
                tools=[lookup_demo_receipt],
                system_prompt="Use the receipt tool and reply with the exact receipt token.",
            )
            with tracing_context(enabled=False):
                state = await graph.ainvoke(
                    {
                        "messages": [
                            HumanMessage("What is the receipt token for synthetic order 17?")
                        ]
                    },
                    config={"recursion_limit": 6},
                )
            passed = seen == [17] and calls == 2 and receipt in state["messages"][-1].text
            outcome = "PASS" if passed else "FAIL: tool arguments or final receipt did not match"
    except Exception as exc:
        # SDK messages can contain provider response bodies. Report only type and HTTP status.
        status = getattr(exc, "status_code", None)
        outcome = f"FAIL: {type(exc).__name__}" + (
            f" HTTP {status}" if isinstance(status, int) else ""
        )
        passed = False
    elapsed = perf_counter() - start
    print(f"{outcome} | model={settings.llm_model} | calls={calls} | elapsed={elapsed:.2f}s")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
