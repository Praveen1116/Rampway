"""Groq LLM wrapper (OpenAI-compatible SDK) with DPDP PII masking and offline fallback."""

import json
import logging
import os
import re
import time
from collections.abc import Callable
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI

from backend.pii import mask_pii, unmask_pii

load_dotenv()

logger = logging.getLogger("rampway.llm")

_KEY_REDACT_RE = re.compile(
    r"(?:Bearer\s+[A-Za-z0-9._\-]+|\b(?:gsk|sk|pk|re|ntn)_[A-Za-z0-9_\-]{6,})",
    re.IGNORECASE,
)


def _safe_err(exc: Exception) -> str:
    msg = " ".join(str(exc).split())
    msg = _KEY_REDACT_RE.sub("[REDACTED]", msg)
    return f"{type(exc).__name__}: {msg[:180]}"

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
GROQ_MODEL_FAST = os.getenv("GROQ_MODEL_FAST") or "openai/gpt-oss-20b"
GROQ_MODEL_SMART = os.getenv("GROQ_MODEL_SMART") or "openai/gpt-oss-120b"
GROQ_TIMEOUT_SECONDS = 15.0

_PROMPT_SPLIT_SENTINEL = "\n<<<RAMPWAY_PROMPT_BOUNDARY>>>\n"


def _resolve_model(model_tier: str) -> str:
    if model_tier == "smart":
        return (os.getenv("GROQ_MODEL_SMART") or GROQ_MODEL_SMART).strip()
    return (os.getenv("GROQ_MODEL_FAST") or GROQ_MODEL_FAST).strip()


def _get_client() -> OpenAI | None:
    api_key = (os.getenv("GROQ_API_KEY") or "").strip()
    if not api_key:
        return None
    return OpenAI(
        api_key=api_key,
        base_url=GROQ_BASE_URL,
        timeout=GROQ_TIMEOUT_SECONDS,
        max_retries=1,
    )


def _mask_pair(
    system_prompt: str,
    user_prompt: str,
    known_names: list[str] | None,
) -> tuple[str, str, dict[str, str]]:
    """Mask system and user prompts together so placeholder indices stay consistent."""
    combined = f"{system_prompt}{_PROMPT_SPLIT_SENTINEL}{user_prompt}"
    masked_combined, reverse_map = mask_pii(combined, known_names=known_names)
    if _PROMPT_SPLIT_SENTINEL in masked_combined:
        masked_system, masked_user = masked_combined.split(_PROMPT_SPLIT_SENTINEL, 1)
    else:
        masked_system, masked_user = mask_pii(system_prompt, known_names=known_names)[0], masked_combined
    return masked_system, masked_user, reverse_map


def _unmask_recursive(value: Any, reverse_map: dict[str, str]) -> Any:
    if not reverse_map:
        return value
    if isinstance(value, str):
        return unmask_pii(value, reverse_map)
    if isinstance(value, list):
        return [_unmask_recursive(item, reverse_map) for item in value]
    if isinstance(value, dict):
        return {k: _unmask_recursive(v, reverse_map) for k, v in value.items()}
    return value


def _get_fallback_client(primary_model: str) -> tuple[OpenAI, str] | None:
    api_key = (os.getenv("FALLBACK_LLM_API_KEY") or "").strip()
    if not api_key:
        return None
    base_url = (os.getenv("FALLBACK_LLM_BASE_URL") or GROQ_BASE_URL).strip()
    model = (os.getenv("FALLBACK_LLM_MODEL") or primary_model).strip()
    client = OpenAI(
        api_key=api_key,
        base_url=base_url,
        timeout=GROQ_TIMEOUT_SECONDS,
        max_retries=1,
    )
    return client, model


def _build_provider_chain(primary_model: str) -> list[tuple[OpenAI, str, str]]:
    """Build ordered (client, model, mode) list: primary Groq -> optional secondary fallback."""
    chain: list[tuple[OpenAI, str, str]] = []
    primary = _get_client()
    if primary is not None:
        chain.append((primary, primary_model, "groq_live"))
    secondary = _get_fallback_client(primary_model)
    if secondary is not None:
        sec_client, sec_model = secondary
        chain.append((sec_client, sec_model, "fallback_live"))
    return chain


