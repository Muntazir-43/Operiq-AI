"""Test Gemini tool continuation without making live provider calls."""

import json

import httpx
from langchain_core.messages import HumanMessage, ToolMessage

from app.agent.provider import build_model
from app.core.config import Settings


async def test_gemini_tool_continuation_is_forwarded() -> None:
    requests = []

    def transport(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        message = {"role": "assistant", "content": "Test receipt returned."}
        reason = "stop"
        if len(requests) == 1:
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "demo-tool-call",
                        "type": "function",
                        "function": {"name": "lookup_receipt", "arguments": '{"order":17}'},
                        "extra_content": {
                            "google": {"thought_signature": "opaque-synthetic-metadata"}
                        },
                    }
                ],
            }
            reason = "tool_calls"
        return httpx.Response(
            200,
            json={
                "id": "demo-response",
                "object": "chat.completion",
                "created": 1,
                "model": "gemini-test",
                "choices": [
                    {
                        "message": message,
                        "finish_reason": reason,
                        "index": 0,
                    }
                ],
            },
        )

    settings = Settings(
        _env_file=None,
        llm_base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        llm_model="gemini-test",
        llm_api_key="synthetic-placeholder",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
        model = build_model(settings, client)
        prompt = HumanMessage("Look up synthetic order 17.")
        proposed = await model.ainvoke([prompt])
        receipt = ToolMessage("Test receipt", tool_call_id="demo-tool-call")
        final = await model.ainvoke([prompt, proposed, receipt])

    assert len(requests) == 2
    assert requests[1]["messages"][1]["tool_calls"][0]["extra_content"] == {
        "google": {"thought_signature": "opaque-synthetic-metadata"},
    }
    assert final.text == "Test receipt returned."
