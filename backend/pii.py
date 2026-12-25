"""Deterministic, zero-LLM PII masking utility for DPDP data minimization."""

import re

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_AADHAAR_RE = re.compile(r"(?<!\d)(?:\d{4}[ -]\d{4}[ -]\d{4}|\d{12})(?!\d)")
_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+91[ -]?(?:\d{5}[ -]?\d{5}|\d{3}[ -]?\d{3}[ -]?\d{4}|\d{10})|[6-9]\d{9})(?!\d)"
)


def _register(
    label: str,
    raw_value: str,
    canon_key: str,
    seen: dict[str, str],
    counters: dict[str, int],
    reverse_map: dict[str, str],
) -> str:
    if canon_key in seen:
        return seen[canon_key]
    idx = counters.get(label, 0) + 1
    counters[label] = idx
    placeholder = f"[{label}_{idx}]"
    seen[canon_key] = placeholder
    reverse_map[placeholder] = raw_value
    return placeholder


def mask_pii(text: str, known_names: list[str] | None = None) -> tuple[str, dict[str, str]]:
    """Mask emails, Indian phones, PANs, Aadhaars, and known names reversibly.

    Returns ``(masked_text, reverse_map)`` where ``reverse_map`` maps each
    placeholder (e.g. ``[EMAIL_1]``) back to the original matched value.
    """
    if not text:
        return "", {}

    reverse_map: dict[str, str] = {}
    seen: dict[str, str] = {}
    counters: dict[str, int] = {}

    masked = text

    # 1. Emails first (prevents local-part name/digit collisions)
    def _sub_email(m: re.Match[str]) -> str:
        val = m.group(0)
        return _register("EMAIL", val, f"email:{val.lower()}", seen, counters, reverse_map)

    masked = _EMAIL_RE.sub(_sub_email, masked)

    # 2. PAN-like IDs (e.g. ABCDE1234F)
    def _sub_pan(m: re.Match[str]) -> str:
        val = m.group(0)
        return _register("PAN", val, f"pan:{val.upper()}", seen, counters, reverse_map)

    masked = _PAN_RE.sub(_sub_pan, masked)

    # 3. Aadhaar-like 12-digit numbers BEFORE phone numbers
    def _sub_aadhaar(m: re.Match[str]) -> str:
        val = m.group(0)
        digits = re.sub(r"\D", "", val)
        return _register("AADHAAR", val, f"aadhaar:{digits}", seen, counters, reverse_map)

    masked = _AADHAAR_RE.sub(_sub_aadhaar, masked)

    # 4. Indian phone numbers (+91 prefixed or standalone 10-digit starting 6-9)
    def _sub_phone(m: re.Match[str]) -> str:
        val = m.group(0)
        digits = re.sub(r"\D", "", val)
        # Normalize canonical key to last 10 digits so +91-9876543210 == 9876543210
        canon = digits[-10:] if len(digits) >= 10 else digits
        return _register("PHONE", val, f"phone:{canon}", seen, counters, reverse_map)

    masked = _PHONE_RE.sub(_sub_phone, masked)

    # 5. Known person names (longest first, case-insensitive whole-word match)
    if known_names:
        cleaned = sorted({n.strip() for n in known_names if n and n.strip()}, key=len, reverse=True)
        for name in cleaned:
            name_re = re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.IGNORECASE)

            def _sub_name(m: re.Match[str], _canon_name: str = name.lower()) -> str:
                val = m.group(0)
                return _register("PERSON", val, f"person:{_canon_name}", seen, counters, reverse_map)

            masked = name_re.sub(_sub_name, masked)

    return masked, reverse_map


def unmask_pii(text: str, reverse_map: dict[str, str]) -> str:
    """Restore masked placeholders (both [PERSON_1] and bare PERSON_1) locally."""
    if not text or not reverse_map:
        return text

    expanded: dict[str, str] = {}
    for key, val in reverse_map.items():
        expanded[key] = val
        if key.startswith("[") and key.endswith("]"):
            bare = key[1:-1]
            if bare:
                expanded.setdefault(bare, val)

    # Single-pass replacement ordered longest-key-first to avoid [EMAIL_1] vs [EMAIL_10];
    # bare tokens require word boundaries so partial identifiers are never mutated.
    parts: list[str] = []
    for k in sorted(expanded, key=len, reverse=True):
        esc = re.escape(k)
        parts.append(esc if (k.startswith("[") and k.endswith("]")) else rf"\b{esc}\b")
    pattern = re.compile("|".join(parts))
    return pattern.sub(lambda m: expanded[m.group(0)], text)


if __name__ == "__main__":
    sample = (
        "Hi, Aarav Mehta (aarav.demo@acevector.example) shared PAN ABCDE1234F, "
        "Aadhaar 2345 6789 0123, and phone +91-9876543210. "
        "Follow-up email to aarav.demo@acevector.example for aarav mehta's onboarding."
    )
    masked_out, mapping = mask_pii(sample, known_names=["Aarav Mehta", "Sneha Iyer"])

    raw_pii = [
        "Aarav Mehta",
        "aarav mehta",
        "aarav.demo@acevector.example",
        "+91-9876543210",
        "ABCDE1234F",
        "2345 6789 0123",
    ]
    for item in raw_pii:
        assert item.lower() not in masked_out.lower(), f"Raw PII leaked: {item}"

    assert masked_out.count("[EMAIL_1]") == 2, "Duplicate email did not reuse placeholder"
    assert masked_out.count("[PERSON_1]") == 2, "Duplicate name did not reuse placeholder"

    restored = unmask_pii(masked_out, mapping)
    expected = sample.replace("aarav mehta", "Aarav Mehta")
    assert restored == expected, f"Round-trip mismatch:\nGOT: {restored}\nEXP: {expected}"

    # Verify bare (bracketless) placeholder tokens also restore cleanly
    bare_map = {"[PERSON_1]": "Aarav Mehta", "[PERSON_2]": "Sneha Iyer"}
    assert unmask_pii("Notify [PERSON_1] and PERSON_2 about onboarding.", bare_map) == (
        "Notify Aarav Mehta and Sneha Iyer about onboarding."
    )

    # Verify empty string handling
    assert mask_pii("") == ("", {})
    assert unmask_pii("", mapping) == ""

    print("MASKED:  ", masked_out)
    print("MAP:     ", mapping)
    print("RESTORED:", restored)
    print("ALL PII MASKING CHECKS PASSED")
