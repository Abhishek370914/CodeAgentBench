"""
harness/llm_clients.py — Unified LLM backend wrappers.

Supports three backends:
  - Anthropic (Claude) via the `anthropic` SDK
  - OpenAI (GPT-4o) via the `openai` SDK
  - Together.ai (Llama) via the `together` SDK / OpenAI-compatible endpoint

All clients implement the same interface:
    send_message(system_prompt, messages, tools) -> LLMResponse
"""

import os
import json
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional

from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Response dataclass
# ---------------------------------------------------------------------------

@dataclass
class LLMResponse:
    """Structured response from any LLM backend."""
    content: str                        # text content of the response
    tool_calls: list[dict]              # list of tool call dicts [{name, input}]
    model: str                          # model identifier used
    input_tokens: int = 0
    output_tokens: int = 0
    stop_reason: str = "end_turn"       # end_turn / tool_use / max_tokens
    raw: Any = field(default=None, repr=False)  # raw API response object


# ---------------------------------------------------------------------------
# Abstract base
# ---------------------------------------------------------------------------

class BaseLLMClient(ABC):
    """Abstract LLM client that all backends must implement."""

    def __init__(self, config: dict):
        self.model = config["name"]
        self.max_tokens = config.get("max_tokens", 4096)
        self.temperature = config.get("temperature", 0.2)
        self.system_prompt_prefix = config.get("system_prompt_prefix", "")

    @abstractmethod
    def send_message(
        self,
        system_prompt: str,
        messages: list[dict],
        tools: list[dict],
    ) -> LLMResponse:
        """
        Send a message to the LLM and return a structured response.

        Args:
            system_prompt: The system-level instruction.
            messages: Conversation history in OpenAI format:
                      [{"role": "user"|"assistant"|"tool", "content": ...}, ...]
            tools: List of tool definition dicts (JSON schema format).

        Returns:
            LLMResponse with content, tool_calls, token counts.
        """


# ---------------------------------------------------------------------------
# Anthropic (Claude) client
# ---------------------------------------------------------------------------

class AnthropicClient(BaseLLMClient):
    """Claude client using the Anthropic SDK."""

    def __init__(self, config: dict):
        super().__init__(config)
        try:
            import anthropic
            api_key = os.environ.get("ANTHROPIC_API_KEY")
            if not api_key:
                raise ValueError("ANTHROPIC_API_KEY not set in environment")
            self._client = anthropic.Anthropic(api_key=api_key)
        except ImportError as exc:
            raise ImportError("anthropic package is required: pip install anthropic") from exc

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(Exception),
    )
    def send_message(
        self,
        system_prompt: str,
        messages: list[dict],
        tools: list[dict],
    ) -> LLMResponse:
        full_system = f"{self.system_prompt_prefix}\n\n{system_prompt}".strip()

        # Convert OpenAI-format messages to Anthropic format
        anthropic_messages = self._convert_messages(messages)

        # Convert tool schemas to Anthropic format
        anthropic_tools = [
            {
                "name": t["name"],
                "description": t.get("description", ""),
                "input_schema": t.get("input_schema", {"type": "object", "properties": {}}),
            }
            for t in tools
        ]

        kwargs = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "system": full_system,
            "messages": anthropic_messages,
        }
        if anthropic_tools:
            kwargs["tools"] = anthropic_tools

        logger.debug("Anthropic request: model=%s, messages=%d", self.model, len(messages))
        response = self._client.messages.create(**kwargs)

        # Parse response
        content_text = ""
        tool_calls = []
        for block in response.content:
            if block.type == "text":
                content_text = block.text
            elif block.type == "tool_use":
                tool_calls.append({
                    "id": block.id,
                    "name": block.name,
                    "input": block.input,
                })

        stop_reason = response.stop_reason or "end_turn"
        return LLMResponse(
            content=content_text,
            tool_calls=tool_calls,
            model=response.model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            stop_reason=stop_reason,
            raw=response,
        )

    @staticmethod
    def _convert_messages(messages: list[dict]) -> list[dict]:
        """Convert generic message format to Anthropic's format."""
        converted = []
        for msg in messages:
            role = msg["role"]
            content = msg["content"]

            if role == "tool":
                # Tool results go back as "user" messages in Anthropic
                converted.append({
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": msg.get("tool_call_id", "unknown"),
                            "content": content if isinstance(content, str)
                                       else json.dumps(content),
                        }
                    ],
                })
            elif role == "assistant" and isinstance(content, list):
                # Already in Anthropic block format
                converted.append({"role": "assistant", "content": content})
            else:
                converted.append({"role": role, "content": content})
        return converted


# ---------------------------------------------------------------------------
# OpenAI (GPT-4) client
# ---------------------------------------------------------------------------

