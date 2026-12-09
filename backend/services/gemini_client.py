from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any, TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel

from config import settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


@dataclass
class GeminiRuntime:
    client: genai.Client
    mode: str  # "developer_api" or "vertexai"
    model: str


_CACHED_RUNTIME: GeminiRuntime | None = None
_LAST_PROBE_ERRORS: list[str] = []
_ACTIVE_FAILOVER_MODEL: tuple[str, float] | None = None  # (model_name, expires_epoch)

# Locked primary model from Phase 1 smoke test: gemini-3.5-flash-lite
PRIMARY_MODEL = "gemini-3.5-flash-lite"
FALLBACK_MODELS = ["gemini-3.1-flash-lite", "gemini-3.8-flash"]
CANDIDATE_MODELS = [PRIMARY_MODEL, *FALLBACK_MODELS]

# Pricing per 1M tokens (USD) for auditable telemetry (Gemini Flash-Lite class)
GEMINI_INPUT_PRICE_PER_M = 0.10
GEMINI_OUTPUT_PRICE_PER_M = 0.40


def _is_transient_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(
        code in msg
        for code in ("429", "503", "504", "unavailable", "resource_exhausted", "overloaded", "deadline")
    )


def _init_gemini_client(force_reprobe: bool = False) -> GeminiRuntime:
    """Initialize and cache Gemini client, prioritizing developer_api + gemini-3.5-flash-lite."""
    global _CACHED_RUNTIME, _LAST_PROBE_ERRORS

    if _CACHED_RUNTIME is not None and not force_reprobe:
        return _CACHED_RUNTIME

    api_key = settings.gemini_api_key
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured in backend/.env")

    modes = [("developer_api", False), ("vertexai", True)]
    errors: list[str] = []

    for mode_name, use_vertex in modes:
        for model_name in CANDIDATE_MODELS:
            try:
                client = (
                    genai.Client(vertexai=True, api_key=api_key, http_options=types.HttpOptions(timeout=15_000))
                    if use_vertex
                    else genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=15_000))
                )
                resp = client.models.generate_content(
                    model=model_name,
                    contents="Reply with OK only.",
                    config=types.GenerateContentConfig(
                        temperature=0.0,
                        max_output_tokens=8,
                    ),
                )
                if (resp.text or "").strip():
                    runtime = GeminiRuntime(client=client, mode=mode_name, model=model_name)
                    _CACHED_RUNTIME = runtime
                    _LAST_PROBE_ERRORS = errors
                    logger.info("Gemini runtime locked: mode=%s model=%s", mode_name, model_name)
                    return runtime
                errors.append(f"{mode_name}/{model_name}: empty response")
            except Exception as exc:  # noqa: BLE001
                err_msg = f"{mode_name}/{model_name}: {type(exc).__name__}: {exc}"
                errors.append(err_msg)
                logger.warning("Gemini probe failed: %s", err_msg)

    _LAST_PROBE_ERRORS = errors
    raise RuntimeError("All Gemini client probes failed: " + " | ".join(errors))


def generate_structured_json(
    prompt: str,
    system_instruction: str,
    schema_cls: type[T],
    max_retries: int = 2,
) -> tuple[T, dict[str, Any]]:
    """Call Gemini with strict Pydantic JSON schema, fast 503 model failover, 429 backoff, and token telemetry."""
    global _ACTIVE_FAILOVER_MODEL
    rt = _init_gemini_client()

    lead_model = rt.model
    if _ACTIVE_FAILOVER_MODEL is not None:
        fm, exp = _ACTIVE_FAILOVER_MODEL
        if time.time() < exp:
            lead_model = fm
        else:
            _ACTIVE_FAILOVER_MODEL = None

    models_to_try = [lead_model] + [m for m in CANDIDATE_MODELS if m != lead_model]
    last_exc: Exception | None = None

    for model_name in models_to_try:
        for attempt in range(max_retries + 1):
            try:
                resp = rt.client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        temperature=0.15,
                        response_mime_type="application/json",
                        response_json_schema=schema_cls.model_json_schema(),
                    ),
                )
                raw_text = (resp.text or "").strip()
                if not raw_text:
                    raise ValueError("Empty structured response from Gemini")

                parsed = schema_cls.model_validate_json(raw_text)

                if model_name != rt.model:
                    _ACTIVE_FAILOVER_MODEL = (model_name, time.time() + 180.0)

                usage = getattr(resp, "usage_metadata", None)
                prompt_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
                output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
                total_tokens = int(getattr(usage, "total_token_count", 0) or (prompt_tokens + output_tokens))
                gemini_cost = (
                    (prompt_tokens / 1_000_000) * GEMINI_INPUT_PRICE_PER_M
                    + (output_tokens / 1_000_000) * GEMINI_OUTPUT_PRICE_PER_M
                )

                return parsed, {
                    "model_used": model_name,
                    "client_mode": rt.mode,
                    "prompt_tokens": prompt_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": total_tokens,
                    "gemini_cost_usd": round(gemini_cost, 6),
                }
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                err_lower = str(exc).lower()
                is_503_or_timeout = any(k in err_lower for k in ("503", "unavailable", "overloaded", "timed out"))
                # Fast failover on 503/timeout: retry at most once (0.6s), then switch to healthy fallback model
                allowed_retries = 1 if is_503_or_timeout else max_retries
                if _is_transient_error(exc) and attempt < allowed_retries:
                    delay = 0.6 if is_503_or_timeout else 1.5 * (2**attempt)
                    logger.warning(
                        "Transient Gemini error on %s (attempt %d/%d), retrying in %.1fs: %s",
                        model_name,
                        attempt + 1,
                        allowed_retries + 1,
                        delay,
                        exc,
                    )
                    time.sleep(delay)
                    continue
                logger.warning("Gemini call failed on %s, failing over: %s", model_name, exc)
                break

    raise RuntimeError(f"Gemini structured generation failed: {last_exc}")


def get_gemini_status() -> dict[str, Any]:
    if not settings.gemini_api_key:
        return {"status": "not_configured", "mode": None, "model": None}
    try:
        rt = _init_gemini_client()
        return {"status": "connected", "mode": rt.mode, "model": rt.model}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "mode": None, "model": None, "detail": str(exc)}
