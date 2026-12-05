"""Minimal client for an OpenAI-compatible chat completions endpoint.

No provider SDK: the brief only requires that the three environment variables
are honoured. `--offline` never imports this module and never opens a socket.
"""

import json
import os
import time
from dataclasses import dataclass

import httpx

TIMEOUT_SECONDS = 30.0


class LLMError(RuntimeError):
    pass


@dataclass
class LLMConfig:
    base_url: str
    model: str
    api_key: str
    temperature: float = 0.2

    @classmethod
    def from_env(cls) -> "LLMConfig":
        base_url = (os.environ.get("LLM_BASE_URL") or "").strip().rstrip("/")
        model = (os.environ.get("LLM_MODEL") or "").strip()
        api_key = (os.environ.get("LLM_API_KEY") or "").strip()
        missing = [
            name
            for name, value in (
                ("LLM_BASE_URL", base_url),
                ("LLM_MODEL", model),
                ("LLM_API_KEY", api_key),
            )
            if not value
        ]
        if missing:
            raise LLMError(
                "missing environment variable(s): "
                + ", ".join(missing)
                + ". Set them in .env (see .env.example) or run with --offline."
            )
        return cls(base_url=base_url, model=model, api_key=api_key)


def _endpoint(base_url: str) -> str:
    if base_url.endswith("/chat/completions"):
        return base_url
    return base_url + "/chat/completions"


def chat_json(messages, config: LLMConfig, temperature: float | None = None) -> dict:
    """Send one chat completion and return the parsed JSON object."""
    payload = {
        "model": config.model,
        "messages": messages,
        "temperature": config.temperature if temperature is None else temperature,
    }
    headers = {
        "Authorization": f"Bearer {config.api_key}",
        "Content-Type": "application/json",
    }
    url = _endpoint(config.base_url)

    with httpx.Client(timeout=TIMEOUT_SECONDS) as client:
        # Ask for JSON output first; some servers reject the parameter, so a
        # refusal falls back to plain prompting without it.
        for body in (
            dict(payload, response_format={"type": "json_object"}),
            payload,
        ):
            started = time.perf_counter()
            try:
                response = client.post(url, json=body, headers=headers)
            except httpx.HTTPError as exc:
                raise LLMError(f"request failed: {exc}") from exc
            if response.status_code in (400, 404, 422) and "response_format" in body:
                continue
            if response.status_code >= 400:
                raise LLMError(
                    f"HTTP {response.status_code} from model endpoint: {response.text[:300]}"
                )
            try:
                data = response.json()
            except ValueError as exc:
                raise LLMError("endpoint did not return JSON") from exc
            try:
                content = data["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError) as exc:
                raise LLMError("unexpected chat completion shape") from exc
            return _parse_content(content, time.perf_counter() - started)

    raise LLMError("model endpoint rejected the request")


def _parse_content(content, elapsed) -> dict:
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    if not isinstance(content, str):
        raise LLMError("model returned no text content")
    text = content.strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LLMError(f"model did not return valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise LLMError("model returned JSON that is not an object")
    return parsed
