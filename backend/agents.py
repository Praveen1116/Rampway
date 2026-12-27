"""Parallel Fan-Out / Fan-In onboarding review workflow (4 executors -> 1 LLM).

Uses Microsoft Agent Framework (agent-framework-core) WorkflowBuilder with:
  Dispatcher -> [dependency_load_agent, compliance_agent, survey_signal_agent, policy_rag_agent]
             -> synthesis_action_agent (via Groq structured output + PII masking + offline fallback)

Hard rule: Agents ONLY analyze and draft — they NEVER send emails or mutate external systems.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import re
import time
from collections import defaultdict
from datetime import date
from typing import Any

from agent_framework import Executor, WorkflowBuilder, WorkflowContext, handler
from sqlalchemy.orm import Session

from backend.demo_clock import get_demo_today
from backend.models import Employee, EmployeeTask, Survey, TaskTemplate
from backend.llm import call_groq_structured
from backend.rag import hybrid_search
from backend.scoring import (
    build_task_items,
    compute_employee_metrics,
    compute_manager_load,
    compute_process_debt,
)

REVIEW_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "risk_level": {"type": "string", "enum": ["critical", "high", "medium", "low"]},
        "primary_blocker_owner": {
            "type": "string",
            "enum": ["joiner", "manager", "hr", "it", "none"],
        },
        "executive_summary": {"type": "string"},
        "evidence_signals": {"type": "array", "items": {"type": "string"}},
        "recommended_actions": {"type": "array", "items": {"type": "string"}},
        "draft_subject": {"type": "string"},
        "draft_body": {"type": "string"},
        "draft_priority": {"type": "string", "enum": ["critical", "high", "normal"]},
    },
    "required": [
        "risk_level",
        "primary_blocker_owner",
        "executive_summary",
        "evidence_signals",
        "recommended_actions",
        "draft_subject",
        "draft_body",
        "draft_priority",
    ],
    "additionalProperties": False,
}

DIGEST_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "priority": {"type": "string", "enum": ["critical", "high", "normal"]},
        "subject": {"type": "string"},
        "executive_summary": {"type": "string"},
        "body": {"type": "string"},
    },
    "required": ["priority", "subject", "executive_summary", "body"],
    "additionalProperties": False,
}


_EMAIL_STYLE_RULE = (
    "Write plain text only (no markdown like **bold**). "
    "Never use placeholders like [Your Name] or [Sender]. "
    "Always end emails with:\n\nThanks,\nRampway AI People Innovation"
)


def compute_deterministic_priority(
    *,
    sensitive_access_status: str,
    health_score: int,
    has_negative_survey: bool,
    max_overdue_days: int,
    has_blockers: bool,
) -> str:
    """Compute draft priority deterministically from employee signals (never LLM-guessed)."""
    if (
        sensitive_access_status == "LOCKED"
        or health_score < 50
        or has_negative_survey
        or max_overdue_days >= 5
    ):
        return "critical"
    if health_score < 75 or max_overdue_days >= 1 or has_blockers:
        return "high"
    return "normal"


def _sanitize_email_body(body: str) -> str:
    """Replace placeholder sign-offs and strip literal markdown bold markers."""
    cleaned = re.sub(r"\[your name\]", "Rampway AI People Innovation", body, flags=re.IGNORECASE)
    cleaned = cleaned.replace("**", "")
    return cleaned


def _slug(name: str) -> str:
    return "_".join(name.lower().split())


def _resolve_employee(db: Session, identifier: str) -> Employee:
    """Resolve an employee by exact DB id (emp_aarav), name slug (aarav_mehta), or name."""
    emp = db.get(Employee, identifier)
    if emp is not None:
        return emp
    target = identifier.strip().lower()
    for candidate in db.query(Employee).all():
        if _slug(candidate.name) == target or candidate.name.lower() == target:
            return candidate
    raise ValueError(f"Employee not found: {identifier}")


def _run_coro(coro: Any) -> Any:
    """Run an async workflow safely whether or not an event loop is already running."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


# ---------------------------------------------------------------------------
# Microsoft Agent Framework Executors (Fan-Out / Fan-In)
# ---------------------------------------------------------------------------