def _strip_code_fences(raw_content: str) -> str:
    """Safely strip leading/trailing markdown code fences (e.g. ```json ... ```)."""
    text = (raw_content or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].lstrip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _parse_structured_json(raw_content: str, json_schema: dict[str, Any]) -> dict[str, Any]:
    cleaned = _strip_code_fences(raw_content)
    parsed = json.loads(cleaned or "{}")
    if not isinstance(parsed, dict):
        raise ValueError("Structured response must be a JSON object")
    required = json_schema.get("required") or []
    for key in required:
        if key not in parsed:
            raise ValueError(f"Missing required JSON field: {key}")
    return parsed


def _call_structured_on_provider(
    client: OpenAI,
    model: str,
    masked_system: str,
    masked_user: str,
    json_schema: dict[str, Any],
    schema_name: str,
    temperature: float,
    allow_json_object_degrade: bool,
) -> dict[str, Any]:
    messages = [
        {"role": "system", "content": masked_system},
        {"role": "user", "content": masked_user},
    ]
    try:
        response = client.chat.completions.create(
            model=model,
            temperature=temperature,
            messages=messages,
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "strict": True,
                    "schema": json_schema,
                },
            },
        )
        choice = response.choices[0] if response.choices else None
        finish_reason = getattr(choice, "finish_reason", None)
        content = ((choice.message.content if choice and choice.message else None) or "").strip()
        if not content:
            logger.warning(
                "LLM structured call returned empty content (model=%s, finish_reason=%s)",
                model,
                finish_reason,
            )
            raise ValueError(f"Empty structured response (finish_reason={finish_reason})")
        return _parse_structured_json(content, json_schema)
    except Exception:
        if not allow_json_object_degrade:
            raise
        # Secondary OpenAI-compatible endpoints may lack strict json_schema; degrade to json_object
        schema_hint = (
            f"{masked_system}\n\nRespond ONLY with a valid JSON object matching this schema:\n"
            f"{json.dumps(json_schema)}"
        )
        response = client.chat.completions.create(
            model=model,
            temperature=temperature,
            messages=[
                {"role": "system", "content": schema_hint},
                {"role": "user", "content": masked_user},
            ],
            response_format={"type": "json_object"},
        )
        choice = response.choices[0] if response.choices else None
        finish_reason = getattr(choice, "finish_reason", None)
        content = ((choice.message.content if choice and choice.message else None) or "").strip()
        if not content:
            logger.warning(
                "LLM structured fallback returned empty content (model=%s, finish_reason=%s)",
                model,
                finish_reason,
            )
            raise ValueError(f"Empty structured response (finish_reason={finish_reason})")
        return _parse_structured_json(content, json_schema)


def _envelope(
    data: Any,
    mode: str,
    model: str,
    masked_prompt: str,
    pii_masked: bool,
    started_at: float,
) -> dict[str, Any]:
    return {
        "data": data,
        "mode": mode,
        "model": model,
        "masked_prompt": masked_prompt,
        "pii_masked": pii_masked,
        "latency_ms": int((time.perf_counter() - started_at) * 1000),
    }


def call_groq_structured(
    system_prompt: str,
    user_prompt: str,
    json_schema: dict[str, Any],
    schema_name: str,
    known_names: list[str] | None = None,
    model_tier: str = "fast",
    fallback_fn: Callable[[str], dict[str, Any]] | None = None,
    temperature: float = 0.1,
) -> dict[str, Any]:
    """Call primary Groq -> optional secondary LLM -> deterministic offline fallback.

    PII masking always runs once before any provider call.
    """
    started = time.perf_counter()
    model = _resolve_model(model_tier)
    masked_system, masked_user, reverse_map = _mask_pair(system_prompt, user_prompt, known_names)
    pii_masked = bool(reverse_map)

    chain = _build_provider_chain(model)
    for client, provider_model, mode in chain:
        try:
            parsed = _call_structured_on_provider(
                client=client,
                model=provider_model,
                masked_system=masked_system,
                masked_user=masked_user,
                json_schema=json_schema,
                schema_name=schema_name,
                temperature=temperature,
                allow_json_object_degrade=(mode == "fallback_live"),
            )
            unmasked = _unmask_recursive(parsed, reverse_map)
            return _envelope(unmasked, mode, provider_model, masked_user, pii_masked, started)
        except Exception as exc:
            # Never expose provider API keys or tracebacks; log reason and fall through cleanly
            logger.warning(
                "LLM structured provider failed (mode=%s, model=%s): %s — falling back",
                mode,
                provider_model,
                _safe_err(exc),
            )
            continue

    fallback_data = fallback_fn(user_prompt) if fallback_fn else {}
    return _envelope(fallback_data, "offline_fallback", model, masked_user, pii_masked, started)


