import json
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from datetime import date
from backend.db import get_db
from backend.demo_clock import get_demo_today
from backend.models import (
    ActivityEvent,
    AuditLog,
    Employee,
    EmployeeTask,
    Survey,
    TaskTemplate,
    utcnow,
)
from backend.schemas import (
    ActivityEventOut,
    AuditLogOut,
    DSARActivityEventOut,
    DSAREmployeeOut,
    DSARExportOut,
    DSARMetricsOut,
    DSARSurveyOut,
    DSARTaskOut,
    DashboardOut,
    EmployeeOut,
    EmployeeSummaryOut,
    HROverviewOut,
    SurveyCreateIn,
    SurveyOut,
    TaskPatchIn,
    TaskTemplateCreateIn,
    TaskTemplateCreateOut,
)
from backend.scoring import (
    build_task_items,
    compute_employee_metrics,
    compute_manager_load,
    compute_process_debt,
    welcome_line,
)

router = APIRouter(prefix="/api")


def get_current_user(
    x_demo_user_id: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> Employee:
    if not x_demo_user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing x-demo-user-id header",
        )
    user = db.get(Employee, x_demo_user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Unknown demo user: {x_demo_user_id}",
        )
    return user


def _require_hr(user: Employee) -> None:
    if user.role_type != "hr":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="HR access required",
        )


def _assert_can_view_employee(actor: Employee, target: Employee) -> None:
    if actor.role_type == "hr":
        return
    if actor.role_type == "joiner" and actor.id == target.id:
        return
    if actor.role_type == "manager" and (actor.id == target.id or target.manager_id == actor.id):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Forbidden: you do not have access to this employee record",
    )


def _append_audit(
    db: Session,
    actor: Employee,
    action: str,
    target_type: str,
    target_id: str,
    details: dict,
    pii_masked: bool = True,
) -> None:
    db.add(
        AuditLog(
            actor_id=actor.id,
            actor_role=actor.role_type,
            action=action,
            target_type=target_type,
            target_id=target_id,
            pii_masked=pii_masked,
            details_json=json.dumps(details),
        )
    )


_SURVEY_EVENT_RE = re.compile(
    r"^(?P<prefix>.+?)\s+submitted\s+(?P<stype>day_30|day_90|Day-30|Day-90)\s+survey(?:\s*\([1-5]/5\))?\s*$",
    re.IGNORECASE,
)
_SURVEY_SIGNAL_RE = re.compile(
    r"^(?:Low|Neutral)\s+(?P<stype>day_30|day_90)\s+survey\s+score\s*\([1-5]/5\).*$",
    re.IGNORECASE,
)


def _survey_label(stype: str) -> str:
    return "Day-30" if stype.lower() == "day_30" or stype.lower() == "day-30" else "Day-90"


def _redact_event_for_manager(event: ActivityEvent) -> ActivityEventOut:
    out = ActivityEventOut.model_validate(event)
    if event.event_type != "survey_submitted":
        return out
    meta: dict = {}
    try:
        meta = json.loads(event.metadata_json or "{}")
    except json.JSONDecodeError:
        meta = {}
    match = _SURVEY_EVENT_RE.match(event.title or "")
    stype = str(meta.get("survey_type") or (match.group("stype") if match else "day_30"))
    prefix = (
        match.group("prefix")
        if match
        else (event.title.split(" submitted ")[0] if " submitted " in (event.title or "") else "Joiner")
    )
    safe_meta = {k: v for k, v in meta.items() if k != "score"}
    safe_meta["redacted"] = True
    return out.model_copy(
        update={
            "title": f"{prefix} submitted {_survey_label(stype)} survey (HR-confidential)",
            "importance": "medium",
            "metadata_json": json.dumps(safe_meta),
        }
    )


def _redact_risk_signals_for_manager(signals: list[str]) -> list[str]:
    return [sig for sig in signals if not _SURVEY_SIGNAL_RE.match(sig)]


