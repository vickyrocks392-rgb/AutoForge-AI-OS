"""
Base provider adapter abstraction for AI Infrastructure (Phase 17).

Provides common request normalization, prompt/message formatting,
streaming primitives, token accounting, error handling, and structured JSON parsing.
"""

from __future__ import annotations

import abc
import asyncio
import json
import logging
import re
import time
from typing import Any, AsyncIterator, Callable, Dict, List, Optional, Union

from autoforge_ai_infrastructure.errors import (
    ExecutionFailedError,
    ExecutionTimeoutError,
    ModelUnavailableError,
    ProviderUnavailableError,
)
from autoforge_ai_infrastructure.execution import ExecutionRequest, ExecutionTarget
from autoforge_ai_infrastructure.interfaces import ModelExecutor

logger = logging.getLogger(__name__)

UNAVAILABLE = "UNAVAILABLE"


def _escape_control_chars_in_strings(text: str) -> str:
    """Escape raw unescaped control chars (\\n, \\r, \\t) inside JSON string literals."""
    out: list[str] = []
    in_string = False
    escaped = False
    for ch in text:
        if escaped:
            out.append(ch)
            escaped = False
            continue
        if ch == "\\" and in_string:
            out.append(ch)
            escaped = True
            continue
        if ch == '"':
            in_string = not in_string
            out.append(ch)
            continue
        if in_string:
            if ch == "\n":
                out.append("\\n")
                continue
            if ch == "\r":
                out.append("\\r")
                continue
            if ch == "\t":
                out.append("\\t")
                continue
        out.append(ch)
    return "".join(out)


def _strip_trailing_commas(text: str) -> str:
    """Remove trailing commas before '}' or ']' outside JSON string literals."""
    out: list[str] = []
    in_string = False
    escaped = False
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if escaped:
            out.append(ch)
            escaped = False
            i += 1
            continue
        if ch == "\\" and in_string:
            out.append(ch)
            escaped = True
            i += 1
            continue
        if ch == '"':
            in_string = not in_string
            out.append(ch)
            i += 1
            continue
        if not in_string and ch == ",":
            j = i + 1
            while j < n and text[j] in " \t\r\n":
                j += 1
            if j < n and text[j] in "}]":
                i += 1
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def _scan_json_candidates(text: str) -> list[Union[dict, list]]:
    """Deterministically scan for valid JSON objects/arrays using JSONDecoder.raw_decode."""
    decoder = json.JSONDecoder()
    results: list[Union[dict, list]] = []
    idx = 0
    n = len(text)
    while idx < n:
        brace = text.find("{", idx)
        bracket = text.find("[", idx)
        if brace == -1 and bracket == -1:
            break
        if brace == -1:
            start = bracket
        elif bracket == -1:
            start = brace
        else:
            start = min(brace, bracket)
        try:
            parsed, end_idx = decoder.raw_decode(text, start)
            if isinstance(parsed, (dict, list)):
                results.append(parsed)
                idx = end_idx
                continue
        except json.JSONDecodeError:
            pass
        idx = start + 1
    return results


