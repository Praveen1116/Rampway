"""Groq LLM wrapper (OpenAI-compatible SDK) with DPDP PII masking and offline fallback."""

import json
import os
import time
from collections.abc import Callable
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI

from backend.pii import mask_pii, unmask_pii

load_dotenv()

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
    """Call Groq with strict JSON schema output, PII masking, and graceful offline fallback."""
    started = time.perf_counter()
    model = _resolve_model(model_tier)
    masked_system, masked_user, reverse_map = _mask_pair(system_prompt, user_prompt, known_names)
    pii_masked = bool(reverse_map)

    client = _get_client()
    if client is None:
        fallback_data = fallback_fn(user_prompt) if fallback_fn else {}
        return _envelope(fallback_data, "offline_fallback", model, masked_user, pii_masked, started)

    try:
        response = client.chat.completions.create(
            model=model,
            temperature=temperature,
            messages=[
                {"role": "system", "content": masked_system},
                {"role": "user", "content": masked_user},
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "strict": True,
                    "schema": json_schema,
                },
            },
        )
        raw_content = response.choices[0].message.content or "{}"
        parsed = json.loads(raw_content)
        unmasked = _unmask_recursive(parsed, reverse_map)
        return _envelope(unmasked, "groq_live", model, masked_user, pii_masked, started)
    except Exception:
        fallback_data = fallback_fn(user_prompt) if fallback_fn else {}
        return _envelope(fallback_data, "offline_fallback", model, masked_user, pii_masked, started)


def call_groq_text(
    system_prompt: str,
    user_prompt: str,
    known_names: list[str] | None = None,
    model_tier: str = "fast",
    fallback_fn: Callable[[str], str] | None = None,
    temperature: float = 0.2,
    max_tokens: int = 512,
) -> dict[str, Any]:
    """Call Groq for short conversational/Copilot answers with PII masking and offline fallback."""
    started = time.perf_counter()
    model = _resolve_model(model_tier)
    masked_system, masked_user, reverse_map = _mask_pair(system_prompt, user_prompt, known_names)
    pii_masked = bool(reverse_map)

    client = _get_client()
    if client is None:
        fallback_text = fallback_fn(user_prompt) if fallback_fn else ""
        return _envelope(fallback_text, "offline_fallback", model, masked_user, pii_masked, started)

    try:
        response = client.chat.completions.create(
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            messages=[
                {"role": "system", "content": masked_system},
                {"role": "user", "content": masked_user},
            ],
        )
        raw_content = (response.choices[0].message.content or "").strip()
        unmasked = unmask_pii(raw_content, reverse_map)
        return _envelope(unmasked, "groq_live", model, masked_user, pii_masked, started)
    except Exception:
        fallback_text = fallback_fn(user_prompt) if fallback_fn else ""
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
        assert res["mode"] in ("groq_live", "offline_fallback")
        assert set(res.keys()) == {"data", "mode", "model", "masked_prompt", "pii_masked", "latency_ms"}
        print(f"[{label}] mode={res['mode']} model={res['model']} pii_masked={res['pii_masked']} latency_ms={res['latency_ms']}")
        print(f"  masked_prompt: {res['masked_prompt']}")
        print(f"  data: {res['data']}")

    print("ALL LLM WRAPPER CHECKS PASSED")