def _build_dashboard(db: Session, emp: Employee, viewer_role: str = "hr") -> DashboardOut:
    templates_by_key = {t.task_key: t for t in db.query(TaskTemplate).all()}
    emp_tasks = db.query(EmployeeTask).filter_by(employee_id=emp.id).all()
    surveys = (
        db.query(Survey)
        .filter_by(employee_id=emp.id)
        .order_by(Survey.submitted_at.desc())
        .all()
    )
    events_q = db.query(ActivityEvent).filter_by(employee_id=emp.id)
    if viewer_role == "joiner":
        events_q = events_q.filter(
            ActivityEvent.event_type.notin_(["manual_note", "negative_survey_escalated"])
        )
    elif viewer_role == "manager":
        events_q = events_q.filter(ActivityEvent.event_type != "negative_survey_escalated")
    events = (
        events_q
        .order_by(ActivityEvent.created_at.desc())
        .limit(25)
        .all()
    )
    manager = db.get(Employee, emp.manager_id) if emp.manager_id else None

    serialized_surveys: list[SurveyOut] = []
    for s in surveys:
        out = SurveyOut.model_validate(s)
        if viewer_role == "manager":
            out = out.model_copy(
                update={
                    "score": None,
                    "comment": "Submitted (HR-confidential)",
                    "redacted": True,
                }
            )
        serialized_surveys.append(out)

    metrics = compute_employee_metrics(
        emp,
        emp_tasks,
        templates_by_key,
        surveys,
        today=get_demo_today(db),
        include_survey_penalty=(viewer_role != "manager"),
    )
    if viewer_role == "manager":
        metrics = metrics.model_copy(
            update={"risk_signals": _redact_risk_signals_for_manager(metrics.risk_signals)}
        )

    serialized_events = [
        _redact_event_for_manager(e) if viewer_role == "manager" else ActivityEventOut.model_validate(e)
        for e in events
    ]

    today = get_demo_today(db)
    return DashboardOut(
        employee=EmployeeOut.model_validate(emp),
        manager=EmployeeOut.model_validate(manager) if manager else None,
        welcome_line=welcome_line(emp.entity),
        metrics=metrics,
        tasks=build_task_items(emp_tasks, templates_by_key, today=today),
        surveys=serialized_surveys,
        recent_events=serialized_events,
    )


def _build_summary(
    emp: Employee,
    emp_tasks: list[EmployeeTask],
    surveys: list[Survey],
    templates_by_key: dict[str, TaskTemplate],
    mgr_names: dict[str, str],
    today: date | None = None,
    viewer_role: str = "hr",
) -> EmployeeSummaryOut:
    metrics = compute_employee_metrics(
        emp,
        emp_tasks,
        templates_by_key,
        surveys,
        today=today,
        include_survey_penalty=(viewer_role != "manager"),
    )
    if viewer_role == "manager":
        metrics = metrics.model_copy(
            update={"risk_signals": _redact_risk_signals_for_manager(metrics.risk_signals)}
        )
    return EmployeeSummaryOut(
        employee=EmployeeOut.model_validate(emp),
        manager_name=mgr_names.get(emp.manager_id) if emp.manager_id else None,
        welcome_line=welcome_line(emp.entity),
        metrics=metrics,
    )


@router.get("/demo-users", response_model=list[EmployeeOut])
def list_demo_users(db: Session = Depends(get_db)) -> list[EmployeeOut]:
    users = db.query(Employee).order_by(Employee.role_type.desc(), Employee.name.asc()).all()
    return [EmployeeOut.model_validate(u) for u in users]


