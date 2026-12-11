"""Groq (openai/gpt-oss-120b) client: tool-calling loop + JSON completions, with status tracking.

Any failure raises LLMError so callers fall back to deterministic rules – the demo never breaks on stage.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Awaitable, Callable

from .config import settings
from .utils import iso, now

log = logging.getLogger("novabank.llm")


class LLMError(Exception):
    pass


class LLMRateLimited(LLMError):
    """Tokens-per-minute quota hit – further calls right now would fail too."""


class LLM:
    def __init__(self) -> None:
        self.client = None
        if settings.llm_enabled:
            from groq import AsyncGroq
            # No silent SDK retries: a long retry-after wait would freeze the demo. We retry short waits ourselves.
            self.client = AsyncGroq(api_key=settings.groq_api_key, timeout=settings.llm_timeout, max_retries=0)
        self.last_ok_at: str | None = None
        self.last_error: str | None = None
        self.calls = 0
        self.failures = 0

    @property
    def available(self) -> bool:
        return self.client is not None

    def status(self) -> dict:
        if not self.available:
            reason = "LLM_DISABLED=1 in backend/.env" if settings.llm_disabled else "No GROQ_API_KEY in backend/.env"
            return {"mode": "fallback", "model": None, "reason": reason, "last_error": None, "calls": 0}
        return {"mode": "groq", "model": settings.groq_model, "reason": None, "last_ok_at": self.last_ok_at,
                "last_error": self.last_error, "calls": self.calls, "failures": self.failures}

    async def _create(self, **kwargs):
        if not self.client:
            raise LLMError("LLM not configured")
        if settings.reasoning_effort:
            kwargs.setdefault("reasoning_effort", settings.reasoning_effort)
        for attempt in (1, 2):
            self.calls += 1
            try:
                resp = await self.client.chat.completions.create(model=settings.groq_model, **kwargs)
                break
            except Exception as exc:  # network, auth, rate-limit, tool_use_failed …
                wait = _retry_after(exc)
                if attempt == 1 and wait is not None and wait <= settings.max_rate_limit_wait:
                    log.info("Groq rate limited – retrying in %.1fs", wait)
                    await asyncio.sleep(wait + 0.2)
                    continue
                if attempt == 1 and _is_tool_format_glitch(exc):
                    log.info("Groq tool-call format glitch – retrying once")
                    continue
                self.failures += 1
                kind = "Rate limit (tokens/minute)" if wait is not None else type(exc).__name__
                self.last_error = f"{kind}: {str(exc)[:200]}"
                log.warning("Groq call failed: %s", self.last_error)
                raise (LLMRateLimited if wait is not None else LLMError)(self.last_error) from exc
        self.last_ok_at = iso(now())
        self.last_error = None
        return resp

    async def json_completion(self, system: str, user: str, *, temperature: float = 0.3,
                              max_tokens: int = 2048) -> dict:
        resp = await self._create(
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={"type": "json_object"}, temperature=temperature, max_completion_tokens=max_tokens)
        return parse_json(resp.choices[0].message.content or "")

    async def run_tools(self, system: str, user: str, tools: list[dict], final_tool: str,
                        execute: Callable[[str, dict], Awaitable[dict] | dict], *, max_steps: int = 8,
                        temperature: float = 0.1) -> tuple[dict, dict]:
        """Agentic loop: the model calls investigation tools until it calls `final_tool`.

        Returns (final_tool_arguments, meta)."""
        messages: list[dict] = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        started = time.perf_counter()
        usage_tokens = 0
        for step in range(max_steps):
            force = step == max_steps - 1
            resp = await self._create(
                messages=messages, tools=tools, temperature=temperature, max_completion_tokens=4096,
                tool_choice={"type": "function", "function": {"name": final_tool}} if force else "auto")
            if getattr(resp, "usage", None):
                usage_tokens += getattr(resp.usage, "total_tokens", 0) or 0
            msg = resp.choices[0].message
            calls = msg.tool_calls or []
            if not calls:
                # Model answered in text – accept it if it is the verdict JSON, otherwise nudge it.
                try:
                    return parse_json(msg.content or ""), _meta(started, step + 1, usage_tokens)
                except LLMError:
                    messages.append({"role": "assistant", "content": msg.content or ""})
                    messages.append({"role": "user", "content": f"Call the {final_tool} tool now with your conclusion."})
                    continue
            messages.append({"role": "assistant", "content": msg.content or "", "tool_calls": [
                {"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments or "{}"}}
                for c in calls]})
            for c in calls:
                try:
                    args = json.loads(c.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                if c.function.name == final_tool:
                    return args, _meta(started, step + 1, usage_tokens)
                result = execute(c.function.name, args)
                if hasattr(result, "__await__"):
                    result = await result
                messages.append({"role": "tool", "tool_call_id": c.id, "content": json.dumps(result, default=str)})
        raise LLMError(f"model did not call {final_tool} within {max_steps} steps")

    async def ping(self) -> dict:
        t = time.perf_counter()
        data = await self.json_completion("Reply with JSON only.", 'Return {"ok": true}.', max_tokens=256)
        return {"ok": bool(data.get("ok")), "latency_ms": int((time.perf_counter() - t) * 1000), "model": settings.groq_model}


def _is_tool_format_glitch(exc: Exception) -> bool:
    text = str(exc)
    return getattr(exc, "status_code", None) == 400 and any(
        s in text for s in ("tool_use_failed", "Tool call validation failed", "json_validate_failed"))


def _retry_after(exc: Exception) -> float | None:
    """Seconds to wait if this is a 429 rate-limit error, else None."""
    if getattr(exc, "status_code", None) != 429:
        return None
    headers = getattr(getattr(exc, "response", None), "headers", None) or {}
    for key, scale in (("retry-after-ms", 0.001), ("retry-after", 1.0)):
        try:
            if headers.get(key) is not None:
                return float(headers.get(key)) * scale
        except (TypeError, ValueError):
            pass
    return 5.0


def _meta(started: float, steps: int, tokens: int) -> dict:
    return {"engine": "groq", "model": settings.groq_model, "llm_ms": int((time.perf_counter() - started) * 1000),
            "llm_round_trips": steps, "tokens": tokens}


def parse_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            raise LLMError("no JSON object in model output")
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise LLMError(f"invalid JSON from model: {exc}") from exc
    if not isinstance(data, dict):
        raise LLMError("model JSON is not an object")
    return data


llm = LLM()
