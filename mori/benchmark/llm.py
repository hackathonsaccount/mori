"""Minimal local Ollama client for the LLM baselines.

Only a local Ollama endpoint is ever contacted. No paid or remote API is used.
If Ollama is missing, the configured model is not pulled, or a generation fails
(for example because the runner runs out of memory on this machine), the
baselines report themselves as unavailable with the real error message; they
are never replaced with invented outputs.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

DEFAULT_HOST = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
DEFAULT_MODEL = os.environ.get("MORI_OLLAMA_MODEL", "qwen3.5:4b")
DEFAULT_NUM_CTX = int(os.environ.get("MORI_OLLAMA_NUM_CTX", "4096"))


@dataclass
class Generation:
    ok: bool
    text: str = ""
    wall_ms: float = 0.0
    model: str = DEFAULT_MODEL
    error: str | None = None
    eval_count: int | None = None
    prompt_eval_count: int | None = None
    done_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "text": self.text,
            "wall_ms": self.wall_ms,
            "model": self.model,
            "error": self.error,
            "eval_count": self.eval_count,
            "prompt_eval_count": self.prompt_eval_count,
            "done_reason": self.done_reason,
        }


@dataclass
class OllamaClient:
    host: str = DEFAULT_HOST
    model: str = DEFAULT_MODEL
    num_ctx: int = DEFAULT_NUM_CTX
    timeout_s: float = 300.0
    calls: list[dict[str, Any]] = field(default_factory=list)

    def _get(self, path: str, timeout: float = 5.0) -> Any:
        req = urllib.request.Request(self.host + path, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.load(resp)

    def _post(self, path: str, payload: dict[str, Any], timeout: float) -> Any:
        req = urllib.request.Request(
            self.host + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.load(resp)

    def list_models(self) -> tuple[bool, list[dict[str, Any]], str | None]:
        try:
            data = self._get("/api/tags")
        except Exception as exc:  # noqa: BLE001
            return False, [], f"Ollama endpoint unreachable at {self.host}: {type(exc).__name__}: {exc}"
        models = data.get("models") or []
        return True, models, None

    def model_info(self) -> dict[str, Any] | None:
        ok, models, _ = self.list_models()
        if not ok:
            return None
        for m in models:
            names = {m.get("name"), m.get("model")}
            if self.model in names or any(n and n.split(":")[0] == self.model for n in names if isinstance(n, str)):
                return {
                    "name": m.get("name"),
                    "digest": m.get("digest"),
                    "size_bytes": m.get("size"),
                    "family": (m.get("details") or {}).get("family"),
                    "parameter_size": (m.get("details") or {}).get("parameter_size"),
                    "quantization_level": (m.get("details") or {}).get("quantization_level"),
                    "runner": m.get("runner") or (m.get("details") or {}).get("runner"),
                }
        return None

    def availability(self) -> dict[str, Any]:
        ok, models, err = self.list_models()
        info = self.model_info() if ok else None
        if not ok:
            return {"available": False, "reason": err, "host": self.host, "model": self.model, "models": []}
        names = sorted({str(m.get("name")) for m in models if m.get("name")})
        if info is None:
            return {
                "available": False,
                "reason": f"model {self.model!r} is not pulled on the local Ollama at {self.host} (available: {', '.join(names) or 'none'})",
                "host": self.host,
                "model": self.model,
                "models": names,
            }
        return {"available": True, "reason": None, "host": self.host, "model": self.model, "model_info": info, "models": names}

    def generate(
        self,
        prompt: str,
        *,
        system: str | None = None,
        json_format: bool | dict[str, Any] = False,
        num_predict: int = 320,
        seed: int = 0,
        temperature: float = 0.0,
        tag: str = "",
    ) -> Generation:
        """One deterministic generation through /api/generate."""
        payload: dict[str, Any] = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "think": False,
            "options": {
                "temperature": temperature,
                "seed": seed,
                "num_ctx": self.num_ctx,
                "num_predict": num_predict,
                "top_k": 1 if temperature == 0 else 40,
            },
            "keep_alive": "5m",
        }
        if system:
            payload["system"] = system
        if json_format is True:
            payload["format"] = "json"
        elif isinstance(json_format, dict):
            payload["format"] = json_format
        started = time.perf_counter()
        try:
            try:
                data = self._post("/api/generate", payload, timeout=self.timeout_s)
            except urllib.error.HTTPError as exc:
                body = ""
                try:
                    body = exc.read().decode("utf-8", errors="replace")[:300]
                except Exception:  # noqa: BLE001
                    pass
                # Older Ollama builds may not understand the ``think`` flag; retry once without it.
                if exc.code == 400 and "think" in body:
                    payload.pop("think", None)
                    data = self._post("/api/generate", payload, timeout=self.timeout_s)
                else:
                    wall = round((time.perf_counter() - started) * 1000.0, 1)
                    err = f"Ollama HTTP {exc.code}: {body or exc.reason}"
                    self.calls.append({"tag": tag, "ok": False, "wall_ms": wall, "error": err, "model": self.model})
                    return Generation(ok=False, wall_ms=wall, model=self.model, error=err)
            wall = round((time.perf_counter() - started) * 1000.0, 1)
            text = str(data.get("response") or "")
            gen = Generation(
                ok=True,
                text=text,
                wall_ms=wall,
                model=str(data.get("model") or self.model),
                eval_count=data.get("eval_count"),
                prompt_eval_count=data.get("prompt_eval_count"),
                done_reason=data.get("done_reason"),
            )
            self.calls.append(
                {
                    "tag": tag,
                    "ok": True,
                    "wall_ms": wall,
                    "model": gen.model,
                    "prompt_eval_count": gen.prompt_eval_count,
                    "eval_count": gen.eval_count,
                    "num_ctx": self.num_ctx,
                }
            )
            return gen
        except Exception as exc:  # noqa: BLE001
            wall = round((time.perf_counter() - started) * 1000.0, 1)
            err = f"{type(exc).__name__}: {exc}"
            self.calls.append({"tag": tag, "ok": False, "wall_ms": wall, "error": err, "model": self.model})
            return Generation(ok=False, wall_ms=wall, model=self.model, error=err)