@router.get("/employees", response_model=list[EmployeeSummaryOut])
def list_employees(
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[EmployeeSummaryOut]:
    if user.role_type == "hr":
        employees = db.query(Employee).filter_by(role_type="joiner").order_by(Employee.name.asc()).all()
    elif user.role_type == "manager":
        employees = (
            db.query(Employee)
            .filter_by(role_type="joiner", manager_id=user.id)
            .order_by(Employee.name.asc())
            .all()
        )
    else:
        employees = [user]

    templates_by_key = {t.task_key: t for t in db.query(TaskTemplate).all()}
    mgr_names = {e.id: e.name for e in db.query(Employee).all()}
    emp_ids = [e.id for e in employees]

    tasks_by_emp: dict[str, list[EmployeeTask]] = defaultdict(list)
    if emp_ids:
        for t in db.query(EmployeeTask).filter(EmployeeTask.employee_id.in_(emp_ids)).all():
            tasks_by_emp[t.employee_id].append(t)

    surveys_by_emp: dict[str, list[Survey]] = defaultdict(list)
    if emp_ids:
        for s in db.query(Survey).filter(Survey.employee_id.in_(emp_ids)).all():
            surveys_by_emp[s.employee_id].append(s)

    today = get_demo_today(db)
    return [
        _build_summary(
            e,
            tasks_by_emp[e.id],
            surveys_by_emp[e.id],
            templates_by_key,
            mgr_names,
            today=today,
            viewer_role=user.role_type,
        )
        for e in employees
    ]


@router.get("/employees/{employee_id}/dashboard", response_model=DashboardOut)
def get_employee_dashboard(
    employee_id: str,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DashboardOut:
    emp = db.get(Employee, employee_id)
    if emp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    _assert_can_view_employee(user, emp)
    return _build_dashboard(db, emp, viewer_role=user.role_type)


@router.patch("/tasks/{task_id}", response_model=DashboardOut)
def update_task(
    task_id: int,
    payload: TaskPatchIn,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DashboardOut:
    if payload.status is None and payload.feedback_note is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide at least one of status or feedback_note",
        )

    task = db.get(EmployeeTask, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    emp = db.get(Employee, task.employee_id)
    if emp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    _assert_can_view_employee(user, emp)

    tpl = db.query(TaskTemplate).filter_by(task_key=task.task_key).first()
    if user.role_type == "joiner" and tpl is not None and tpl.owner_type != "joiner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Joiners can only update joiner-owned tasks",
        )

    # Hard no-manual-bypass guard (all roles): POSH & PII requires passing the HR-approved proof quiz
    if (
        payload.status == "completed"
        and tpl is not None
        and (tpl.is_compliance or tpl.task_key == "posh_pii_training")
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="POSH & PII Training requires passing the HR-approved proof quiz.",
        )

    # Hard dependency guard (all roles): block marking a task completed before its prerequisite
    if payload.status == "completed" and tpl is not None and tpl.depends_on_key:
        prereq_task = (
            db.query(EmployeeTask)
            .filter_by(employee_id=task.employee_id, task_key=tpl.depends_on_key)
            .first()
        )
        if prereq_task is not None and prereq_task.status != "completed":
            prereq_tpl = (
                db.query(TaskTemplate)
                .filter_by(task_key=tpl.depends_on_key)
                .first()
            )
            prereq_title = prereq_tpl.title if prereq_tpl else tpl.depends_on_key
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Blocked by prerequisite task: {prereq_title}",
            )

    old_status = task.status
    changes: dict[str, object] = {"task_key": task.task_key}

    if payload.status is not None and payload.status != task.status:
        task.status = payload.status
        task.completed_at = utcnow() if payload.status == "completed" else None
        changes["old_status"] = old_status
        changes["new_status"] = payload.status

    if payload.feedback_note is not None:
        task.feedback_note = payload.feedback_note
        changes["feedback_updated"] = True

    task_title = tpl.title if tpl else task.task_key
    importance = "high" if (tpl and (tpl.is_compliance or tpl.is_first_win)) else "medium"
    event_type = "task_completed" if task.status == "completed" and old_status != "completed" else "task_updated"

    db.add(
        ActivityEvent(
            employee_id=emp.id,
            event_type=event_type,
            title=f"{user.name} updated '{task_title}' -> {task.status}",
            actor_id=user.id,
            importance=importance,
            metadata_json=json.dumps(changes),
        )
    )
    _append_audit(
        db,
        actor=user,
        action="task_updated",
        target_type="employee_task",
        target_id=str(task.id),
        details=changes,
    )
    db.commit()
    return _build_dashboard(db, emp, viewer_role=user.role_type)


@router.post("/surveys", response_model=SurveyOut, status_code=status.HTTP_201_CREATED)
def submit_survey(
    payload: SurveyCreateIn,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SurveyOut:
    if user.role_type == "joiner":
        target_id = payload.employee_id or user.id
        if target_id != user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Joiners can only submit surveys for themselves",
            )
    elif user.role_type == "hr":
        if not payload.employee_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="employee_id is required")
        target_id = payload.employee_id
    else:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only joiners or HR can submit experience surveys",
        )

    emp = db.get(Employee, target_id)
    if emp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")

    survey = Survey(
        employee_id=emp.id,
        survey_type=payload.survey_type,
        score=payload.score,
        comment=payload.comment,
        submitted_at=utcnow(),
    )
    db.add(survey)
    db.flush()

    db.add(
        ActivityEvent(
            employee_id=emp.id,
            event_type="survey_submitted",
            title=f"{emp.name} submitted {payload.survey_type} survey ({payload.score}/5)",
            actor_id=user.id,
            importance="high" if payload.score <= 2 else "medium",
            metadata_json=json.dumps({"survey_id": survey.id, "survey_type": payload.survey_type, "score": payload.score}),
        )
    )
    _append_audit(
        db,
        actor=user,
        action="survey_submitted",
        target_type="survey",
        target_id=str(survey.id),
        details={"employee_id": emp.id, "survey_type": payload.survey_type, "score": payload.score},
    )

    # Automatic confidential escalation to HR on negative survey (score <= 2)
    if payload.score <= 2:
        from backend.ai_routes import _upsert_pending_action

        hr_lead = (
            db.get(Employee, "hr_ananya")
            or db.query(Employee).filter_by(role_type="hr").order_by(Employee.id.asc()).first()
        )
        if hr_lead is not None:
            survey_label = "Day-30" if payload.survey_type == "day_30" else "Day-90"
            hr_first = hr_lead.name.split()[0] if hr_lead.name else "HR"
            comment_text = (payload.comment or "").strip() or "No comment provided."
            subject = f"[CRITICAL] Confidential {survey_label} Feedback — {emp.name} ({payload.score}/5)"
            draft_body = "\n".join(
                [
                    f"Hi {hr_first},",
                    "",
                    f"{emp.name} ({emp.designation}, {emp.entity}) submitted a negative {survey_label} experience survey scoring {payload.score}/5.",
                    "",
                    "Confidential comment (for HR eyes only — hidden from Hiring Manager):",
                    f"\"{comment_text}\"",
                    "",
                    "Suggested next step:",
                    "- Schedule a confidential 1:1 check-in with the joiner before involving the hiring manager.",
                    "- Review recent onboarding blockers and manager delivery trends in Rampway HR Overview.",
                    "",
                    "Thanks,",
                    "Rampway AI People Innovation",
                ]
            )
            action, deduped = _upsert_pending_action(
                db,
                action_type="negative_survey_hr_review",
                target_owner_id=hr_lead.id,
                target_role="hr",
                recipient_email=hr_lead.email,
                priority="critical",
                bundled_employee_ids=[emp.id],
                subject=subject,
                draft_body=draft_body,
                employee_id=emp.id,
            )
            db.add(
                ActivityEvent(
                    employee_id=emp.id,
                    event_type="negative_survey_escalated",
                    title=f"Confidential {survey_label} negative feedback ({payload.score}/5) escalated to HR",
                    actor_id=user.id,
                    importance="high",
                    metadata_json=json.dumps({
                        "survey_id": survey.id,
                        "survey_type": payload.survey_type,
                        "score": payload.score,
                        "action_id": action.id,
                    }),
                )
            )
            _append_audit(
                db,
                actor=user,
                action="negative_survey_escalated_to_hr",
                target_type="survey",
                target_id=str(survey.id),
                pii_masked=True,
                details={
                    "employee_id": emp.id,
                    "survey_type": payload.survey_type,
                    "score": payload.score,
                    "action_id": action.id,
                    "deduped": deduped,
                    "draft_operation": "updated" if deduped else "created",
                    "recipient_role": "hr",
                },
            )

    db.commit()
    db.refresh(survey)
    return SurveyOut.model_validate(survey)


