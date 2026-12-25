from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from typing import Any

from .config import LLMProvider


def extract_json_object(raw_text: str) -> dict[str, Any]:
    cleaned = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.S | re.I).strip()

    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, flags=re.S | re.I)
    if fence:
        cleaned = fence.group(1).strip()

    for strict in (True, False):
        try:
            parsed = json.loads(cleaned, strict=strict)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        snippet = cleaned[start : end + 1]
        for strict in (True, False):
            try:
                parsed = json.loads(snippet, strict=strict)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass

    raise ValueError(
        f"Model output is not a valid JSON object (len={len(cleaned)}): "
        f"HEAD={cleaned[:200]!r} ... TAIL={cleaned[-200:]!r}"
    )


def _call_provider(
    provider: LLMProvider,
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float = 0.7,
    max_tokens: int = 8192,
    retries: int = 2,
) -> str:
    if not provider.api_key:
        raise RuntimeError(f"Missing API key for provider '{provider.name}'")

    url = f"{provider.base_url}/chat/completions"
    headers = {
        "Authorization": f"Bearer {provider.api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "toutiao-cloud-agent/1.0",
    }
    if "models.github.ai" in provider.base_url:
        headers["Accept"] = "application/vnd.github+json"
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    payload = json.dumps(
        {
            "model": provider.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
    ).encode("utf-8")

    last_err: Exception | None = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                raw_body = resp.read().decode("utf-8", errors="replace")
                if not raw_body.strip():
                    raise RuntimeError(f"Empty HTTP {resp.status} body from {url}")
                try:
                    data = json.loads(raw_body)
                except json.JSONDecodeError as je:
                    raise RuntimeError(f"Non-JSON HTTP {resp.status} response: {raw_body[:200]}") from je
            choice = data["choices"][0]
            content = choice["message"]["content"]
            finish_reason = choice.get("finish_reason")
            if finish_reason == "length":
                print(f"[llm_client] warning: {provider.model} hit max_tokens={max_tokens} (finish_reason=length)")
            if not content:
                raise RuntimeError("Empty content returned by LLM")
            return content
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:300]
            last_err = RuntimeError(f"HTTP {exc.code}: {err_body}")
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(3 * (attempt + 1))
                continue
            break
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"Provider '{provider.name}' ({provider.model}) failed: {last_err}")


def generate_structured_json(
    providers: list[LLMProvider],
    *,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.7,
    max_tokens: int = 4096,
) -> tuple[dict[str, Any], str]:
    if not providers:
        raise RuntimeError("No LLM provider configured (set LLM_API_KEY or GITHUB_TOKEN)")

    errors: list[str] = []
    for provider in providers:
        try:
            raw = _call_provider(
                provider,
                system_prompt,
                user_prompt,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return extract_json_object(raw), f"{provider.name}:{provider.model}"
        except Exception as exc:
            errors.append(str(exc))
            print(f"[llm_client] {exc}")

    raise RuntimeError("All LLM providers failed:\n" + "\n".join(errors))