class ReviewDispatcher(Executor):
    def __init__(self) -> None:
        super().__init__(id="dispatcher")

    @handler
    async def dispatch(self, payload: dict[str, Any], ctx: WorkflowContext[dict[str, Any]]) -> None:
        await ctx.send_message(payload)


class DependencyLoadAgent(Executor):
    def __init__(self) -> None:
        super().__init__(id="dependency_load_agent")

    @handler
    async def analyze(self, payload: dict[str, Any], ctx: WorkflowContext[dict[str, Any]]) -> None:
        t0 = time.perf_counter()
        metrics = payload["metrics"]
        mgr_load = payload.get("manager_load")

        joiner_pct = metrics["joiner_output_pct"]
        company_pct = metrics["company_delivery_pct"]
        blockers = metrics["critical_path_blockers"]
        overdue_blockers = [b for b in blockers if b["blocked_days"] > 0]

        primary_owner = "none"
        if overdue_blockers:
            primary_owner = overdue_blockers[0]["owner_type"]
        elif blockers:
            primary_owner = blockers[0]["owner_type"]
        elif joiner_pct > company_pct and company_pct < 100:
            primary_owner = "manager"

        signals: list[str] = []
        if joiner_pct > company_pct:
            signals.append(
                f"Two-sided gap: joiner output {joiner_pct}% exceeds company delivery {company_pct}%"
            )
        for b in blockers[:3]:
            timing = f"overdue {b['blocked_days']}d" if b["blocked_days"] > 0 else "due today"
            signals.append(
                f"Blocker '{b['title']}' (owner: {b['owner_type']}, {timing}) "
                f"blocks {', '.join(b['blocked_task_keys'])}"
            )
        if metrics["days_to_first_win"] is not None:
            fw_state = "achieved" if metrics["first_win_completed"] else "elapsed"
            signals.append(f"First Real Win: {metrics['days_to_first_win']}d ({fw_state})")
        if mgr_load:
            signals.append(
                f"Manager load: {mgr_load['active_joiners']} active joiner(s), "
                f"{mgr_load['overdue_company_tasks']} overdue company task(s)"
            )

        summary = (
            f"Two-sided {joiner_pct}%/{company_pct}%, {len(blockers)} blocker(s), "
            f"primary={primary_owner}"
        )
        latency_ms = int((time.perf_counter() - t0) * 1000)
        await ctx.send_message(
            {
                "agent": self.id,
                "latency_ms": latency_ms,
                "summary": summary,
                "primary_blocker_owner": primary_owner,
                "signals": signals,
                "blocker_count": len(blockers),
                "has_company_blocker": any(b["owner_type"] != "joiner" for b in blockers),
            }
        )


class ComplianceAgent(Executor):
    def __init__(self) -> None:
        super().__init__(id="compliance_agent")

    @handler
    async def analyze(self, payload: dict[str, Any], ctx: WorkflowContext[dict[str, Any]]) -> None:
        t0 = time.perf_counter()
        metrics = payload["metrics"]
        tasks = payload["tasks"]

        compliance_tasks = [t for t in tasks if t["is_compliance"]]
        overdue_compliance = [
            t for t in compliance_tasks if t["status"] != "completed" and t["overdue_days"] > 0
        ]
        access_status = metrics["sensitive_access_status"]
        signals: list[str] = []

        if access_status == "LOCKED":
            if overdue_compliance:
                worst = max(overdue_compliance, key=lambda x: x["overdue_days"])
                signals.append(
                    f"CRITICAL: {worst['title']} overdue {worst['overdue_days']}d — sensitive access LOCKED"
                )
            else:
                signals.append("Compliance training pending — sensitive access LOCKED")
        else:
            signals.append("POSH & PII compliance complete — sensitive access UNLOCKED")

        summary = f"access={access_status}, overdue_compliance={len(overdue_compliance)}"
        latency_ms = int((time.perf_counter() - t0) * 1000)
        await ctx.send_message(
            {
                "agent": self.id,
                "latency_ms": latency_ms,
                "summary": summary,
                "access_status": access_status,
                "compliance_overdue": bool(overdue_compliance),
                "signals": signals,
            }
        )


