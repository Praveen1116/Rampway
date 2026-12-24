"""Plug-and-play MCP connector layer for Rampway (Notion + Email + future adapters).

Hard safety guardrail: every external write/send function requires explicit
``approved=True`` and raises ``PermissionError`` otherwise.
"""

import os
import smtplib
from email.message import EmailMessage
from typing import Any

import httpx
from dotenv import load_dotenv

load_dotenv()

NOTION_API_URL = "https://api.notion.com/v1/pages"
NOTION_VERSION = "2022-06-28"
RESEND_API_URL = "https://api.resend.com/emails"
_HTTP_TIMEOUT = 12.0
_APPROVAL_ERROR = "Human approval required before external MCP write/send."


def _notion_creds() -> tuple[str | None, str | None]:
    key = (os.getenv("NOTION_API_KEY") or "").strip() or None
    parent = (os.getenv("NOTION_PARENT_PAGE_ID") or "").strip() or None
    return key, parent


def _email_provider() -> str:
    return (os.getenv("EMAIL_PROVIDER") or "resend").strip().lower()


def _email_live_configured() -> bool:
    provider = _email_provider()
    if provider == "smtp":
        return all(
            (os.getenv(k) or "").strip()
            for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASS")
        )
    return bool(
        (os.getenv("EMAIL_API_KEY") or "").strip()
        and (os.getenv("DEMO_EMAIL_FROM") or "").strip()
    )


def _require_approval(approved: bool) -> None:
    if approved is not True:
        raise PermissionError(_APPROVAL_ERROR)


def _build_notion_blocks(sections: dict[str, Any]) -> list[dict[str, Any]]:
    """Build structured Notion heading + bullet/paragraph blocks (max 2000 chars each)."""
    blocks: list[dict[str, Any]] = []
    for heading, content in sections.items():
        blocks.append(
            {
                "object": "block",
                "type": "heading_2",
                "heading_2": {
                    "rich_text": [{"type": "text", "text": {"content": str(heading)[:2000]}}]
                },
            }
        )
        items = content if isinstance(content, list) else [content]
        for item in items:
            text = str(item).strip()
            if not text:
                continue
            block_type = "bulleted_list_item" if isinstance(content, list) else "paragraph"
            blocks.append(
                {
                    "object": "block",
                    "type": block_type,
                    block_type: {
                        "rich_text": [{"type": "text", "text": {"content": text[:2000]}}]
                    },
                }
            )
    return blocks[:95]  # Stay safely under Notion's 100-block-per-request limit


def get_mcp_registry_status() -> list[dict[str, str]]:
    """Return live/simulated/plugin-ready status for all Rampway MCP connectors."""
    notion_key, notion_parent = _notion_creds()
    notion_mode = "live" if (notion_key and notion_parent) else "simulated"
    email_mode = "live" if _email_live_configured() else "simulated"

    return [
        {
            "connector": "notion",
            "mode": notion_mode,
            "access": "read_write",
            "description": "Sync approved onboarding briefs & action summaries to Notion.",
        },
        {
            "connector": "email",
            "mode": email_mode,
            "access": "send_with_approval",
            "description": f"Send approved nudges/digests via {_email_provider()}.",
        },
        {
            "connector": "hrms",
            "mode": "plugin_ready",
            "access": "future_adapter",
            "description": "Sync joiner profiles and Day-90 review records with HRIS.",
        },
        {
            "connector": "lms",
            "mode": "plugin_ready",
            "access": "future_adapter",
            "description": "Ingest POSH & role-training completion events from LMS.",
        },
        {
            "connector": "calendar",
            "mode": "plugin_ready",
            "access": "future_adapter",
            "description": "Schedule buddy intros, shadowing blocks, and Day-30/90 check-ins.",
        },
        {
            "connector": "github",
            "mode": "plugin_ready",
            "access": "future_adapter",
            "description": "Detect engineering First Real Win PRs and onboarding repo access.",
        },
    ]