@router.post("/tasks/template", response_model=TaskTemplateCreateOut, status_code=status.HTTP_201_CREATED)
def create_task_template(
    payload: TaskTemplateCreateIn,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TaskTemplateCreateOut:
    _require_hr(user)
    if db.query(TaskTemplate).filter_by(task_key=payload.task_key).first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"task_key '{payload.task_key}' already exists",
        )

    tpl = TaskTemplate(**payload.model_dump())
    db.add(tpl)
    db.flush()

    q = db.query(Employee).filter_by(role_type="joiner")
    if payload.target_role != "all":
        q = q.filter_by(designation=payload.target_role)
    matching_joiners = q.all()

    assigned_ids: list[str] = []
    for emp in matching_joiners:
        if payload.owner_type == "joiner":
            owner_id = emp.id
        elif payload.owner_type == "manager":
            owner_id = emp.manager_id or user.id
        else:
            owner_id = user.id

        db.add(
            EmployeeTask(
                employee_id=emp.id,
                task_key=tpl.task_key,
                status="not_started",
                due_date=emp.join_date + timedelta(days=tpl.sla_days),
                completed_at=None,
                owner_id=owner_id,
                feedback_note=None,
            )
        )
        db.add(
            ActivityEvent(
                employee_id=emp.id,
                event_type="template_assigned",
                title=f"New onboarding task assigned: {tpl.title}",
                actor_id=user.id,
                importance="medium",
                metadata_json=json.dumps({"task_key": tpl.task_key, "target_role": tpl.target_role}),
            )
        )
        assigned_ids.append(emp.id)

    _append_audit(
        db,
        actor=user,
        action="task_template_created",
        target_type="task_template",
        target_id=tpl.task_key,
        details={"target_role": tpl.target_role, "assigned_employee_ids": assigned_ids},
    )
    db.commit()
    return TaskTemplateCreateOut(
        task_key=tpl.task_key,
        title=tpl.title,
        target_role=tpl.target_role,
        assigned_employee_ids=assigned_ids,
    )