class SurveySignalAgent(Executor):
    def __init__(self) -> None:
        super().__init__(id="survey_signal_agent")

    @handler
    async def analyze(self, payload: dict[str, Any], ctx: WorkflowContext[dict[str, Any]]) -> None:
        t0 = time.perf_counter()
        surveys = payload["surveys"]
        process_debt = payload["process_debt"]
        emp_id = payload["employee"]["id"]

        viewer_role = payload.get("viewer_role", "hr")
        is_manager = viewer_role == "manager"
        negative_surveys = [] if is_manager else [s for s in surveys if s["score"] is not None and s["score"] <= 2]
        signals: list[str] = []

        for s in surveys:
            if is_manager:
                survey_label = "Day-30" if s["survey_type"] == "day_30" else "Day-90"
                signals.append(f"{survey_label} survey: Submitted (HR-confidential)")
            else:
                label = "NEGATIVE" if s["score"] <= 2 else ("NEUTRAL" if s["score"] == 3 else "POSITIVE")
                comment = (s.get("comment") or "").strip()
                signals.append(f"{s['survey_type']} survey {label} ({s['score']}/5): {comment or 'no comment'}")

        emp_debt = [d for d in process_debt if emp_id in d["affected_employee_ids"]]
        for d in emp_debt[:3]:
            signals.append(
                f"Repeat bottleneck (process debt): '{d['title']}' pending across {d['affected_joiner_count']} joiners"
            )

        summary = (
            f"surveys={len(surveys)} (HR-confidential), process_debt_hits={len(emp_debt)}"
            if is_manager
            else f"surveys={len(surveys)}, negative={len(negative_surveys)}, process_debt_hits={len(emp_debt)}"
        )
        latency_ms = int((time.perf_counter() - t0) * 1000)
        await ctx.send_message(
            {
                "agent": self.id,
                "latency_ms": latency_ms,
                "summary": summary,
                "negative_survey": bool(negative_surveys),
                "signals": signals,
            }
        )


class PolicyRagAgent(Executor):
    def __init__(self) -> None:
        super().__init__(id="policy_rag_agent")

    @handler
    async def analyze(self, payload: dict[str, Any], ctx: WorkflowContext[dict[str, Any]]) -> None:
        t0 = time.perf_counter()
        metrics = payload["metrics"]
        tasks = payload["tasks"]
        user_question = (payload.get("user_question") or "").strip()
        entity = payload["employee"]["entity"]

        compliance_overdue = any(
            t["is_compliance"] and t["status"] != "completed" and t["overdue_days"] > 0
            for t in tasks
        )

        queries: list[str] = []
        if compliance_overdue or metrics["sensitive_access_status"] == "LOCKED":
            queries.append("POSH IC reporting email sensitive access lock policy")
        if user_question:
            queries.append(user_question)
        elif not queries:
            if metrics["critical_path_blockers"]:
                b_title = metrics["critical_path_blockers"][0]["title"]
                queries.append(f"{b_title} SLA escalation support contact")
            else:
                queries.append(f"{entity} AceVector ecosystem onboarding guide")

        raw_hits: list[dict[str, Any]] = []
        for q in queries[:2]:
            hits = await asyncio.to_thread(hybrid_search, q, 2)
            raw_hits.extend(hits)

        # Deduplicate citations & snippets
        seen_cites: set[tuple[str, int]] = set()
        citations: list[dict[str, Any]] = []
        excerpts: list[str] = []
        rag_mode = "unavailable"
        for h in raw_hits:
            rag_mode = h.get("mode", rag_mode)
            key = (h["source_file"], int(h["page"]))
            if key not in seen_cites:
                seen_cites.add(key)
                citations.append({"source_file": h["source_file"], "page": int(h["page"])})
            excerpts.append(f"[{h['source_file']} p.{h['page']}] {h['text'][:240]}")

        summary = f"mode={rag_mode}, citations={len(citations)}, queries={len(queries[:2])}"
        latency_ms = int((time.perf_counter() - t0) * 1000)
        await ctx.send_message(
            {
                "agent": self.id,
                "latency_ms": latency_ms,
                "summary": summary,
                "rag_mode": rag_mode,
                "citations": citations,
                "excerpts": excerpts,
            }
        )