class OpenAIClient(BaseLLMClient):
    """GPT-4 client using the OpenAI SDK."""

    def __init__(self, config: dict):
        super().__init__(config)
        try:
            from openai import OpenAI
            api_key = os.environ.get("OPENAI_API_KEY")
            if not api_key:
                raise ValueError("OPENAI_API_KEY not set in environment")
            self._client = OpenAI(api_key=api_key)
        except ImportError as exc:
            raise ImportError("openai package is required: pip install openai") from exc

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(Exception),
    )
    def send_message(
        self,
        system_prompt: str,
        messages: list[dict],
        tools: list[dict],
    ) -> LLMResponse:
        full_system = f"{self.system_prompt_prefix}\n\n{system_prompt}".strip()

        openai_messages = [{"role": "system", "content": full_system}] + messages

        # Convert tool schemas to OpenAI function-call format
        openai_tools = [
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t.get("description", ""),
                    "parameters": t.get("input_schema", {"type": "object", "properties": {}}),
                },
            }
            for t in tools
        ]

        kwargs = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "messages": openai_messages,
        }
        if openai_tools:
            kwargs["tools"] = openai_tools
            kwargs["tool_choice"] = "auto"

        logger.debug("OpenAI request: model=%s, messages=%d", self.model, len(openai_messages))
        response = self._client.chat.completions.create(**kwargs)

        choice = response.choices[0]
        message = choice.message
        content_text = message.content or ""
        tool_calls = []

        if message.tool_calls:
            for tc in message.tool_calls:
                try:
                    args = json.loads(tc.function.arguments)
                except json.JSONDecodeError:
                    args = {"raw": tc.function.arguments}
                tool_calls.append({
                    "id": tc.id,
                    "name": tc.function.name,
                    "input": args,
                })

        stop_reason = choice.finish_reason or "stop"
        usage = response.usage
        return LLMResponse(
            content=content_text,
            tool_calls=tool_calls,
            model=response.model,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            stop_reason=stop_reason,
            raw=response,
        )


# ---------------------------------------------------------------------------
# Together.ai / Llama client
# ---------------------------------------------------------------------------

class TogetherClient(BaseLLMClient):
    """
    Llama (or other open-weight models) via Together.ai.
    Uses an OpenAI-compatible REST endpoint.
    """

    def __init__(self, config: dict):
        super().__init__(config)
        try:
            from openai import OpenAI
            api_key = os.environ.get("TOGETHER_API_KEY")
            if not api_key:
                raise ValueError("TOGETHER_API_KEY not set in environment")
            self._client = OpenAI(
                api_key=api_key,
                base_url="https://api.together.xyz/v1",
            )
        except ImportError as exc:
            raise ImportError("openai package is required: pip install openai") from exc

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(Exception),
    )
    def send_message(
        self,
        system_prompt: str,
        messages: list[dict],
        tools: list[dict],
    ) -> LLMResponse:
        full_system = f"{self.system_prompt_prefix}\n\n{system_prompt}".strip()
        openai_messages = [{"role": "system", "content": full_system}] + messages

        # Together.ai supports OpenAI-compatible tool calling
        openai_tools = [
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t.get("description", ""),
                    "parameters": t.get("input_schema", {"type": "object", "properties": {}}),
                },
            }
            for t in tools
        ]

        kwargs = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "messages": openai_messages,
        }
        if openai_tools:
            kwargs["tools"] = openai_tools
            kwargs["tool_choice"] = "auto"

        logger.debug("Together request: model=%s", self.model)
        response = self._client.chat.completions.create(**kwargs)

        choice = response.choices[0]
        message = choice.message
        content_text = message.content or ""
        tool_calls = []

        if hasattr(message, "tool_calls") and message.tool_calls:
            for tc in message.tool_calls:
                try:
                    args = json.loads(tc.function.arguments)
                except (json.JSONDecodeError, AttributeError):
                    args = {}
                tool_calls.append({
                    "id": getattr(tc, "id", "unknown"),
                    "name": tc.function.name,
                    "input": args,
                })

        # If no tool calls found, try to parse JSON from content (some models emit JSON)
        if not tool_calls and content_text.strip().startswith("{"):
            try:
                parsed = json.loads(content_text.strip())
                if "tool" in parsed and "input" in parsed:
                    tool_calls.append({
                        "id": "parsed_0",
                        "name": parsed["tool"],
                        "input": parsed["input"],
                    })
                    content_text = ""
            except json.JSONDecodeError:
                pass

        usage = response.usage
        return LLMResponse(
            content=content_text,
            tool_calls=tool_calls,
            model=response.model,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            stop_reason=choice.finish_reason or "stop",
            raw=response,
        )


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def create_client(provider: str, config: dict) -> BaseLLMClient:
    """
    Factory function to create an LLM client by provider name.

    Args:
        provider: One of 'anthropic', 'openai', 'together'
        config: Model config dict from models.yaml

    Returns:
        An initialized LLM client.
    """
    provider = provider.lower()
    clients = {
        "anthropic": AnthropicClient,
        "openai": OpenAIClient,
        "together": TogetherClient,
    }
    if provider not in clients:
        raise ValueError(
            f"Unknown provider '{provider}'. Must be one of: {list(clients.keys())}"
        )
    return clients[provider](config)
