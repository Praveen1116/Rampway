"""Real Model Context Protocol (MCP) client bridge over stdio transport.

Spawns ``backend.mcp_server`` (FastMCP ``rampway-mcp``) via
``mcp.client.stdio.stdio_client`` and invokes tools / live discovery through
``mcp.ClientSession`` JSON-RPC frames.

Hard safety guardrail: every external write/send function requires explicit
``approved=True`` and raises ``PermissionError`` otherwise (also enforced
inside the MCP server tool itself).
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

_REPO_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_REPO_ROOT / ".env")

_APPROVAL_ERROR = "Human approval required before external MCP write/send."
_MCP_SERVER_NAME = "rampway-mcp"
_MCP_PROTOCOL = "mcp"
_MCP_TRANSPORT = "stdio"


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


def _server_params() -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "backend.mcp_server"],
        cwd=str(_REPO_ROOT),
        env=dict(os.environ),
    )


def _run_coro(coro: Any) -> Any:
    """Execute an async coroutine safely from sync FastAPI routes or CLI scripts."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _extract_error_text(result: Any) -> str:
    parts: list[str] = []
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if text:
            parts.append(str(text))
    return "; ".join(parts).strip() or "MCP tool returned an error."


def _parse_tool_result(result: Any) -> Any:
    """Extract typed dict/list payload from an MCP CallToolResult."""
    if getattr(result, "isError", False):
        raise RuntimeError(_extract_error_text(result))

    structured = getattr(result, "structuredContent", None)
    if structured is not None:
        if isinstance(structured, dict) and set(structured.keys()) == {"result"}:
            return structured["result"]
        return structured

    blocks = getattr(result, "content", None) or []
    texts = [str(getattr(b, "text", "")) for b in blocks if getattr(b, "text", None)]
    if not texts:
        return None
    if len(texts) == 1:
        try:
            return json.loads(texts[0])
        except json.JSONDecodeError:
            return texts[0]

    parsed: list[Any] = []
    for t in texts:
        try:
            parsed.append(json.loads(t))
        except json.JSONDecodeError:
            parsed.append(t)
    return parsed


async def _list_mcp_tools_async() -> dict[str, Any]:
    async with stdio_client(_server_params()) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            resp = await session.list_tools()
            tools = [
                {
                    "name": tool.name,
                    "description": (tool.description or "").strip(),
                    "input_keys": list((tool.inputSchema or {}).get("properties", {}).keys()),
                }
                for tool in resp.tools
            ]
            return {
                "server": _MCP_SERVER_NAME,
                "protocol": _MCP_PROTOCOL,
                "transport": _MCP_TRANSPORT,
                "tools": tools,
                "error": None,
            }


async def _call_mcp_tool_async(tool_name: str, arguments: dict[str, Any]) -> Any:
    async with stdio_client(_server_params()) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(tool_name, arguments=arguments)
            return _parse_tool_result(result)


def list_mcp_tools() -> dict[str, Any]:
    """Discover live tools exposed by backend.mcp_server over MCP stdio."""
    try:
        return _run_coro(_list_mcp_tools_async())
    except Exception as exc:
        return {
            "server": _MCP_SERVER_NAME,
            "protocol": _MCP_PROTOCOL,
            "transport": _MCP_TRANSPORT,
            "tools": [],
            "error": str(exc),
        }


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
            "protocol": _MCP_PROTOCOL,
            "transport": _MCP_TRANSPORT,
            "description": "Sync approved onboarding briefs & action summaries to Notion via stdio MCP.",
        },
        {
            "connector": "email",
            "mode": email_mode,
            "access": "send_with_approval",
            "protocol": _MCP_PROTOCOL,
            "transport": _MCP_TRANSPORT,
            "description": f"Send approved nudges/digests via {_email_provider()} over stdio MCP.",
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
    """Call MCP tool ``upsert_notion_brief`` over stdio after human approval."""
    _require_approval(approved)
    try:
        data = _run_coro(
            _call_mcp_tool_async(
                "upsert_notion_brief",
                {"title": title, "sections": sections, "approved": approved},
            )
        )
        if not isinstance(data, dict):
            raise RuntimeError(f"Unexpected MCP response payload: {type(data).__name__}")
        data.setdefault("protocol", _MCP_PROTOCOL)
        data.setdefault("transport", _MCP_TRANSPORT)
        return data
    except Exception as exc:
        return {
            "tool": "notion",
            "protocol": _MCP_PROTOCOL,
            "transport": _MCP_TRANSPORT,
            "status": "error",
            "action": "failed",
            "page_url": None,
            "title": title,
            "preview_blocks": [],
            "error": str(exc),
        }


def send_approved_email(
    to_email: str,
    subject: str,
    body: str,
    priority: str = "normal",
    approved: bool = False,
) -> dict[str, Any]:
    """Call MCP tool ``send_approved_email`` over stdio after human approval."""
    _require_approval(approved)
    try:
        data = _run_coro(
            _call_mcp_tool_async(
                "send_approved_email",
                {
                    "to_email": to_email,
                    "subject": subject,
                    "body_text": body,
                    "priority": priority,
                    "approved": approved,
                },
            )
        )
        if not isinstance(data, dict):
            raise RuntimeError(f"Unexpected MCP response payload: {type(data).__name__}")
        data.setdefault("protocol", _MCP_PROTOCOL)
        data.setdefault("transport", _MCP_TRANSPORT)
        return data
    except Exception as exc:
        return {
            "tool": "email",
            "protocol": _MCP_PROTOCOL,
            "transport": _MCP_TRANSPORT,
            "status": "error",
            "to": to_email,
            "delivered_to": to_email,
            "subject": subject,
            "priority": priority,
            "error": str(exc),
        }


def search_policy_docs_via_mcp(
    query: str,
    top_k: int = 4,
    source_file: str | None = None,
) -> list[dict[str, Any]]:
    """Call read-only MCP tool ``search_policy_docs`` over stdio."""
    args: dict[str, Any] = {"query": query, "top_k": top_k}
    if source_file:
        args["source_file"] = source_file
    data = _run_coro(_call_mcp_tool_async("search_policy_docs", args))
    return data if isinstance(data, list) else []


if __name__ == "__main__":
    # 1. Verify live MCP stdio tool discovery
    discovered = list_mcp_tools()
    assert not discovered["error"], f"MCP discovery failed: {discovered['error']}"
    tool_names = [t["name"] for t in discovered["tools"]]
    print(f"[PASS] Discovered MCP tools ({discovered['transport']}): {tool_names}")

    # 2. Verify hard human-approval guardrail blocks unapproved sends/writes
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

    # 3. Verify MCP registry status
    print("\nMCP Registry Status:")
    for entry in get_mcp_registry_status():
        tp = f" [{entry['protocol']}/{entry['transport']}]" if entry.get("transport") else ""
        print(f"  - {entry['connector']:10s} mode={entry['mode']:12s} access={entry['access']}{tp}")

    print("\nALL MCP CLIENT CHECKS PASSED")