@router.get("/hr/overview", response_model=HROverviewOut)
def get_hr_overview(
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> HROverviewOut:
    _require_hr(user)
    all_employees = db.query(Employee).all()
    mgr_names = {e.id: e.name for e in all_employees}
    joiners = sorted([e for e in all_employees if e.role_type == "joiner"], key=lambda e: e.name)
    managers = [e for e in all_employees if e.role_type in ("manager", "hr")]

    templates_by_key = {t.task_key: t for t in db.query(TaskTemplate).all()}
    tasks_by_emp: dict[str, list[EmployeeTask]] = defaultdict(list)
    for t in db.query(EmployeeTask).all():
        tasks_by_emp[t.employee_id].append(t)

    surveys_by_emp: dict[str, list[Survey]] = defaultdict(list)
    all_surveys = db.query(Survey).all()
    for s in all_surveys:
        surveys_by_emp[s.employee_id].append(s)

    today = get_demo_today(db)
    summaries = [
        _build_summary(j, tasks_by_emp[j.id], surveys_by_emp[j.id], templates_by_key, mgr_names, today=today)
        for j in joiners
    ]

    # Phase breakdown across all joiner tasks
    phase_counts: dict[str, dict[str, int]] = defaultdict(lambda: {"completed": 0, "in_progress": 0, "not_started": 0, "total": 0})
    for j in joiners:
        for t in tasks_by_emp[j.id]:
            tpl = templates_by_key.get(t.task_key)
            if tpl is None:
                continue
            bucket = phase_counts[tpl.phase]
            bucket["total"] += 1
            bucket[t.status] = bucket.get(t.status, 0) + 1

    phase_breakdown = {
        phase: {
            **counts,
            "completion_pct": round((counts["completed"] / counts["total"]) * 100.0, 1) if counts["total"] else 0.0,
        }
        for phase, counts in phase_counts.items()
    }

    # Department averages
    dept_groups: dict[str, list[EmployeeSummaryOut]] = defaultdict(list)
    for s in summaries:
        dept_groups[s.employee.department].append(s)
    department_averages = {
        dept: {
            "count": len(items),
            "avg_progress_pct": round(sum(i.metrics.overall_progress_pct for i in items) / len(items), 1),
            "avg_health_score": round(sum(i.metrics.health_score for i in items) / len(items), 1),
            "locked_count": sum(1 for i in items if i.metrics.sensitive_access_status == "LOCKED"),
        }
        for dept, items in dept_groups.items()
    }

    # Critical path rollup
    critical_path_rollup = [
        {
            "employee_id": s.employee.id,
            "employee_name": s.employee.name,
            **b.model_dump(),
        }
        for s in summaries
        for b in s.metrics.critical_path_blockers
    ]
    critical_path_rollup.sort(key=lambda r: -r["blocked_days"])

    survey_summary = {
        "total_responses": len(all_surveys),
        "avg_score": round(sum(s.score for s in all_surveys) / len(all_surveys), 2) if all_surveys else None,
        "by_type": {
            stype: {
                "count": len(group),
                "avg_score": round(sum(x.score for x in group) / len(group), 2),
            }
            for stype in ("day_30", "day_90")
            if (group := [s for s in all_surveys if s.survey_type == stype])
        },
    }

    return HROverviewOut(
        total_joiners=len(joiners),
        avg_progress_pct=round(sum(s.metrics.overall_progress_pct for s in summaries) / len(summaries), 1) if summaries else 0.0,
        avg_health_score=round(sum(s.metrics.health_score for s in summaries) / len(summaries), 1) if summaries else 0.0,
        locked_access_count=sum(1 for s in summaries if s.metrics.sensitive_access_status == "LOCKED"),
        phase_breakdown=phase_breakdown,
        department_averages=department_averages,
        manager_load=compute_manager_load(managers, joiners, tasks_by_emp, templates_by_key, today=today),
        process_debt=compute_process_debt(joiners, tasks_by_emp, templates_by_key, today=today),
        critical_path_rollup=critical_path_rollup,
        survey_summary=survey_summary,
        joiners=summaries,
    )


@router.get("/hr/audit-logs", response_model=list[AuditLogOut])
def get_audit_logs(
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AuditLogOut]:
    _require_hr(user)
    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).all()
    return [AuditLogOut.model_validate(l) for l in logs]