def call_groq_text(
    system_prompt: str,
    user_prompt: str,
    known_names: list[str] | None = None,
    model_tier: str = "fast",
    fallback_fn: Callable[[str], str] | None = None,
    temperature: float = 0.2,
    max_tokens: int = 1024,
) -> dict[str, Any]:
    """Call primary Groq -> optional secondary LLM -> deterministic offline fallback.

    PII masking always runs once before any provider call. Empty/whitespace replies
    are never accepted as live successes.
    """
    started = time.perf_counter()
    model = _resolve_model(model_tier)
    masked_system, masked_user, reverse_map = _mask_pair(system_prompt, user_prompt, known_names)
    pii_masked = bool(reverse_map)

    chain = _build_provider_chain(model)
    for client, provider_model, mode in chain:
        try:
            response = client.chat.completions.create(
                model=provider_model,
                temperature=temperature,
                max_tokens=max_tokens,
                messages=[
                    {"role": "system", "content": masked_system},
                    {"role": "user", "content": masked_user},
                ],
            )
            choice = response.choices[0] if response.choices else None
            finish_reason = getattr(choice, "finish_reason", None)
            raw_content = ((choice.message.content if choice and choice.message else None) or "").strip()
            if not raw_content:
                logger.warning(
                    "LLM text call returned empty content (mode=%s, model=%s, finish_reason=%s) — falling back",
                    mode,
                    provider_model,
                    finish_reason,
                )
                continue
            unmasked = unmask_pii(raw_content, reverse_map).strip()
            if not unmasked:
                logger.warning(
                    "LLM text call became empty after unmasking (mode=%s, model=%s, finish_reason=%s) — falling back",
                    mode,
                    provider_model,
                    finish_reason,
                )
                continue
            return _envelope(unmasked, mode, provider_model, masked_user, pii_masked, started)
        except Exception as exc:
            # Never expose provider API keys or tracebacks; log reason and fall through cleanly
            logger.warning(
                "LLM text provider failed (mode=%s, model=%s): %s — falling back",
                mode,
                provider_model,
                _safe_err(exc),
            )
            continue

    fallback_text = (fallback_fn(user_prompt) if fallback_fn else "").strip()
    return _envelope(fallback_text, "offline_fallback", model, masked_user, pii_masked, started)


if __name__ == "__main__":
    sample_prompt = (
        "Summarize onboarding blocker for Aarav Mehta "
        "(email: aarav.demo@acevector.example, phone: +91-9876543210). "
        "Manager feedback check-in is overdue by 4 days."
    )
    schema = {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "next_action": {"type": "string"},
        },
        "required": ["summary", "next_action"],
        "additionalProperties": False,
    }

    res_struct = call_groq_structured(
        system_prompt="You are Rampway onboarding assistant for Aarav Mehta's manager. Return concise JSON.",
        user_prompt=sample_prompt,
        json_schema=schema,
        schema_name="blocker_summary",
        known_names=["Aarav Mehta"],
        model_tier="fast",
        fallback_fn=lambda _p: {
            "summary": "Manager feedback check-in is overdue by 4 days and blocking Go-Live Readiness.",
            "next_action": "Schedule a 20-minute feedback session today.",
        },
    )

    res_text = call_groq_text(
        system_prompt="You are Rampway Copilot. Reply in 1-2 short sentences.",
        user_prompt=sample_prompt,
        known_names=["Aarav Mehta"],
        model_tier="fast",
        fallback_fn=lambda _p: "Follow up on the overdue manager feedback check-in to unblock Go-Live Readiness.",
    )

    for label, res in [("STRUCTURED", res_struct), ("TEXT", res_text)]:
        assert res["pii_masked"] is True, f"{label}: expected pii_masked=True"
        for raw in ["Aarav Mehta", "aarav.demo@acevector.example", "+91-9876543210"]:
            assert raw.lower() not in res["masked_prompt"].lower(), f"{label}: leaked {raw}"
        assert res["mode"] in ("groq_live", "fallback_live", "offline_fallback")
        assert set(res.keys()) == {"data", "mode", "model", "masked_prompt", "pii_masked", "latency_ms"}
        print(f"[{label}] mode={res['mode']} model={res['model']} pii_masked={res['pii_masked']} latency_ms={res['latency_ms']}")
        print(f"  masked_prompt: {res['masked_prompt']}")
        print(f"  data: {res['data']}")

    print("ALL LLM WRAPPER CHECKS PASSED")