class SynthesisActionAgent(Executor):
    def __init__(self, payload_ref: dict[str, Any]) -> None:
        super().__init__(id="synthesis_action_agent")
        self._payload = payload_ref

    @handler
    async def synthesize(
        self,
        agent_outputs: list[dict[str, Any]],
        ctx: WorkflowContext[None, dict[str, Any]],
    ) -> None:
        t0 = time.perf_counter()
        by_agent = {out["agent"]: out for out in agent_outputs}
        dep = by_agent.get("dependency_load_agent", {})
        comp = by_agent.get("compliance_agent", {})
        surv = by_agent.get("survey_signal_agent", {})
        rag = by_agent.get("policy_rag_agent", {})

        emp = self._payload["employee"]
        mgr = self._payload.get("manager")
        metrics = self._payload["metrics"]
        user_question = self._payload.get("user_question")
        known_names = self._payload["known_names"]
        other_reports = self._payload.get("other_reports", [])

        # Deterministic ground-truth signals & risk level
        all_signals = (
            comp.get("signals", [])
            + dep.get("signals", [])
            + surv.get("signals", [])
        )
        compliance_overdue = bool(comp.get("compliance_overdue"))
        is_manager = self._payload.get("viewer_role", "hr") == "manager"
        negative_survey = False if is_manager else bool(surv.get("negative_survey"))
        primary_owner = dep.get("primary_blocker_owner", "none")

        if compliance_overdue:
            risk_level = "critical"
            if primary_owner == "none":
                primary_owner = "joiner"
        elif negative_survey or metrics["health_score"] < 55:
            risk_level = "high"
        elif metrics["overdue_tasks"] > 0 or metrics["health_score"] < 80:
            risk_level = "medium"
        else:
            risk_level = "low"

        max_overdue_days = max(
            (
                int(t.get("overdue_days", 0))
                for t in self._payload["tasks"]
                if t.get("status") != "completed"
            ),
            default=0,
        )
        final_priority = compute_deterministic_priority(
            sensitive_access_status=metrics["sensitive_access_status"],
            health_score=int(metrics["health_score"]),
            has_negative_survey=negative_survey,
            max_overdue_days=max_overdue_days,
            has_blockers=bool(dep.get("blocker_count", 0) > 0),
        )

        # Build concise grounded prompt (PII masking runs automatically inside call_groq_structured)
        mgr_label = f"{mgr['name']} ({mgr['email']})" if mgr else "HR / People Operations"
        bundle_hint = (
            f"Manager also oversees: {', '.join(other_reports)}." if other_reports else ""
        )
        policy_block = "\n".join(rag.get("excerpts", [])[:4]) or "No policy excerpts retrieved."
        question_line = f"\nUser question: {user_question}" if user_question else ""

        user_prompt = (
            f"Employee: {emp['name']} ({emp['email']}), {emp['designation']} ({emp['department']}, {emp['entity']})\n"
            f"Manager: {mgr_label}. {bundle_hint}\n"
            f"Progress: {metrics['overall_progress_pct']}% | Health: {metrics['health_score']}/100 | "
            f"Access: {metrics['sensitive_access_status']}\n"
            f"Agent findings:\n- " + "\n- ".join(all_signals) + "\n"
            f"Policy context:\n{policy_block}"
            f"{question_line}\n"
            "Draft ONE execution-first review and ONE concise draft email (do NOT send)."
        )

        system_prompt = (
            "You are Rampway's AI People Innovation synthesis agent for AceVector. "
            "Be crisp, evidence-backed, and execution-first. Never claim predictions as facts. "
            "Always distinguish joiner-owned vs manager/company-owned blockers. "
            f"{_EMAIL_STYLE_RULE} "
            "Return valid JSON matching the schema."
        )

        def _deterministic_fallback(_prompt: str) -> dict[str, Any]:
            actions: list[str] = []
            if compliance_overdue:
                actions.append(
                    "Complete POSH & PII Training immediately to unlock sensitive system access."
                )
                actions.append(
                    "Share IC/POSH support contact (ic.posh-demo@acevector.example) and verify completion within 24h."
                )
            elif primary_owner == "manager":
                actions.append(
                    f"Prompt {mgr['name'] if mgr else 'hiring manager'} to clear the overdue manager-owned task today."
                )
            if dep.get("blocker_count", 0) > 0:
                actions.append("Unblock downstream critical-path milestones once prerequisite task closes.")
            if negative_survey:
                actions.append("Schedule a People Partner listening check-in within 48 hours.")
            if not actions:
                actions.append("Keep current onboarding cadence and confirm next milestone owner.")

            if compliance_overdue:
                summary = (
                    f"{emp['name']} has overdue POSH & PII compliance; sensitive access is LOCKED "
                    f"(health {metrics['health_score']}/100, progress {metrics['overall_progress_pct']}%)."
                )
                subject = f"[CRITICAL] POSH & PII Training Overdue — {emp['name']} (Access LOCKED)"
            elif primary_owner == "manager":
                summary = (
                    f"{emp['name']} is on track ({metrics['joiner_output_pct']}% joiner output), "
                    f"but company delivery ({metrics['company_delivery_pct']}%) is lagging due to an overdue manager task."
                )
                subject = f"Action Needed: Unblock {emp['name']}'s onboarding milestone"
            else:
                summary = (
                    f"{emp['name']} is at {metrics['overall_progress_pct']}% progress "
                    f"(health {metrics['health_score']}/100, access {metrics['sensitive_access_status']})."
                )
                subject = f"Onboarding Check-in Summary — {emp['name']}"
            priority = final_priority

            body_lines = [
                f"Hi {mgr['name'] if mgr else 'Team'},",
                "",
                summary,
                "",
                "Key signals:",
                *[f"- {s}" for s in all_signals[:4]],
                "",
                "Recommended next steps:",
                *[f"- {a}" for a in actions],
                "",
                "Thanks,",
                "Rampway AI People Innovation",
            ]
            return {
                "risk_level": risk_level,
                "primary_blocker_owner": primary_owner,
                "executive_summary": summary,
                "evidence_signals": all_signals,
                "recommended_actions": actions,
                "draft_subject": subject,
                "draft_body": "\n".join(body_lines),
                "draft_priority": priority,
            }

        llm_res = await asyncio.to_thread(
            call_groq_structured,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            json_schema=REVIEW_SCHEMA,
            schema_name="employee_onboarding_review",
            known_names=known_names,
            model_tier="fast",
            fallback_fn=_deterministic_fallback,
        )
        data = llm_res["data"]
        synth_latency = int((time.perf_counter() - t0) * 1000)

        agent_trace = [
            {
                "agent": out["agent"],
                "latency_ms": out["latency_ms"],
                "summary": out["summary"],
            }
            for out in [dep, comp, surv, rag]
            if out
        ]
        agent_trace.append(
            {
                "agent": self.id,
                "latency_ms": synth_latency,
                "summary": f"mode={llm_res['mode']}, risk={data['risk_level']}, owner={data['primary_blocker_owner']}",
            }
        )

        # Ensure risk_level respects compliance safety floor; priority is ALWAYS deterministic
        final_risk = "critical" if compliance_overdue else data["risk_level"]

        envelope = {
            "employee_id": emp["id"],
            "mode": llm_res["mode"],
            "orchestration": "fan_out_fan_in_parallel",
            "pii_masked": llm_res["pii_masked"],
            "masked_prompt_preview": llm_res["masked_prompt"][:360],
            "risk_level": final_risk,
            "primary_blocker_owner": data["primary_blocker_owner"],
            "executive_summary": data["executive_summary"],
            "evidence_signals": data["evidence_signals"],
            "recommended_actions": data["recommended_actions"],
            "citations": rag.get("citations", []),
            "draft_email": {
                "subject": data["draft_subject"],
                "body": _sanitize_email_body(data["draft_body"]),
                "priority": final_priority,
            },
            "agent_trace": agent_trace,
        }
        await ctx.yield_output(envelope)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def _build_review_payload(
    employee_id: str,
    db_session: Session,
    user_question: str | None = None,
    viewer_role: str = "hr",
) -> dict[str, Any]:
    emp = _resolve_employee(db_session, employee_id)
    all_employees = db_session.query(Employee).all()
    joiners = [e for e in all_employees if e.role_type == "joiner"]
    leaders = [e for e in all_employees if e.role_type in ("manager", "hr")]
    templates_by_key = {t.task_key: t for t in db_session.query(TaskTemplate).all()}

    tasks_by_emp: dict[str, list[EmployeeTask]] = defaultdict(list)
    for t in db_session.query(EmployeeTask).all():
        tasks_by_emp[t.employee_id].append(t)

    emp_tasks = tasks_by_emp[emp.id]
    surveys = (
        db_session.query(Survey)
        .filter_by(employee_id=emp.id)
        .order_by(Survey.submitted_at.desc())
        .all()
    )

    today = get_demo_today(db_session)
    is_manager = viewer_role == "manager"
    metrics = compute_employee_metrics(
        emp,
        emp_tasks,
        templates_by_key,
        surveys,
        today=today,
        include_survey_penalty=not is_manager,
    )
    task_items = build_task_items(emp_tasks, templates_by_key, today=today)
    manager = db_session.get(Employee, emp.manager_id) if emp.manager_id else None

    mgr_loads = compute_manager_load(leaders, joiners, tasks_by_emp, templates_by_key, today=today)
    mgr_load = next((m.model_dump() for m in mgr_loads if manager and m.manager_id == manager.id), None)
    process_debt = [d.model_dump() for d in compute_process_debt(joiners, tasks_by_emp, templates_by_key, today=today)]

    other_reports = [
        j.name for j in joiners if manager and j.manager_id == manager.id and j.id != emp.id
    ]
    known_names = [e.name for e in all_employees if e.name]
    if emp.buddy_name:
        known_names.append(emp.buddy_name)

    metrics_dict = metrics.model_dump()
    if is_manager:
        metrics_dict["risk_signals"] = [
            sig
            for sig in metrics_dict["risk_signals"]
            if not re.match(
                r"^(?:Low|Neutral)\s+(?:day_30|day_90)\s+survey\s+score\s*\([1-5]/5\).*$",
                sig,
                flags=re.IGNORECASE,
            )
        ]

    return {
        "employee": {
            "id": emp.id,
            "name": emp.name,
            "email": emp.email,
            "department": emp.department,
            "designation": emp.designation,
            "entity": emp.entity,
            "join_date": emp.join_date.isoformat(),
        },
        "manager": (
            {"id": manager.id, "name": manager.name, "email": manager.email}
            if manager
            else None
        ),
        "metrics": metrics_dict,
        "tasks": [t.model_dump(mode="json") for t in task_items],
        "viewer_role": viewer_role,
        "surveys": [
            {
                "survey_type": s.survey_type,
                "score": None if is_manager else s.score,
                "comment": "Submitted (HR-confidential)" if is_manager else s.comment,
            }
            for s in surveys
        ],
        "manager_load": mgr_load,
        "process_debt": process_debt,
        "other_reports": other_reports,
        "known_names": known_names,
        "user_question": user_question,
    }