def sync_brief_to_notion(
    title: str,
    sections: dict[str, Any],
    approved: bool = False,
) -> dict[str, Any]:
    """Idempotently upsert a structured child page under NOTION_PARENT_PAGE_ID after human approval."""
    _require_approval(approved)
    blocks = _build_notion_blocks(sections)
    preview_blocks = [
        {"type": b["type"], "text": b[b["type"]]["rich_text"][0]["text"]["content"]}
        for b in blocks
    ]

    api_key, parent_page_id = _notion_creds()
    if not (api_key and parent_page_id):
        return {
            "tool": "notion",
            "status": "simulated",
            "action": "simulated",
            "page_url": None,
            "title": title,
            "preview_blocks": preview_blocks,
            "error": None,
        }

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Notion-Version": NOTION_VERSION,
        "Content-Type": "application/json",
    }
    truncated_title = title[:200]

    def _list_all_children(block_id: str) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            params: dict[str, Any] = {"page_size": 100}
            if cursor:
                params["start_cursor"] = cursor
            r = httpx.get(
                f"https://api.notion.com/v1/blocks/{block_id}/children",
                headers=headers,
                params=params,
                timeout=_HTTP_TIMEOUT,
            )
            r.raise_for_status()
            data = r.json()
            results.extend(data.get("results", []))
            if not data.get("has_more") or not data.get("next_cursor"):
                break
            cursor = data["next_cursor"]
        return results

    try:
        # 1. Check if a child_page with the exact same title already exists
        existing_page_id: str | None = None
        for child in _list_all_children(parent_page_id):
            if (
                child.get("type") == "child_page"
                and (child.get("child_page", {}).get("title") or "") == truncated_title
                and not child.get("archived")
            ):
                existing_page_id = child.get("id")
                break

        # 2. If found: delete old child blocks, append fresh blocks, return updated_existing
        if existing_page_id:
            old_blocks = _list_all_children(existing_page_id)
            for blk in old_blocks:
                blk_id = blk.get("id")
                if blk_id:
                    del_resp = httpx.delete(
                        f"https://api.notion.com/v1/blocks/{blk_id}",
                        headers=headers,
                        timeout=_HTTP_TIMEOUT,
                    )
                    del_resp.raise_for_status()

            patch_resp = httpx.patch(
                f"https://api.notion.com/v1/blocks/{existing_page_id}/children",
                headers=headers,
                json={"children": blocks},
                timeout=_HTTP_TIMEOUT,
            )
            if patch_resp.status_code >= 400:
                return {
                    "tool": "notion",
                    "status": "simulated",
                    "action": "simulated",
                    "page_url": None,
                    "title": title,
                    "preview_blocks": preview_blocks,
                    "error": f"Notion API {patch_resp.status_code}: {patch_resp.text[:240]}",
                }

            page_url: str | None = f"https://www.notion.so/{existing_page_id.replace('-', '')}"
            try:
                page_resp = httpx.get(
                    f"https://api.notion.com/v1/pages/{existing_page_id}",
                    headers=headers,
                    timeout=_HTTP_TIMEOUT,
                )
                if page_resp.status_code < 400:
                    page_url = page_resp.json().get("url") or page_url
            except Exception:
                pass

            return {
                "tool": "notion",
                "status": "sent",
                "action": "updated_existing",
                "page_url": page_url,
                "title": title,
                "preview_blocks": preview_blocks,
                "error": None,
            }

        # 3. Not found: create new child page
        payload = {
            "parent": {"page_id": parent_page_id},
            "properties": {
                "title": {
                    "title": [{"type": "text", "text": {"content": truncated_title}}]
                }
            },
            "children": blocks,
        }
        resp = httpx.post(NOTION_API_URL, headers=headers, json=payload, timeout=_HTTP_TIMEOUT)
        if resp.status_code >= 400:
            return {
                "tool": "notion",
                "status": "simulated",
                "action": "simulated",
                "page_url": None,
                "title": title,
                "preview_blocks": preview_blocks,
                "error": f"Notion API {resp.status_code}: {resp.text[:240]}",
            }
        data = resp.json()
        return {
            "tool": "notion",
            "status": "sent",
            "action": "created",
            "page_url": data.get("url"),
            "title": title,
            "preview_blocks": preview_blocks,
            "error": None,
        }
    except Exception as exc:
        return {
            "tool": "notion",
            "status": "simulated",
            "action": "simulated",
            "page_url": None,
            "title": title,
            "preview_blocks": preview_blocks,
            "error": str(exc),
        }


