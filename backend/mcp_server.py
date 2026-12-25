"""Rampway Model Context Protocol (MCP) server over stdio transport.

Exposes 3 real typed MCP tools via FastMCP:
  1. upsert_notion_brief  — idempotent Notion child-page upsert (requires approved=True)
  2. send_approved_email  — Resend / SMTP email send (requires approved=True)
  3. search_policy_docs   — read-only Qdrant Hybrid RAG policy search

IMPORTANT for stdio transport: NEVER print to stdout here — stdout carries
JSON-RPC frames. All logging goes strictly to stderr.
"""

from __future__ import annotations

import contextlib
import logging
import os
import smtplib
import sys
import warnings
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

# Ensure all logging and warnings stay off stdout (JSON-RPC transport channel).
logging.basicConfig(
    level=logging.INFO,
    stream=sys.stderr,
    format="%(asctime)s [rampway-mcp] %(levelname)s %(message)s",
)
logger = logging.getLogger("rampway-mcp")
warnings.showwarning = lambda msg, cat, fn, ln, file=None, line=None: logger.warning(
    "%s: %s (%s:%s)", cat.__name__, msg, fn, ln
)

_REPO_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_REPO_ROOT / ".env")

NOTION_API_URL = "https://api.notion.com/v1/pages"
NOTION_VERSION = "2022-06-28"
RESEND_API_URL = "https://api.resend.com/emails"
_HTTP_TIMEOUT = 12.0
_APPROVAL_ERROR = "Human approval required before external MCP write/send."

mcp = FastMCP("rampway-mcp")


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


@mcp.tool()
def upsert_notion_brief(
    title: str,
    sections: dict[str, Any],
    approved: bool = False,
) -> dict[str, Any]:
    """Idempotently upsert an onboarding Living Brief child page in Notion.

    If a child page with the exact same title already exists under
    NOTION_PARENT_PAGE_ID, replaces its child blocks cleanly while keeping the
    same page ID and URL (preserving any "Reviewer & HR Notes" supplied in
    ``sections``). Requires explicit ``approved=True``.
    """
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
            "protocol": "mcp",
            "transport": "stdio",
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
        existing_page_id: str | None = None
        for child in _list_all_children(parent_page_id):
            if (
                child.get("type") == "child_page"
                and (child.get("child_page", {}).get("title") or "") == truncated_title
                and not child.get("archived")
            ):
                existing_page_id = child.get("id")
                break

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
                err_msg = f"Notion API {patch_resp.status_code}: {patch_resp.text[:240]}"
                logger.error("upsert_notion_brief patch failed: %s", err_msg)
                return {
                    "tool": "notion",
                    "protocol": "mcp",
                    "transport": "stdio",
                    "status": "error",
                    "action": "failed",
                    "page_url": None,
                    "title": title,
                    "preview_blocks": preview_blocks,
                    "error": err_msg,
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
                "protocol": "mcp",
                "transport": "stdio",
                "status": "sent",
                "action": "updated_existing",
                "page_url": page_url,
                "title": title,
                "preview_blocks": preview_blocks,
                "error": None,
            }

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
            err_msg = f"Notion API {resp.status_code}: {resp.text[:240]}"
            logger.error("upsert_notion_brief create failed: %s", err_msg)
            return {
                "tool": "notion",
                "protocol": "mcp",
                "transport": "stdio",
                "status": "error",
                "action": "failed",
                "page_url": None,
                "title": title,
                "preview_blocks": preview_blocks,
                "error": err_msg,
            }

        data = resp.json()
        return {
            "tool": "notion",
            "protocol": "mcp",
            "transport": "stdio",
            "status": "sent",
            "action": "created",
            "page_url": data.get("url"),
            "title": title,
            "preview_blocks": preview_blocks,
            "error": None,
        }
    except Exception as exc:
        logger.error("upsert_notion_brief exception: %s", exc)
        return {
            "tool": "notion",
            "protocol": "mcp",
            "transport": "stdio",
            "status": "error",
            "action": "failed",
            "page_url": None,
            "title": title,
            "preview_blocks": preview_blocks,
            "error": str(exc),
        }


@mcp.tool()
def send_approved_email(
    to_email: str,
    subject: str,
    body_text: str,
    approved: bool = False,
    priority: str = "normal",
) -> dict[str, Any]:
    """Send an onboarding email via Resend (or SMTP) strictly after human approval.

    Enforces ``approved=True`` inside the MCP tool itself and raises
    ``PermissionError`` if omitted or false. Honors ``DEMO_EMAIL_OVERRIDE`` when
    set, returning both intended ``to`` and actual ``delivered_to``.
    """
    _require_approval(approved)

    override = (os.getenv("DEMO_EMAIL_OVERRIDE") or "").strip()
    if override:
        actual_to = override
        actual_body = f"[Demo redirect — intended recipient: {to_email}]\n\n{body_text}"
    else:
        actual_to = to_email
        actual_body = body_text

    if not _email_live_configured():
        return {
            "tool": "email",
            "protocol": "mcp",
            "transport": "stdio",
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
                err_msg = f"Resend API {resp.status_code}: {resp.text[:240]}"
                logger.error("send_approved_email failed: %s", err_msg)
                return {
                    "tool": "email",
                    "protocol": "mcp",
                    "transport": "stdio",
                    "status": "error",
                    "to": to_email,
                    "delivered_to": actual_to,
                    "subject": subject,
                    "priority": priority,
                    "error": err_msg,
                }

        return {
            "tool": "email",
            "protocol": "mcp",
            "transport": "stdio",
            "status": "sent",
            "to": to_email,
            "delivered_to": actual_to,
            "subject": subject,
            "priority": priority,
            "error": None,
        }
    except Exception as exc:
        logger.error("send_approved_email exception: %s", exc)
        return {
            "tool": "email",
            "protocol": "mcp",
            "transport": "stdio",
            "status": "error",
            "to": to_email,
            "delivered_to": actual_to,
            "subject": subject,
            "priority": priority,
            "error": str(exc),
        }


@mcp.tool()
def search_policy_docs(
    query: str,
    top_k: int = 4,
    source_file: str | None = None,
) -> list[dict[str, Any]]:
    """Read-only hybrid search (dense FastEmbed + BM25 + RRF) over indexed policy PDFs."""
    # Redirect any stray stdout chatter (e.g., library warnings/progress) to stderr.
    with contextlib.redirect_stdout(sys.stderr):
        from backend.rag import hybrid_search

        return hybrid_search(query=query, limit=top_k, source_file=source_file)


if __name__ == "__main__":
    mcp.run(transport="stdio")