def run_employee_review(
    employee_id: str,
    db_session: Session,
    user_question: str | None = None,
    viewer_role: str = "hr",
) -> dict[str, Any]:
    """Run parallel Fan-Out / Fan-In onboarding review using Microsoft Agent Framework."""
    payload = _build_review_payload(
        employee_id,
        db_session,
        user_question=user_question,
        viewer_role=viewer_role,
    )

    async def _execute() -> dict[str, Any]:
        dispatcher = ReviewDispatcher()
        dep_agent = DependencyLoadAgent()
        comp_agent = ComplianceAgent()
        survey_agent = SurveySignalAgent()
        rag_agent = PolicyRagAgent()
        synthesis_agent = SynthesisActionAgent(payload)

        workflow = (
            WorkflowBuilder(start_executor=dispatcher, output_from=[synthesis_agent])
            .add_fan_out_edges(dispatcher, [dep_agent, comp_agent, survey_agent, rag_agent])
            .add_fan_in_edges([dep_agent, comp_agent, survey_agent, rag_agent], synthesis_agent)
            .build()
        )
        run_result = await workflow.run(payload)
        outputs = run_result.get_outputs()
        return outputs[0]

    return _run_coro(_execute())


def run_bundled_manager_digest(
    manager_id: str,
    db_session: Session,
    viewer_role: str = "hr",
) -> dict[str, Any]:
    """Zero-Spam Rule: bundle all pending items for a manager's joiners into ONE draft email."""
    t0 = time.perf_counter()
    is_manager_view = viewer_role == "manager"
    manager = _resolve_employee(db_session, manager_id)
    reports = (
        db_session.query(Employee)
        .filter_by(role_type="joiner", manager_id=manager.id)
        .order_by(Employee.name.asc())
        .all()
    )
    templates_by_key = {t.task_key: t for t in db_session.query(TaskTemplate).all()}
    today = get_demo_today(db_session)

    bundled_items: list[dict[str, Any]] = []
    priority_rank = {"normal": 0, "high": 1, "critical": 2}
    digest_priority = "normal"
    known_names = [manager.name] + [r.name for r in reports]

    for emp in reports:
        emp_tasks = db_session.query(EmployeeTask).filter_by(employee_id=emp.id).all()
        surveys = db_session.query(Survey).filter_by(employee_id=emp.id).all()
        metrics = compute_employee_metrics(
            emp,
            emp_tasks,
            templates_by_key,
            surveys,
            today=today,
            include_survey_penalty=not is_manager_view,
        )
        items = build_task_items(emp_tasks, templates_by_key, today=today)

        pending_actionable = [
            it for it in items
            if it.status != "completed" and (it.overdue_days > 0 or it.status == "in_progress" or it.is_compliance)
        ]
        max_overdue_days = max(
            (it.overdue_days for it in items if it.status != "completed"),
            default=0,
        )
        emp_priority = compute_deterministic_priority(
            sensitive_access_status=metrics.sensitive_access_status,
            health_score=int(metrics.health_score),
            has_negative_survey=(False if is_manager_view else any(s.score <= 2 for s in surveys)),
            max_overdue_days=max_overdue_days,
            has_blockers=bool(metrics.critical_path_blockers),
        )
        if priority_rank[emp_priority] > priority_rank[digest_priority]:
            digest_priority = emp_priority

        bundled_items.append(
            {
                "employee_id": emp.id,
                "name": emp.name,
                "designation": emp.designation,
                "progress_pct": metrics.overall_progress_pct,
                "health_score": metrics.health_score,
                "sensitive_access_status": metrics.sensitive_access_status,
                "pending_items": [
                    f"{p.title} ({p.owner_type}, {p.status}"
                    + (
                        f", overdue {p.overdue_days}d"
                        if p.overdue_days > 0
                        else (", due today" if p.due_date == today else "")
                    )
                    + ")"
                    for p in pending_actionable[:4]
                ],
            }
        )

    priority = digest_priority
    report_names = [b["name"] for b in bundled_items]
    digest_prompt = (
        f"Manager: {manager.name} ({manager.email})\n"
        f"Bundle ALL pending onboarding items for {len(bundled_items)} joiners into ONE concise digest email.\n"
        + "\n".join(
            f"- {b['name']} ({b['progress_pct']}%, health {b['health_score']}, access {b['sensitive_access_status']}): "
            + "; ".join(b["pending_items"] or ["No overdue items"])
            for b in bundled_items
        )
    )

    def _fallback_digest(_p: str) -> dict[str, Any]:
        subject = (
            f"[{'CRITICAL' if priority == 'critical' else ('HIGH' if priority == 'high' else 'DIGEST')}] "
            f"Onboarding Action Digest ({len(bundled_items)} joiners: {', '.join(report_names)})"
        )
        lines = [
            f"Hi {manager.name},",
            "",
            "Here is your single bundled onboarding digest (Zero-Spam Rule — one combined email):",
            "",
        ]
        for b in bundled_items:
            lines.append(
                f"• {b['name']} — {b['progress_pct']}% complete | Health {b['health_score']}/100 | Access: {b['sensitive_access_status']}"
            )
            for pi in b["pending_items"]:
                lines.append(f"    - {pi}")
        lines.extend(["", "Thanks,", "Rampway AI People Innovation"])
        return {
            "priority": priority,
            "subject": subject,
            "executive_summary": f"Bundled digest covering {len(bundled_items)} joiner(s): {', '.join(report_names)}.",
            "body": "\n".join(lines),
        }

    llm_res = call_groq_structured(
        system_prompt=(
            "You are Rampway's Zero-Spam digest writer. Combine all pending items into ONE brief, scannable email. "
            f"{_EMAIL_STYLE_RULE}"
        ),
        user_prompt=digest_prompt,
        json_schema=DIGEST_SCHEMA,
        schema_name="bundled_manager_digest",
        known_names=known_names,
        model_tier="fast",
        fallback_fn=_fallback_digest,
    )
    data = llm_res["data"]
    latency_ms = int((time.perf_counter() - t0) * 1000)

    return {
        "manager_id": manager.id,
        "manager_name": manager.name,
        "mode": llm_res["mode"],
        "pii_masked": llm_res["pii_masked"],
        "masked_prompt_preview": llm_res["masked_prompt"][:360],
        "bundled_employee_ids": [b["employee_id"] for b in bundled_items],
        "bundled_employee_names": report_names,
        "email_count": 1,
        "draft_email": {
            "subject": data["subject"],
            "body": _sanitize_email_body(data["body"]),
            "priority": priority,
        },
        "executive_summary": data["executive_summary"],
        "latency_ms": latency_ms,
    }


