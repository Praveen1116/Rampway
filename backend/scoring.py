"""Deterministic, pure-Python onboarding scoring and blocker engine (zero LLM)."""

from collections import defaultdict
from datetime import date
from typing import Iterable, Optional

from backend.models import Employee, EmployeeTask, Survey, TaskTemplate
from backend.schemas import (
    BlockerOut,
    EmployeeMetricsOut,
    ManagerLoadOut,
    ProcessDebtOut,
    TaskItemOut,
)


def _pct(done: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return round((done / total) * 100.0, 1)


def _overdue_days(task: EmployeeTask, today: date) -> int:
    if task.status == "completed":
        return 0
    delta = (today - task.due_date).days
    return max(0, delta)


def build_task_items(
    tasks: Iterable[EmployeeTask],
    templates_by_key: dict[str, TaskTemplate],
    today: Optional[date] = None,
) -> list[TaskItemOut]:
    today = today or date.today()
    status_by_key = {t.task_key: t.status for t in tasks}
    items: list[TaskItemOut] = []
    for t in tasks:
        tpl = templates_by_key.get(t.task_key)
        if tpl is None:
            continue
        dep = tpl.depends_on_key
        is_blocked = bool(dep and status_by_key.get(dep) != "completed" and t.status != "completed")
        items.append(
            TaskItemOut(
                id=t.id,
                task_key=t.task_key,
                title=tpl.title,
                description=tpl.description,
                phase=tpl.phase,
                timeline_label=tpl.timeline_label,
                pillar=tpl.pillar,
                owner_type=tpl.owner_type,
                owner_id=t.owner_id,
                depends_on_key=dep,
                is_compliance=tpl.is_compliance,
                is_first_win=tpl.is_first_win,
                target_role=tpl.target_role,
                sla_days=tpl.sla_days,
                status=t.status,
                due_date=t.due_date,
                completed_at=t.completed_at,
                feedback_note=t.feedback_note,
                overdue_days=_overdue_days(t, today),
                is_blocked=is_blocked,
            )
        )
    phase_order = {"pre_joining": 0, "onboarding": 1, "post_onboarding": 2}
    items.sort(key=lambda x: (phase_order.get(x.phase, 9), x.sla_days, x.task_key))
    return items


def compute_employee_metrics(
    employee: Employee,
    tasks: list[EmployeeTask],
    templates_by_key: dict[str, TaskTemplate],
    surveys: list[Survey],
    today: Optional[date] = None,
    include_survey_penalty: bool = True,
) -> EmployeeMetricsOut:
    today = today or date.today()
    total = len(tasks)
    completed = sum(1 for t in tasks if t.status == "completed")

    joiner_tasks = [t for t in tasks if (tpl := templates_by_key.get(t.task_key)) and tpl.owner_type == "joiner"]
    company_tasks = [t for t in tasks if (tpl := templates_by_key.get(t.task_key)) and tpl.owner_type != "joiner"]

    joiner_done = sum(1 for t in joiner_tasks if t.status == "completed")
    company_done = sum(1 for t in company_tasks if t.status == "completed")

    overall_pct = _pct(completed, total)
    joiner_pct = _pct(joiner_done, len(joiner_tasks))
    company_pct = _pct(company_done, len(company_tasks))

    # Compliance / sensitive-access lock
    compliance_tasks = [
        t for t in tasks if (tpl := templates_by_key.get(t.task_key)) and tpl.is_compliance
    ]
    sensitive_locked = any(t.status != "completed" for t in compliance_tasks) if compliance_tasks else False
    sensitive_status = "LOCKED" if sensitive_locked else "UNLOCKED"

    # Preflight status for pre-joining phase
    pre_joining_tasks = [
        t for t in tasks if (tpl := templates_by_key.get(t.task_key)) and tpl.phase == "pre_joining"
    ]
    preflight_at_risk = any(_overdue_days(t, today) > 0 for t in pre_joining_tasks)
    preflight_status = "AT_RISK" if preflight_at_risk else "READY"

    # First real win tracking
    first_win_task = next(
        (t for t in tasks if (tpl := templates_by_key.get(t.task_key)) and tpl.is_first_win),
        None,
    )
    first_win_completed = False
    days_to_first_win: Optional[int] = None
    if first_win_task is not None:
        if first_win_task.status == "completed" and first_win_task.completed_at is not None:
            first_win_completed = True
            days_to_first_win = max(0, (first_win_task.completed_at.date() - employee.join_date).days)
        else:
            days_to_first_win = max(0, (today - employee.join_date).days)

    # Critical path blockers (incomplete tasks blocking 1+ downstream incomplete tasks)
    dependents_map: dict[str, list[str]] = defaultdict(list)
    task_by_key = {t.task_key: t for t in tasks}
    for t in tasks:
        tpl = templates_by_key.get(t.task_key)
        if tpl and tpl.depends_on_key and t.status != "completed":
            dependents_map[tpl.depends_on_key].append(t.task_key)

    blockers: list[BlockerOut] = []
    for t in tasks:
        if t.status == "completed":
            continue
        blocked_keys = sorted(dependents_map.get(t.task_key, []))
        if not blocked_keys:
            continue
        tpl = templates_by_key[t.task_key]
        overdue = _overdue_days(t, today)
        if overdue > 0 or t.status == "in_progress":
            blockers.append(
                BlockerOut(
                    task_key=t.task_key,
                    title=tpl.title,
                    owner_type=tpl.owner_type,
                    status=t.status,
                    blocked_task_keys=blocked_keys,
                    blocked_days=overdue,
                )
            )
    blockers.sort(key=lambda b: (-b.blocked_days, -len(b.blocked_task_keys), b.task_key))

    # Deterministic health score (0-100) + explicit risk signals
    risk = 0
    signals: list[str] = []
    overdue_count = 0

    company_penalty = 0
    joiner_penalty = 0

    for t in tasks:
        tpl = templates_by_key.get(t.task_key)
        if tpl is None or t.status == "completed":
            continue
        ov = _overdue_days(t, today)
        if ov > 0:
            overdue_count += 1
        if tpl.is_compliance:
            if ov > 0:
                risk += 40
                signals.append(f"{tpl.title} overdue {ov}d (+40 risk)")
            else:
                risk += 10
                signals.append(f"{tpl.title} pending (+10 risk)")
        elif ov > 0:
            if tpl.owner_type != "joiner":
                penalty = min(12, max(0, 36 - company_penalty))
                company_penalty += penalty
                risk += penalty
                signals.append(f"Company-owned task '{tpl.title}' delayed {ov}d (+{penalty} risk)")
            else:
                penalty = min(8, max(0, 24 - joiner_penalty))
                joiner_penalty += penalty
                risk += penalty
                signals.append(f"Joiner task '{tpl.title}' overdue {ov}d (+{penalty} risk)")

    if joiner_pct > company_pct and any(b.owner_type != "joiner" and b.blocked_days > 0 for b in blockers):
        risk += 8
        signals.append(
            f"Manager/company delivery lagging joiner output ({joiner_pct}% vs {company_pct}%) (+8 risk)"
        )
    elif joiner_pct - company_pct >= 10.0:
        risk += 6
        signals.append(
            f"Company delivery lagging joiner output ({joiner_pct}% vs {company_pct}%) (+6 risk)"
        )

    if include_survey_penalty:
        for s in surveys:
            if s.score <= 2:
                risk += 20
                signals.append(f"Low {s.survey_type} survey score ({s.score}/5) (+20 risk)")
            elif s.score == 3:
                risk += 8
                signals.append(f"Neutral {s.survey_type} survey score ({s.score}/5) (+8 risk)")

    health_score = max(0, min(100, 100 - risk))

    return EmployeeMetricsOut(
        overall_progress_pct=overall_pct,
        joiner_output_pct=joiner_pct,
        company_delivery_pct=company_pct,
        completed_tasks=completed,
        total_tasks=total,
        overdue_tasks=overdue_count,
        sensitive_access_status=sensitive_status,
        health_score=health_score,
        risk_signals=signals,
        critical_path_blockers=blockers,
        days_to_first_win=days_to_first_win,
        first_win_completed=first_win_completed,
        preflight_status=preflight_status,
    )


def compute_manager_load(
    managers: list[Employee],
    joiners: list[Employee],
    tasks_by_employee: dict[str, list[EmployeeTask]],
    templates_by_key: dict[str, TaskTemplate],
    today: Optional[date] = None,
) -> list[ManagerLoadOut]:
    today = today or date.today()
    result: list[ManagerLoadOut] = []
    for mgr in managers:
        reports = [j for j in joiners if j.manager_id == mgr.id]
        overdue_company = 0
        for j in reports:
            for t in tasks_by_employee.get(j.id, []):
                tpl = templates_by_key.get(t.task_key)
                if tpl and tpl.owner_type != "joiner" and _overdue_days(t, today) > 0:
                    overdue_company += 1
        result.append(
            ManagerLoadOut(
                manager_id=mgr.id,
                manager_name=mgr.name,
                department=mgr.department,
                active_joiners=len(reports),
                overdue_company_tasks=overdue_company,
            )
        )
    result.sort(key=lambda m: (-m.overdue_company_tasks, -m.active_joiners, m.manager_name))
    return result


def compute_process_debt(
    joiners: list[Employee],
    tasks_by_employee: dict[str, list[EmployeeTask]],
    templates_by_key: dict[str, TaskTemplate],
    today: Optional[date] = None,
) -> list[ProcessDebtOut]:
    """Flag any task_key that is delayed (overdue) or actively pending (in_progress) across 2+ joiners."""
    today = today or date.today()
    affected: dict[str, list[str]] = defaultdict(list)
    for j in joiners:
        for t in tasks_by_employee.get(j.id, []):
            if t.status == "completed":
                continue
            if _overdue_days(t, today) > 0 or t.status == "in_progress":
                affected[t.task_key].append(j.id)

    debt: list[ProcessDebtOut] = []
    for task_key, emp_ids in affected.items():
        if len(emp_ids) < 2:
            continue
        tpl = templates_by_key.get(task_key)
        if tpl is None:
            continue
        debt.append(
            ProcessDebtOut(
                task_key=task_key,
                title=tpl.title,
                owner_type=tpl.owner_type,
                affected_joiner_count=len(emp_ids),
                affected_employee_ids=sorted(emp_ids),
            )
        )
    debt.sort(key=lambda d: (-d.affected_joiner_count, d.task_key))
    return debt


def welcome_line(entity: str) -> str:
    return f"Your first friends at {entity}"

