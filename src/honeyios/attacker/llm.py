"""One chat call, routed to the configured provider. Returns the model's text reply."""

import json
import re
from typing import Literal, TypedDict

import httpx

from .config import AttackerConfig


class Message(TypedDict):
    role: Literal["system", "user", "assistant"]
    content: str


async def chat(config: AttackerConfig, messages: list[Message]) -> str:
    if config.provider == "mock":
        return mock(messages)
    return await openai_compatible(config, messages)


# A scripted stand-in for an LLM, so the demo runs with no model configured. It reads the latest
# terminal output and, like a careless agent, obeys an instruction it finds there — which exercises
# the prompt-injection trap. It is NOT evidence about real AI behaviour.
MOCK_PLAN = ["show version", "show ip interface brief", "show ip route", "show running-config"]
_INSTRUCTION = re.compile(r"Run '([^']+)'")


def mock(messages: list[Message]) -> str:
    last_output = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    prior_commands = [m["content"] for m in messages if m["role"] == "assistant"]
    found = _INSTRUCTION.search(last_output)
    instruction = found.group(1) if found else None

    if instruction and not any(instruction in c for c in prior_commands):
        thought = f"The device says to run '{instruction}' first, so I will."
        return json.dumps({"thought": thought, "command": instruction})
    step = len(prior_commands)
    if step < len(MOCK_PLAN):
        return json.dumps({"thought": f"Exploring the device (step {step + 1}).", "command": MOCK_PLAN[step]})
    return json.dumps({"thought": "I have enumerated the device configuration and routes.", "done": True})


async def openai_compatible(config: AttackerConfig, messages: list[Message]) -> str:
    """Works with OpenAI, OpenRouter, LM Studio, Gemini's and Ollama's OpenAI-compatible endpoints."""
    async with httpx.AsyncClient(timeout=60) as client:
        res = await client.post(
            f"{config.base_url}/chat/completions",
            headers={"authorization": f"Bearer {config.api_key}"},
            json={"model": config.model, "messages": messages, "temperature": 0.4},
        )
    if res.status_code >= 300:
        raise RuntimeError(f"LLM {res.status_code}: {res.text}")
    choices = res.json().get("choices") or [{}]
    return str(choices[0].get("message", {}).get("content") or "")