if __name__ == "__main__":
    from backend.db import SessionLocal, init_db
    from backend.seed import seed_database

    init_db()
    with SessionLocal() as db:
        seed_database(db)

        # 1. Sneha Iyer — POSH compliance critical, access LOCKED, IC contact cited
        sneha = run_employee_review("sneha_iyer", db)
        assert sneha["risk_level"] == "critical", f"Expected critical for Sneha: {sneha}"
        assert sneha["draft_email"]["priority"] == "critical"
        assert any(
            c["source_file"] in ("02_posh_and_pii_policy.pdf", "05_support_directory.pdf")
            for c in sneha["citations"]
        ), f"Expected POSH/IC citation for Sneha: {sneha['citations']}"
        print("=== SNEHA IYER ===")
        print(f"  mode={sneha['mode']} risk={sneha['risk_level']} owner={sneha['primary_blocker_owner']} pii_masked={sneha['pii_masked']}")
        print(f"  summary: {sneha['executive_summary']}")
        print(f"  citations: {sneha['citations']}")
        print(f"  trace: {sneha['agent_trace']}")

        # 2. Aarav Mehta — primary_blocker_owner == manager
        aarav = run_employee_review("aarav_mehta", db)
        assert aarav["primary_blocker_owner"] == "manager", f"Expected manager blocker for Aarav: {aarav}"
        print("\n=== AARAV MEHTA ===")
        print(f"  mode={aarav['mode']} risk={aarav['risk_level']} owner={aarav['primary_blocker_owner']} pii_masked={aarav['pii_masked']}")
        print(f"  summary: {aarav['executive_summary']}")
        print(f"  citations: {aarav['citations']}")
        print(f"  trace: {aarav['agent_trace']}")

        # 3. Ananya Sharma — ONE bundled digest covering Sneha AND Rohan
        digest = run_bundled_manager_digest("ananya_sharma", db)
        assert digest["email_count"] == 1
        assert "emp_sneha" in digest["bundled_employee_ids"] and "emp_rohan" in digest["bundled_employee_ids"]
        print("\n=== ANANYA SHARMA BUNDLED DIGEST ===")
        print(f"  mode={digest['mode']} priority={digest['draft_email']['priority']} emails={digest['email_count']} pii_masked={digest['pii_masked']}")
        print(f"  subject: {digest['draft_email']['subject']}")
        print(f"  covered: {digest['bundled_employee_names']} (latency={digest['latency_ms']}ms)")

    print("\nALL PARALLEL WORKFLOW CHECKS PASSED")

