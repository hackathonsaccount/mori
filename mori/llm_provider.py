"""Configurable language-model provider abstraction for MORI 3.0.

Language models are optional *interpretation and hypothesis* providers.  They

never decide whether a discovery is verified and are never called from the

deterministic verification path.  Every failure degrades to an explicit

unavailable result so offline discovery keeps working.

Security notes:

* API keys are read only from environment variables and are never returned in

  availability payloads, logs, benchmark artifacts or error strings.

* Only OpenAI-compatible chat-completion endpoints and a local Ollama endpoint

  are supported.  No vendor SDK is required.

"""

from __future__ import annotations

import json

import os

import time

import urllib.error

import urllib.request

from dataclasses import dataclass, field

from typing import Any

from . import __version__

# Approximate public list prices (USD per 1M tokens, input / output).  These are

# estimates stored with every call; unknown models report cost as unavailable.

_PRICING: dict[str, tuple[float, float]] = {
    "deepseek-chat": (0.27, 1.10),
    "deepseek-reasoner": (0.55, 2.19),
    "deepseek-v3": (0.27, 1.10),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
}


def _scrub(text: str, secret: str | None) -> str:

    if secret:
        text = text.replace(secret, "[redacted]")

    return text[:500]


@dataclass
class LLMGeneration:
    ok: bool

    provider: str

    model: str

    text: str = ""

    wall_ms: float = 0.0

    prompt_tokens: int | None = None

    completion_tokens: int | None = None

    total_tokens: int | None = None

    estimated_cost_usd: float | None = None

    cost_note: str = "estimated from published list prices; not a billed amount"

    error: str | None = None

    finish_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:

        return {
            "ok": self.ok,
            "provider": self.provider,
            "model": self.model,
            "text": self.text,
            "wall_ms": self.wall_ms,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "estimated_cost_usd": self.estimated_cost_usd,
            "cost_note": self.cost_note,
            "error": self.error,
            "finish_reason": self.finish_reason,
        }