@router.get("/employees/{employee_id}/my-data", response_model=DSARExportOut, response_model_exclude_none=False)
def export_my_data(
    employee_id: str,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DSARExportOut:
    emp = db.get(Employee, employee_id)
    if emp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    if user.role_type != "hr" and user.id != emp.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: only HR or the employee themselves can export this data",
        )

    all_emps = {e.id: e for e in db.query(Employee).all()}
    manager = all_emps.get(emp.manager_id) if emp.manager_id else None
    templates_by_key = {t.task_key: t for t in db.query(TaskTemplate).all()}
    emp_tasks = db.query(EmployeeTask).filter_by(employee_id=emp.id).all()
    surveys = db.query(Survey).filter_by(employee_id=emp.id).order_by(Survey.submitted_at.desc()).all()
    events = (
        db.query(ActivityEvent)
        .filter(
            ActivityEvent.employee_id == emp.id,
            ActivityEvent.event_type.notin_(["manual_note", "negative_survey_escalated"]),
        )
        .order_by(ActivityEvent.created_at.desc())
        .all()
    )

    today = get_demo_today(db)
    raw_metrics = compute_employee_metrics(emp, emp_tasks, templates_by_key, surveys, today=today)
    raw_tasks = build_task_items(emp_tasks, templates_by_key, today=today)

    clean_events: list[DSARActivityEventOut] = []
    for e in events:
        actor = all_emps.get(e.actor_id) if e.actor_id else None
        parsed_meta: dict | None = None
        if e.metadata_json:
            try:
                loaded = json.loads(e.metadata_json)
                if isinstance(loaded, dict):
                    cleaned = {
                        k: v
                        for k, v in loaded.items()
                        if not (k.endswith("_id") or k.endswith("_ids"))
                    }
                    if cleaned:
                        parsed_meta = cleaned
            except json.JSONDecodeError:
                parsed_meta = None

        clean_events.append(
            DSARActivityEventOut(
                event_type=e.event_type,
                title=e.title,
                actor_name=actor.name if actor else None,
                actor_role=actor.role_type if actor else None,
                importance=e.importance,
                created_at=e.created_at,
                metadata=parsed_meta,
            )
        )

    _append_audit(
        db,
        actor=user,
        action="dsar_export",
        target_type="employee",
        target_id=emp.id,
        details={"exported_by": user.id},
    )
    db.commit()

    return DSARExportOut(
        exported_at=datetime.now(timezone.utc),
        employee=DSAREmployeeOut(
            name=emp.name,
            email=emp.email,
            department=emp.department,
            designation=emp.designation,
            entity=emp.entity,
            role_type=emp.role_type,
            manager_name=manager.name if manager else None,
            buddy_name=emp.buddy_name,
            join_date=emp.join_date,
            current_phase=emp.current_phase,
        ),
        metrics=DSARMetricsOut(
            overall_progress_pct=raw_metrics.overall_progress_pct,
            joiner_output_pct=raw_metrics.joiner_output_pct,
            company_delivery_pct=raw_metrics.company_delivery_pct,
            completed_tasks=raw_metrics.completed_tasks,
            total_tasks=raw_metrics.total_tasks,
            overdue_tasks=raw_metrics.overdue_tasks,
            sensitive_access_status=raw_metrics.sensitive_access_status,
            days_to_first_win=raw_metrics.days_to_first_win,
            first_win_completed=raw_metrics.first_win_completed,
            critical_path_blockers=raw_metrics.critical_path_blockers,
        ),
        tasks=[
            DSARTaskOut(
                task_key=t.task_key,
                title=t.title,
                description=t.description,
                phase=t.phase,
                timeline_label=t.timeline_label,
                pillar=t.pillar,
                owner_type=t.owner_type,
                status=t.status,
                due_date=t.due_date,
                completed_at=t.completed_at,
                feedback_note=t.feedback_note,
                overdue_days=t.overdue_days,
                is_blocked=t.is_blocked,
                depends_on_key=t.depends_on_key,
                is_compliance=t.is_compliance,
                is_first_win=t.is_first_win,
            )
            for t in raw_tasks
        ],
        surveys=[
            DSARSurveyOut(
                survey_type=s.survey_type,
                score=s.score,
                comment=s.comment,
                submitted_at=s.submitted_at,
            )
            for s in surveys
        ],
        activity_events=clean_events,
    )