def _extract_fence_blocks(text: str) -> list[str]:
    """Extract markdown fenced code blocks, preferring line-anchored closing fences."""
    blocks: list[str] = []
    # Line-anchored fences avoid prematurely closing on backticks inside JSON strings
    line_fence = re.compile(
        r"(?m)^[ \t]*```(?:json)?[ \t]*\r?\n([\s\S]*?)^[ \t]*```[ \t]*$"
    )
    for m in line_fence.finditer(text):
        candidate = m.group(1).strip()
        if candidate:
            blocks.append(candidate)
    if not blocks:
        inline_fence = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```", re.IGNORECASE)
        for m in inline_fence.finditer(text):
            candidate = m.group(1).strip()
            if candidate:
                blocks.append(candidate)
    return blocks


def extract_all_json_payloads(text: str) -> list[Union[dict, list]]:
    """
    Deterministically extract all valid JSON objects/arrays from LLM-generated text.
    Handles direct JSON, markdown code fences, leading/trailing prose (even containing
    braces), multiple JSON objects, and bounded safe recovery (unescaped control chars
    inside strings and trailing commas). Never fabricates missing/truncated structures.
    """
    if not text or not isinstance(text, str):
        return []

    cleaned = text.strip()
    if not cleaned:
        return []

    # 1. Direct parse of full cleaned string
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, (dict, list)):
            return [parsed]
    except json.JSONDecodeError:
        pass

    # 2. Fenced code blocks (exact or scanned)
    for block in _extract_fence_blocks(cleaned):
        try:
            parsed = json.loads(block)
            if isinstance(parsed, (dict, list)):
                return [parsed]
        except json.JSONDecodeError:
            scanned = _scan_json_candidates(block)
            if scanned:
                return scanned
            repaired_block = _strip_trailing_commas(_escape_control_chars_in_strings(block))
            scanned_repaired = _scan_json_candidates(repaired_block)
            if scanned_repaired:
                return scanned_repaired

    # 3. Raw decode scan across the full text (handles multiple JSON objects and prose with braces)
    scanned = _scan_json_candidates(cleaned)
    if scanned:
        return scanned

    # 4. Bounded safe recovery: escape raw control chars in strings + strip trailing commas
    repaired = _strip_trailing_commas(_escape_control_chars_in_strings(cleaned))
    if repaired != cleaned:
        try:
            parsed = json.loads(repaired)
            if isinstance(parsed, (dict, list)):
                return [parsed]
        except json.JSONDecodeError:
            pass
        scanned_repaired = _scan_json_candidates(repaired)
        if scanned_repaired:
            return scanned_repaired

    return []


def extract_json_payload(text: str) -> Optional[Union[dict, list]]:
    """
    Robustly extract and parse JSON payload from LLM generated text.
    Handles Markdown code fences (```json ... ```), raw JSON objects/arrays,
    leading/trailing commentary, multiple JSON objects, and bounded syntax recovery.
    """
    payloads = extract_all_json_payloads(text)
    if not payloads:
        return None
    for p in payloads:
        if isinstance(p, dict) and ("file_edits" in p or "files" in p):
            return p
    return payloads[0]


class BaseProviderAdapter(abc.ABC, ModelExecutor):
    """
    Abstract base provider adapter for local and cloud model execution.
    """

    def __init__(
        self,
        provider_id: str,
        *,
        default_timeout_seconds: float = 60.0,
        model_tag_map: Optional[Dict[str, str]] = None,
    ) -> None:
        self._provider_id = provider_id
        self._default_timeout_seconds = default_timeout_seconds
        self._model_tag_map = dict(model_tag_map or {})

    @property
    def provider_id(self) -> str:
        return self._provider_id

    def resolve_model_tag(self, model_id: str) -> str:
        """Map canonical model id to provider-specific model tag/name."""
        return self._model_tag_map.get(model_id, model_id)

    def register_model_alias(self, canonical_model_id: str, provider_model_tag: str) -> None:
        """Register a model tag mapping."""
        self._model_tag_map[canonical_model_id] = provider_model_tag

    def normalize_messages(self, request: ExecutionRequest) -> list[dict[str, str]]:
        """
        Normalize payload from ExecutionRequest into standard chat messages format:
        [{"role": "system", "content": "..."}, {"role": "user", "content": "..."}]
        """
        payload = request.payload or {}
        if "payload" in payload and isinstance(payload["payload"], dict) and any(
            k in payload["payload"] for k in ("prompt", "messages", "task", "system", "context")
        ):
            payload = payload["payload"]

        # 1. If explicit messages list is provided
        if "messages" in payload and isinstance(payload["messages"], list):
            return [
                {"role": str(m.get("role", "user")), "content": str(m.get("content", ""))}
                for m in payload["messages"]
                if isinstance(m, dict)
            ]

        messages: list[dict[str, str]] = []

        # 2. System prompt
        system_prompt = payload.get("system") or payload.get("system_prompt")
        if system_prompt:
            messages.append({"role": "system", "content": str(system_prompt)})

        # 3. Context / Task prompt
        prompt = payload.get("prompt")
        task = payload.get("task")
        context = payload.get("context")
        plan = payload.get("plan")
        evidence = payload.get("evidence")
        diagnosis = payload.get("diagnosis")

        if prompt:
            messages.append({"role": "user", "content": str(prompt)})
        elif task:
            parts = [f"Task: {task}"]
            if plan:
                parts.append(f"Plan:\n{plan}")
            if evidence:
                parts.append(f"Failure Evidence:\n{json.dumps(evidence, indent=2)}")
            if diagnosis:
                parts.append(f"Diagnosis Report:\n{json.dumps(diagnosis, indent=2)}")
            if context:
                parts.append(f"Context:\n{context}")
            messages.append({"role": "user", "content": "\n\n".join(parts)})
        elif context:
            messages.append({"role": "user", "content": str(context)})
        else:
            messages.append({"role": "user", "content": ""})

        return messages

    def extract_prompt_text(self, request: ExecutionRequest) -> str:
        """Convert normalized messages into a single text prompt."""
        messages = self.normalize_messages(request)
        return "\n\n".join(
            f"[{msg['role'].upper()}]: {msg['content']}" if msg["role"] != "user" else msg["content"]
            for msg in messages
            if msg.get("content")
        )

    @abc.abstractmethod
    async def execute(
        self,
        request: ExecutionRequest,
        target: ExecutionTarget,
    ) -> dict[str, Any]:
        """
        Execute request against target. Returns output dict satisfying ExecutionResult.output contract.
        """
        raise NotImplementedError

    async def stream(
        self,
        request: ExecutionRequest,
        target: ExecutionTarget,
    ) -> AsyncIterator[str]:
        """
        Stream output tokens for request against target.
        Default implementation yields the complete execution output once if streaming is not overridden.
        """
        res = await self.execute(request, target)
        content = res.get("content") or ""
        yield content
