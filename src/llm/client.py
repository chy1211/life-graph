"""Multi-provider OpenAI-compatible LLM client for Life Graph."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from src.config import Config, ProviderConfig, load_config


class LLMError(RuntimeError):
    """Raised when one or all models in a fallback chain fail."""


@dataclass
class LLMResult:
    text: str
    spec: str
    provider: str
    model: str
    seconds: float
    usage: dict[str, Any] = field(default_factory=dict)


class LLMClient:
    def __init__(self, config: Config | None = None):
        self.config = config or load_config()

    def _headers(self, prov: ProviderConfig) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "life-graph/1.0",
        }
        if prov.api_key:
            headers["Authorization"] = f"Bearer {prov.api_key}"
        return headers

    def _parse_sse(self, resp) -> tuple[str, dict[str, Any]]:
        parts: list[str] = []
        usage: dict[str, Any] = {}
        for raw_line in resp:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line or not line.startswith("data:"):
                continue
            data_str = line[5:].strip()
            if data_str == "[DONE]":
                break
            try:
                chunk = json.loads(data_str)
            except ValueError:
                continue
            if isinstance(chunk.get("usage"), dict):
                usage = chunk["usage"]
            choices = chunk.get("choices") or []
            if not choices:
                continue
            delta = choices[0].get("delta") or {}
            content = delta.get("content")
            if isinstance(content, str):
                parts.append(content)
        return "".join(parts), usage

    def _call_once(
        self,
        prov: ProviderConfig,
        model_id: str,
        messages: list[dict[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout: int | None = None,
        stream: bool | None = None,
        response_format: dict[str, Any] | None = None,
        extra_body: dict[str, Any] | None = None,
    ) -> tuple[str, dict[str, Any]]:
        use_stream = prov.stream if stream is None else stream
        req_timeout = timeout or prov.timeout or 300
        url = f"{prov.base_url}/chat/completions"

        body: dict[str, Any] = {"model": model_id, "messages": messages}
        if temperature is not None and not prov.no_temperature:
            body["temperature"] = temperature
        if max_tokens is not None:
            body["max_tokens"] = max_tokens
        if use_stream:
            body["stream"] = True
        if response_format is not None:
            body["response_format"] = response_format
        if prov.extra_body:
            body.update(prov.extra_body)
        if extra_body:
            body.update(extra_body)

        req = urllib.request.Request(
            url,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers=self._headers(prov),
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=req_timeout) as resp:
                if use_stream:
                    return self._parse_sse(resp)
                payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as err:
            err_text = err.read().decode("utf-8", errors="replace")[:500]
            if err.code == 400 and "temperature" in body and "temperature" in err_text.lower():
                return self._call_once(
                    prov, model_id, messages,
                    temperature=None, max_tokens=max_tokens, timeout=timeout,
                    stream=stream, response_format=response_format, extra_body=extra_body,
                )
            raise LLMError(f"HTTP {err.code} from {prov.name}/{model_id}: {err_text}") from err
        except Exception as exc:
            raise LLMError(f"Request error from {prov.name}/{model_id}: {exc}") from exc

        choices = payload.get("choices") or []
        if not choices:
            raise LLMError(f"Empty choices from {prov.name}/{model_id}")
        msg = choices[0].get("message") or {}
        content = msg.get("content")
        if isinstance(content, list):
            content = "".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
        text = (content or "").strip()
        if not text:
            raise LLMError(f"Empty response text from {prov.name}/{model_id}")
        return text, dict(payload.get("usage") or {})

    def call_model(
        self,
        spec: str,
        messages: list[dict[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout: int | None = None,
        stream: bool | None = None,
        response_format: dict[str, Any] | None = None,
        extra_body: dict[str, Any] | None = None,
    ) -> LLMResult:
        prov, model_id = self.config.resolve_provider_model(spec)
        t0 = time.monotonic()
        text, usage = self._call_once(
            prov, model_id, messages,
            temperature=temperature, max_tokens=max_tokens, timeout=timeout,
            stream=stream, response_format=response_format, extra_body=extra_body,
        )
        return LLMResult(
            text=text,
            spec=spec,
            provider=prov.name,
            model=model_id,
            seconds=round(time.monotonic() - t0, 2),
            usage=usage,
        )

    def call_stage(
        self,
        stage: str,
        messages: list[dict[str, Any]],
        *,
        models: list[str] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout: int | None = None,
        stream: bool | None = None,
        response_format: dict[str, Any] | None = None,
        extra_body: dict[str, Any] | None = None,
    ) -> LLMResult:
        chain = models if models is not None else self.config.get_stage_models(stage)
        if not chain:
            raise LLMError(f"階段 '{stage}' 未設定任何可用模型。")
        errors: list[str] = []
        for spec in chain:
            try:
                return self.call_model(
                    spec, messages,
                    temperature=temperature, max_tokens=max_tokens, timeout=timeout,
                    stream=stream, response_format=response_format, extra_body=extra_body,
                )
            except Exception as exc:
                errors.append(f"{spec}: {exc}")
        raise LLMError(f"階段 '{stage}' 所有模型皆失敗：\n  - " + "\n  - ".join(errors))

    def list_models(self, provider_name: str | None = None, timeout: int = 15) -> list[str]:
        targets = (
            [self.config.providers[provider_name]]
            if provider_name and provider_name in self.config.providers
            else list(self.config.providers.values())
        )
        out: list[str] = []
        for prov in targets:
            if not prov.base_url:
                continue
            is_local = any(h in prov.base_url for h in ("127.0.0.1", "localhost"))
            if not prov.api_key and not is_local:
                continue
            req = urllib.request.Request(
                f"{prov.base_url}/models",
                headers=self._headers(prov),
                method="GET",
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    payload = json.loads(resp.read().decode("utf-8", errors="replace"))
                for item in payload.get("data") or []:
                    mid = item.get("id") if isinstance(item, dict) else None
                    if mid:
                        out.append(f"{prov.name}/{mid}")
            except Exception:
                continue
        return sorted(set(out))

    def test_model(self, spec: str, timeout: int = 30) -> dict[str, Any]:
        try:
            res = self.call_model(
                spec,
                [{"role": "user", "content": "請只回覆 OK"}],
                max_tokens=16,
                timeout=timeout,
            )
            return {"ok": True, "spec": spec, "seconds": res.seconds, "reply": res.text[:80]}
        except Exception as exc:
            return {"ok": False, "spec": spec, "error": str(exc)}


def get_client(config: Config | None = None) -> LLMClient:
    return LLMClient(config=config)
