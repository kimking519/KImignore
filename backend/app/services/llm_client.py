"""OpenAI-compatible async LLM client (DeepSeek / Qwen / Gemini / OpenAI)."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

from app.config import LLMSettings

logger = logging.getLogger(__name__)


class LLMNotConfiguredError(RuntimeError):
    """Raised when cloud LLM API key is empty (triggers graceful offline defer)."""


class LLMTransientError(RuntimeError):
    """Raised on network/rate-limit/5xx failures so worker can retry later."""


class CloudLLMClient:
    """Thin, dependency-free async client for OpenAI-compatible chat completion APIs."""

    def __init__(self, settings: LLMSettings) -> None:
        self.settings = settings

    @property
    def is_configured(self) -> bool:
        return bool(self.settings.enabled and self.settings.api_key and self.settings.api_key.strip())

    def _endpoint(self) -> str:
        base = self.settings.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"

    def _models_endpoint(self) -> str:
        base = self.settings.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            base = base[: -len("/chat/completions")]
        return f"{base}/models"

    async def list_models(self) -> list[str]:
        if not (self.settings.api_key and self.settings.api_key.strip()):
            raise LLMNotConfiguredError("请先填写 API Key")

        headers = {"Authorization": f"Bearer {self.settings.api_key.strip()}"}
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(self._models_endpoint(), headers=headers)
        except (httpx.ConnectError, httpx.TimeoutException, httpx.NetworkError) as exc:
            raise RuntimeError(f"连接模型接口失败: {exc}") from exc

        if resp.status_code >= 400:
            raise RuntimeError(f"获取模型失败 (HTTP {resp.status_code}): {resp.text[:240]}")

        payload = resp.json()
        raw_items = payload.get("data") if isinstance(payload, dict) else payload
        if not isinstance(raw_items, list):
            raise RuntimeError("接口返回的模型列表格式不符合 OpenAI 规范")

        ids: list[str] = []
        seen: set[str] = set()
        for item in raw_items:
            mid = str(item.get("id") if isinstance(item, dict) else item).strip()
            if mid and mid not in seen:
                seen.add(mid)
                ids.append(mid)
        ids.sort()
        return ids

    @staticmethod
    def _extract_json(text: str) -> dict[str, Any]:
        cleaned = text.strip()
        # Strip optional markdown code fences
        fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
        if fence_match:
            cleaned = fence_match.group(1).strip()
        return json.loads(cleaned)

    async def chat_json(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1200,
    ) -> dict[str, Any]:
        content = await self.chat_text(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            max_tokens=max_tokens,
            json_mode=True,
        )
        return self._extract_json(content)

    async def chat_text(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 2000,
        json_mode: bool = False,
    ) -> str:
        if not self.settings.enabled:
            raise LLMNotConfiguredError("AI 功能已在设置中停用")
        if not self.is_configured:
            raise LLMNotConfiguredError("Cloud LLM api_key is not configured")

        payload: dict[str, Any] = {
            "model": self.settings.model,
            "temperature": self.settings.temperature,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {self.settings.api_key.strip()}",
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=self.settings.timeout_seconds) as client:
                resp = await client.post(self._endpoint(), headers=headers, json=payload)
        except (httpx.ConnectError, httpx.TimeoutException, httpx.NetworkError) as exc:
            raise LLMTransientError(f"Network error calling LLM API: {exc}") from exc

        if resp.status_code in (429, 500, 502, 503, 504):
            raise LLMTransientError(f"Transient LLM HTTP {resp.status_code}: {resp.text[:300]}")
        if resp.status_code >= 400:
            raise RuntimeError(f"LLM HTTP {resp.status_code}: {resp.text[:400]}")

        data = resp.json()
        try:
            return str(data["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(f"Unexpected LLM response structure: {data}") from exc