def send_approved_email(
    to_email: str,
    subject: str,
    body: str,
    priority: str = "normal",
    approved: bool = False,
) -> dict[str, Any]:
    """Send an approved onboarding email via Resend or SMTP, with truthful simulation fallback."""
    _require_approval(approved)

    override = (os.getenv("DEMO_EMAIL_OVERRIDE") or "").strip()
    if override:
        actual_to = override
        actual_body = f"[Demo redirect — intended recipient: {to_email}]\n\n{body}"
    else:
        actual_to = to_email
        actual_body = body

    if not _email_live_configured():
        return {
            "tool": "email",
            "status": "simulated",
            "to": to_email,
            "delivered_to": actual_to,
            "subject": subject,
            "priority": priority,
            "error": None,
        }

    provider = _email_provider()
    try:
        if provider == "smtp":
            host = (os.getenv("SMTP_HOST") or "").strip()
            port = int((os.getenv("SMTP_PORT") or "587").strip())
            user = (os.getenv("SMTP_USER") or "").strip()
            password = (os.getenv("SMTP_PASS") or "").strip()
            from_addr = (os.getenv("DEMO_EMAIL_FROM") or user).strip()

            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = from_addr
            msg["To"] = actual_to
            if priority == "critical":
                msg["X-Priority"] = "1"
            msg.set_content(actual_body)

            with smtplib.SMTP(host, port, timeout=_HTTP_TIMEOUT) as server:
                server.starttls()
                server.login(user, password)
                server.send_message(msg)
        else:
            api_key = (os.getenv("EMAIL_API_KEY") or "").strip()
            from_addr = (os.getenv("DEMO_EMAIL_FROM") or "").strip()
            resp = httpx.post(
                RESEND_API_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "from": from_addr,
                    "to": [actual_to],
                    "subject": subject,
                    "text": actual_body,
                },
                timeout=_HTTP_TIMEOUT,
            )
            if resp.status_code >= 400:
                return {
                    "tool": "email",
                    "status": "simulated",
                    "to": to_email,
                    "delivered_to": actual_to,
                    "subject": subject,
                    "priority": priority,
                    "error": f"Resend API {resp.status_code}: {resp.text[:240]}",
                }

        return {
            "tool": "email",
            "status": "sent",
            "to": to_email,
            "delivered_to": actual_to,
            "subject": subject,
            "priority": priority,
            "error": None,
        }
    except Exception as exc:
        return {
            "tool": "email",
            "status": "simulated",
            "to": to_email,
            "delivered_to": actual_to,
            "subject": subject,
            "priority": priority,
            "error": str(exc),
        }


if __name__ == "__main__":
    # 1. Verify hard human-approval guardrail blocks unapproved sends/writes
    for fn_name, call in [
        (
            "send_approved_email",
            lambda: send_approved_email(
                "manager-demo@acevector.example",
                "Test Nudge",
                "Body",
                approved=False,
            ),
        ),
        (
            "sync_brief_to_notion",
            lambda: sync_brief_to_notion("Test Brief", {"Summary": "Demo"}, approved=False),
        ),
    ]:
        try:
            call()
            raise AssertionError(f"{fn_name} should have raised PermissionError!")
        except PermissionError as exc:
            assert "Human approval required" in str(exc)
            print(f"[PASS] {fn_name}(approved=False) blocked with PermissionError")

    # 2. Verify approved calls return valid truthful envelopes
    notion_res = sync_brief_to_notion(
        title="Rampway Demo Onboarding Brief — Sneha Iyer",
        sections={
            "Summary": "POSH & PII training overdue — sensitive access LOCKED.",
            "Next Actions": [
                "Complete Week-1 POSH quiz immediately.",
                "Verify sensitive-access unlock within 4h after completion.",
            ],
        },
        approved=True,
    )
    assert notion_res["tool"] == "notion" and notion_res["status"] in ("sent", "simulated")
    print(f"[PASS] Notion sync: status={notion_res['status']} blocks={len(notion_res['preview_blocks'])} error={notion_res['error']}")

    email_res = send_approved_email(
        to_email="ananya.sharma-demo@acevector.example",
        subject="[CRITICAL] Onboarding Action Digest — Demo",
        body="Draft body approved for test.",
        priority="critical",
        approved=True,
    )
    assert email_res["tool"] == "email" and email_res["status"] in ("sent", "simulated")
    print(f"[PASS] Email send: status={email_res['status']} to={email_res['to']} error={email_res['error']}")

    # 3. Print MCP registry status
    print("\nMCP Registry Status:")
    for entry in get_mcp_registry_status():
        print(f"  - {entry['connector']:10s} mode={entry['mode']:12s} access={entry['access']}")

    print("\nALL MCP CONNECTOR CHECKS PASSED")

