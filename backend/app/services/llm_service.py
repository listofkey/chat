from __future__ import annotations

import asyncio
import json
import math
from typing import Any

import httpx
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from app.core.config import get_settings

settings = get_settings()


class LLMUpstreamError(RuntimeError):
    pass


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 4))


def _message_to_text(content: Any) -> str:
    if isinstance(content, str):
        return content

    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") == "text":
                parts.append(item.get("text", ""))
        return "".join(parts)

    return str(content)


def build_langchain_messages(
    system_prompt: str,
    summary: str | None,
    history: list[dict[str, str]],
) -> list[BaseMessage]:
    messages: list[BaseMessage] = [SystemMessage(content=system_prompt)]
    if summary:
        messages.append(SystemMessage(content=f"会话摘要：\n{summary}"))

    for item in history:
        if item["role"] == "user":
            messages.append(HumanMessage(content=item["content"]))
        elif item["role"] == "assistant":
            messages.append(AIMessage(content=item["content"]))

    return messages


def _mock_reply(history: list[dict[str, str]]) -> str:
    latest_question = history[-1]["content"] if history else ""
    recent_context = [item["content"] for item in history[-5:-1]]
    context_excerpt = "\n".join(f"- {item[:120]}" for item in recent_context if item)
    return (
        "当前未配置第三方 LLM 参数，系统已切换到本地降级模式。\n\n"
        f"你的问题：{latest_question}\n\n"
        "我仍然会保留会话上下文。最近的上下文片段如下：\n"
        f"{context_excerpt or '- 暂无更多上下文'}\n\n"
        "配置 `LLM_PROVIDER`、`LLM_BASE_URL`、`LLM_API_KEY` 和 `LLM_MODEL` 后即可切换到真实第三方模型回答。"
    )


def _to_openai_messages(messages: list[BaseMessage]) -> list[dict[str, str]]:
    payload: list[dict[str, str]] = []
    for message in messages:
        text = _message_to_text(message.content).strip()
        if not text:
            continue

        if isinstance(message, SystemMessage):
            role = "system"
        elif isinstance(message, HumanMessage):
            role = "user"
        elif isinstance(message, AIMessage):
            role = "assistant"
        else:
            continue

        payload.append({"role": role, "content": text})

    return payload


def _extract_error_message(body: str) -> str:
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return body[:1000]

    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            message = error.get("message")
            if message:
                return str(message)
        message = payload.get("message")
        if message:
            return str(message)

    return body[:1000]


class LLMService:
    def __init__(self) -> None:
        if settings.llm_provider != "openai-compatible":
            raise ValueError(f"Unsupported LLM provider: {settings.llm_provider}")

    async def _stream_openai_compatible(
        self,
        messages: list[dict[str, str]],
        cancel_event: asyncio.Event,
    ):
        base_url = (settings.llm_base_url or "").rstrip("/")
        if not base_url or not settings.llm_api_key:
            raise LLMUpstreamError("Missing third-party LLM configuration")

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {settings.llm_api_key}",
        }
        payload = {
            "model": settings.llm_model,
            "messages": messages,
            "stream": True,
            "max_tokens": settings.llm_max_output_tokens,
        }

        timeout = httpx.Timeout(settings.llm_request_timeout_seconds)
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream(
                "POST",
                f"{base_url}/chat/completions",
                headers=headers,
                json=payload,
            ) as response:
                if response.status_code >= 400:
                    body = await response.aread()
                    message = _extract_error_message(body.decode("utf-8", "replace"))
                    raise LLMUpstreamError(f"Upstream {response.status_code}: {message}")

                usage: dict[str, int] = {}
                async for line in response.aiter_lines():
                    if cancel_event.is_set():
                        yield {
                            "type": "meta",
                            "provider": settings.llm_provider,
                            "model_name": settings.llm_model,
                            "usage": usage,
                        }
                        return

                    line = line.strip()
                    if not line or not line.startswith("data:"):
                        continue

                    data = line[5:].strip()
                    if data == "[DONE]":
                        break

                    try:
                        payload = json.loads(data)
                    except json.JSONDecodeError:
                        continue

                    if isinstance(payload, dict) and isinstance(payload.get("usage"), dict):
                        usage = {
                            "input_tokens": int(payload["usage"].get("prompt_tokens", 0) or 0),
                            "output_tokens": int(payload["usage"].get("completion_tokens", 0) or 0),
                        }

                    choices = payload.get("choices") or []
                    if not choices:
                        continue

                    delta = choices[0].get("delta") or {}
                    content = delta.get("content")
                    if content:
                        yield {"type": "delta", "text": content}

                yield {
                    "type": "meta",
                    "provider": settings.llm_provider,
                    "model_name": settings.llm_model,
                    "usage": usage,
                }

    async def stream_chat(
        self,
        messages: list[BaseMessage],
        history: list[dict[str, str]],
        cancel_event: asyncio.Event,
    ):
        if not settings.llm_base_url or not settings.llm_api_key:
            reply = _mock_reply(history)
            for char in reply:
                if cancel_event.is_set():
                    break
                await asyncio.sleep(0.01)
                yield {"type": "delta", "text": char}

            yield {
                "type": "meta",
                "provider": "mock",
                "model_name": "local-fallback",
                "usage": {
                    "input_tokens": estimate_tokens("\n".join(item["content"] for item in history)),
                    "output_tokens": estimate_tokens(reply),
                },
            }
            return

        payload_messages = _to_openai_messages(messages)
        async for event in self._stream_openai_compatible(payload_messages, cancel_event):
            yield event


llm_service = LLMService()