@dataclass
class LLMClient:
    provider: str | None = None

    model: str | None = None

    base_url: str | None = None

    api_key: str | None = None

    timeout_s: float = 60.0

    max_tokens: int = 1200

    temperature: float = 0.0

    # Stable pseudonymous identifier; never put an email or direct identity here.
    safety_identifier: str | None = None

    calls: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:

        if self.safety_identifier is None:
            self.safety_identifier = (
                os.environ.get("MORI_LLM_SAFETY_IDENTIFIER") or None
            )
        if self.provider is None:
            self.provider = (
                (os.environ.get("MORI_LLM_PROVIDER") or "auto").strip().lower()
            )

        if self.provider == "auto":
            if os.environ.get("DEEPSEEK_API_KEY"):
                self.provider = "deepseek"

            elif os.environ.get("MORI_LLM_API_KEY") and os.environ.get(
                "MORI_LLM_BASE_URL"
            ):
                self.provider = "openai_compatible"

            elif os.environ.get("MORI_LLM_PROVIDER") == "ollama" or os.environ.get(
                "OLLAMA_HOST"
            ):
                self.provider = "ollama"

            else:
                self.provider = "unconfigured"

        if self.provider == "deepseek":
            self.model = (
                self.model
                or os.environ.get("MORI_LLM_MODEL")
                or os.environ.get("DEEPSEEK_MODEL")
                or "deepseek-chat"
            )

            self.base_url = (
                self.base_url
                or os.environ.get("MORI_LLM_BASE_URL")
                or "https://api.deepseek.com"
            ).rstrip("/")

            self.api_key = self.api_key or os.environ.get("DEEPSEEK_API_KEY")

        elif self.provider == "openai_compatible":
            self.model = (
                self.model or os.environ.get("MORI_LLM_MODEL") or "deepseek-chat"
            )

            self.base_url = (
                self.base_url or os.environ.get("MORI_LLM_BASE_URL") or ""
            ).rstrip("/")

            self.api_key = (
                self.api_key
                or os.environ.get("MORI_LLM_API_KEY")
                or os.environ.get("DEEPSEEK_API_KEY")
            )

        elif self.provider == "ollama":
            self.model = (
                self.model
                or os.environ.get("MORI_LLM_MODEL")
                or os.environ.get("MORI_OLLAMA_MODEL")
                or "qwen3.5:4b"
            )

            self.base_url = (
                self.base_url
                or os.environ.get("OLLAMA_HOST")
                or "http://127.0.0.1:11434"
            ).rstrip("/")

        else:
            self.model = self.model or os.environ.get("MORI_LLM_MODEL") or ""

    # ------------------------------------------------------------------

    def availability(self) -> dict[str, Any]:

        base = {
            "provider": self.provider,
            "model": self.model or None,
            "base_url_configured": bool(self.base_url),
            "api_key_present": bool(self.api_key),
            "api_key_env": "DEEPSEEK_API_KEY"
            if self.provider == "deepseek"
            else ("MORI_LLM_API_KEY" if self.provider == "openai_compatible" else None),
            "verification_authority": "none — deterministic verification engine is authoritative",
            "safety_identifier_configured": bool(self.safety_identifier),
        }

        if self.provider == "unconfigured":
            base.update(
                {
                    "available": False,
                    "reason": "No LLM provider configured. Set DEEPSEEK_API_KEY (optional MORI_LLM_PROVIDER=deepseek) or MORI_LLM_PROVIDER=ollama. Deterministic mode remains active.",
                }
            )

        elif self.provider in ("deepseek", "openai_compatible"):
            if not self.api_key:
                base.update(
                    {
                        "available": False,
                        "reason": f"Provider {self.provider!r} has no API key in the configured environment variable.",
                    }
                )

            elif not self.base_url:
                base.update(
                    {
                        "available": False,
                        "reason": "Provider base URL is not configured.",
                    }
                )

            else:
                base.update({"available": True, "reason": None})

        elif self.provider == "ollama":
            try:
                req = urllib.request.Request(self.base_url + "/api/tags", method="GET")

                with urllib.request.urlopen(req, timeout=2.0) as resp:
                    tags = json.load(resp)

                names = sorted(
                    str(m.get("name"))
                    for m in tags.get("models") or []
                    if m.get("name")
                )

                if self.model in names or any(
                    n.split(":")[0] == str(self.model).split(":")[0] for n in names
                ):
                    base.update({"available": True, "reason": None, "models": names})

                else:
                    base.update(
                        {
                            "available": False,
                            "reason": f"Local Ollama is running but model {self.model!r} is not pulled.",
                            "models": names,
                        }
                    )

            except Exception as exc:  # noqa: BLE001
                base.update(
                    {
                        "available": False,
                        "reason": f"Local Ollama endpoint unreachable: {type(exc).__name__}",
                    }
                )

        else:
            base.update(
                {
                    "available": False,
                    "reason": f"Unsupported LLM provider {self.provider!r}.",
                }
            )

        return base

    # ------------------------------------------------------------------

    def _chat_completions(
        self,
        prompt: str,
        system: str | None,
        json_mode: bool,
        max_tokens: int,
        temperature: float,
        safety_identifier: str | None = None,
    ) -> LLMGeneration:

        messages = []

        if system:
            messages.append({"role": "system", "content": system})

        messages.append({"role": "user", "content": prompt})

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": float(temperature),
            "max_tokens": int(max_tokens),
            "stream": False,
        }

        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        # Optional provider metadata; unsupported providers should leave it unset.
        identifier = safety_identifier or self.safety_identifier
        if identifier:
            payload["safety_identifier"] = identifier

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": f"mori/{__version__}",
        }

        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        req = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )

        started = time.perf_counter()

        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                data = json.load(resp)

        except urllib.error.HTTPError as exc:
            wall = round((time.perf_counter() - started) * 1000.0, 1)

            body = ""

            try:
                body = exc.read().decode("utf-8", errors="replace")

            except Exception:  # noqa: BLE001
                pass

            err = _scrub(f"HTTP {exc.code}: {body or exc.reason}", self.api_key)

            return LLMGeneration(
                ok=False,
                provider=str(self.provider),
                model=str(self.model),
                wall_ms=wall,
                error=err,
            )

        except Exception as exc:  # noqa: BLE001
            wall = round((time.perf_counter() - started) * 1000.0, 1)

            self.calls.append(
                {
                    "ok": False,
                    "provider": str(self.provider),
                    "model": str(self.model),
                    "wall_ms": wall,
                    "error_type": type(exc).__name__,
                }
            )
            return LLMGeneration(
                ok=False,
                provider=str(self.provider),
                model=str(self.model),
                wall_ms=wall,
                error=_scrub(f"{type(exc).__name__}: {exc}", self.api_key),
            )

        wall = round((time.perf_counter() - started) * 1000.0, 1)

        try:
            choice = (data.get("choices") or [])[0]

            text = str((choice.get("message") or {}).get("content") or "")

            finish = choice.get("finish_reason")

        except Exception as exc:  # noqa: BLE001
            self.calls.append(
                {
                    "ok": False,
                    "provider": str(self.provider),
                    "model": str(self.model),
                    "wall_ms": wall,
                    "error_type": "MalformedResponse",
                }
            )
            return LLMGeneration(
                ok=False,
                provider=str(self.provider),
                model=str(self.model),
                wall_ms=wall,
                error=f"Malformed provider response: {type(exc).__name__}",
            )

        usage = data.get("usage") or {}

        pt = (
            usage.get("prompt_tokens")
            if isinstance(usage.get("prompt_tokens"), int)
            else None
        )

        ct = (
            usage.get("completion_tokens")
            if isinstance(usage.get("completion_tokens"), int)
            else None
        )

        tt = (
            usage.get("total_tokens")
            if isinstance(usage.get("total_tokens"), int)
            else (pt + ct if pt is not None and ct is not None else None)
        )

        cost: float | None = None

        model_used = str(data.get("model") or self.model)

        price = _PRICING.get(str(self.model)) or _PRICING.get(model_used)

        if price and pt is not None and ct is not None:
            cost = round((pt * price[0] + ct * price[1]) / 1_000_000.0, 8)

        gen = LLMGeneration(
            ok=True,
            provider=str(self.provider),
            model=model_used,
            text=text,
            wall_ms=wall,
            prompt_tokens=pt,
            completion_tokens=ct,
            total_tokens=tt,
            estimated_cost_usd=cost,
            finish_reason=finish,
        )

        self.calls.append(
            {
                "ok": True,
                "provider": gen.provider,
                "model": gen.model,
                "wall_ms": wall,
                "prompt_tokens": pt,
                "completion_tokens": ct,
                "total_tokens": tt,
                "estimated_cost_usd": cost,
            }
        )

        return gen

    def _ollama(
        self,
        prompt: str,
        system: str | None,
        json_mode: bool,
        max_tokens: int,
        temperature: float,
    ) -> LLMGeneration:

        payload: dict[str, Any] = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "think": False,
            "options": {
                "temperature": float(temperature),
                "num_predict": int(max_tokens),
                "seed": 0,
            },
        }

        if system:
            payload["system"] = system

        if json_mode:
            payload["format"] = "json"

        req = urllib.request.Request(
            self.base_url + "/api/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        started = time.perf_counter()

        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                data = json.load(resp)

        except Exception as exc:  # noqa: BLE001
            wall = round((time.perf_counter() - started) * 1000.0, 1)

            self.calls.append(
                {
                    "ok": False,
                    "provider": "ollama",
                    "model": str(self.model),
                    "wall_ms": wall,
                    "error_type": type(exc).__name__,
                }
            )
            return LLMGeneration(
                ok=False,
                provider="ollama",
                model=str(self.model),
                wall_ms=wall,
                error=_scrub(f"{type(exc).__name__}: {exc}", None),
            )

        wall = round((time.perf_counter() - started) * 1000.0, 1)

        pt = (
            data.get("prompt_eval_count")
            if isinstance(data.get("prompt_eval_count"), int)
            else None
        )

        ct = data.get("eval_count") if isinstance(data.get("eval_count"), int) else None

        gen = LLMGeneration(
            ok=True,
            provider="ollama",
            model=str(data.get("model") or self.model),
            text=str(data.get("response") or ""),
            wall_ms=wall,
            prompt_tokens=pt,
            completion_tokens=ct,
            total_tokens=(pt + ct if pt is not None and ct is not None else None),
            estimated_cost_usd=0.0,
            cost_note="local model; no API charge, compute cost not monetised",
            finish_reason=data.get("done_reason"),
        )

        self.calls.append(
            {
                "ok": True,
                "provider": "ollama",
                "model": gen.model,
                "wall_ms": wall,
                "prompt_tokens": pt,
                "completion_tokens": ct,
                "total_tokens": gen.total_tokens,
                "estimated_cost_usd": 0.0,
            }
        )

        return gen

    def usage_summary(self) -> dict[str, Any]:
        """Summarise this client's in-memory call telemetry (not billing data)."""
        successful = [call for call in self.calls if call.get("ok")]
        known_costs = [
            call["estimated_cost_usd"]
            for call in successful
            if isinstance(call.get("estimated_cost_usd"), (int, float))
        ]
        prompt_tokens = [
            call["prompt_tokens"]
            for call in successful
            if isinstance(call.get("prompt_tokens"), int)
        ]
        completion_tokens = [
            call["completion_tokens"]
            for call in successful
            if isinstance(call.get("completion_tokens"), int)
        ]
        return {
            "calls": len(self.calls),
            "successful_calls": len(successful),
            "failed_calls": len(self.calls) - len(successful),
            "prompt_tokens": sum(prompt_tokens) if prompt_tokens else None,
            "completion_tokens": sum(completion_tokens) if completion_tokens else None,
            "estimated_cost_usd": round(sum(known_costs), 8) if known_costs else None,
            "cost_is_partial": len(known_costs) < len(successful),
            "note": "In-memory estimates only; not provider billing or a durable usage ledger.",
        }

    def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        json_mode: bool = False,
        max_tokens: int | None = None,
        temperature: float | None = None,
        tag: str = "",
        safety_identifier: str | None = None,
    ) -> LLMGeneration:
        avail = self.availability()
        if not avail.get("available"):
            gen = LLMGeneration(
                ok=False,
                provider=str(self.provider),
                model=str(self.model or ""),
                error=str(avail.get("reason") or "provider unavailable"),
            )
            self.calls.append(
                {
                    "ok": False,
                    "provider": str(self.provider),
                    "model": str(self.model or ""),
                    "tag": tag,
                    "error_type": "ProviderUnavailable",
                }
            )
            return gen

        mt = int(max_tokens if max_tokens is not None else self.max_tokens)
        temp = float(self.temperature if temperature is None else temperature)
        # A per-request pseudonymous ID overrides the deployment-level fallback.
        identifier = safety_identifier or self.safety_identifier
        before = len(self.calls)
        if self.provider == "ollama":
            gen = self._ollama(prompt, system, json_mode, mt, temp)
        else:
            gen = self._chat_completions(
                prompt, system, json_mode, mt, temp, safety_identifier=identifier
            )
        if len(self.calls) > before:
            self.calls[-1]["tag"] = tag
        else:
            self.calls.append(
                {
                    "ok": gen.ok,
                    "provider": gen.provider,
                    "model": gen.model,
                    "wall_ms": gen.wall_ms,
                    "tag": tag,
                    "error_type": "UnrecordedCall",
                }
            )
        return gen

    def complete_json(
        self,
        prompt: str,
        *,
        system: str | None = None,
        max_tokens: int | None = None,
        tag: str = "",
        safety_identifier: str | None = None,
    ) -> tuple[Any | None, LLMGeneration]:
        gen = self.complete(
            prompt,
            system=system,
            json_mode=True,
            max_tokens=max_tokens,
            tag=tag,
            safety_identifier=safety_identifier,
        )

        if not gen.ok:
            return None, gen

        obj, err = parse_json_object(gen.text)

        if obj is None:
            return None, LLMGeneration(
                ok=False,
                provider=gen.provider,
                model=gen.model,
                text=gen.text,
                wall_ms=gen.wall_ms,
                prompt_tokens=gen.prompt_tokens,
                completion_tokens=gen.completion_tokens,
                total_tokens=gen.total_tokens,
                estimated_cost_usd=gen.estimated_cost_usd,
                error=f"Model did not return a JSON object: {err}",
            )

        return obj, gen


def parse_json_object(text: str) -> tuple[dict[str, Any] | None, str | None]:
    """Extract a JSON object from model text, tolerating one fenced block."""

    raw = (text or "").strip()

    if not raw:
        return None, "empty response"

    if raw.startswith("```"):
        lines = raw.splitlines()

        if lines and lines[0].startswith("```"):
            lines = lines[1:]

        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]

        raw = "\n".join(lines).strip()

    try:
        obj = json.loads(raw)

    except Exception as exc:  # noqa: BLE001
        start, end = raw.find("{"), raw.rfind("}")

        if start >= 0 and end > start:
            try:
                obj = json.loads(raw[start : end + 1])

            except Exception:  # noqa: BLE001
                return None, f"invalid JSON ({type(exc).__name__})"

        else:
            return None, f"invalid JSON ({type(exc).__name__})"

    if not isinstance(obj, dict):
        return None, "JSON value is not an object"

    return obj, None


def provider_status() -> dict[str, Any]:
    """Public, secret-free status for health/UI endpoints."""

    return LLMClient().availability()


__all__ = ["LLMClient", "LLMGeneration", "parse_json_object", "provider_status"]
