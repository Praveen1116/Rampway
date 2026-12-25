from datetime import date, datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

TaskStatus = Literal["not_started", "in_progress", "completed"]
SurveyType = Literal["day_30", "day_90"]
Phase = Literal["pre_joining", "onboarding", "post_onboarding"]
Pillar = Literal["understand", "connect", "build", "contribute"]
OwnerType = Literal["joiner", "manager", "hr", "it"]


class EmployeeOut(BaseModel):
    id: str
    name: str
    email: str
    department: str
    designation: str
    entity: str
    role_type: str
    manager_id: Optional[str] = None
    buddy_name: Optional[str] = None
    join_date: date
    current_phase: str

    model_config = {"from_attributes": True}


class TaskItemOut(BaseModel):
    id: int
    task_key: str
    title: str
    description: str
    phase: str
    timeline_label: str
    pillar: str
    owner_type: str
    owner_id: Optional[str] = None
    depends_on_key: Optional[str] = None
    is_compliance: bool
    is_first_win: bool
    target_role: str
    sla_days: int
    status: str
    due_date: date
    completed_at: Optional[datetime] = None
    feedback_note: Optional[str] = None
    overdue_days: int = 0
    is_blocked: bool = False


class BlockerOut(BaseModel):
    task_key: str
    title: str
    owner_type: str
    status: str
    blocked_task_keys: list[str]
    blocked_days: int


class EmployeeMetricsOut(BaseModel):
    overall_progress_pct: float
    joiner_output_pct: float
    company_delivery_pct: float
    completed_tasks: int
    total_tasks: int
    overdue_tasks: int
    sensitive_access_status: Literal["LOCKED", "UNLOCKED"]
    health_score: int
    risk_signals: list[str]
    critical_path_blockers: list[BlockerOut]
    days_to_first_win: Optional[int] = None
    first_win_completed: bool
    preflight_status: Literal["READY", "AT_RISK"]


class EmployeeSummaryOut(BaseModel):
    employee: EmployeeOut
    manager_name: Optional[str] = None
    welcome_line: str
    metrics: EmployeeMetricsOut


class SurveyOut(BaseModel):
    id: int
    employee_id: str
    survey_type: str
    score: Optional[int] = None
    comment: Optional[str] = None
    redacted: bool = False
    submitted_at: datetime

    model_config = {"from_attributes": True}


class ActivityEventOut(BaseModel):
    id: int
    employee_id: str
    event_type: str
    title: str
    actor_id: Optional[str] = None
    importance: str
    metadata_json: str
    created_at: datetime

    model_config = {"from_attributes": True}


class DashboardOut(BaseModel):
    employee: EmployeeOut
    manager: Optional[EmployeeOut] = None
    welcome_line: str
    metrics: EmployeeMetricsOut
    tasks: list[TaskItemOut]
    surveys: list[SurveyOut]
    recent_events: list[ActivityEventOut]


class TaskPatchIn(BaseModel):
    status: Optional[TaskStatus] = None
    feedback_note: Optional[str] = None


class SurveyCreateIn(BaseModel):
    employee_id: Optional[str] = None
    survey_type: SurveyType
    score: int = Field(..., ge=1, le=5)
    comment: Optional[str] = Field(default=None, max_length=1000)


class TaskTemplateCreateIn(BaseModel):
    task_key: str = Field(..., min_length=3, max_length=80, pattern=r"^[a-z0-9_]+$")
    title: str = Field(..., min_length=3, max_length=160)
    description: str = Field(..., min_length=3)
    phase: Phase
    timeline_label: str = Field(..., min_length=2, max_length=40)
    pillar: Pillar
    owner_type: OwnerType
    depends_on_key: Optional[str] = None
    is_compliance: bool = False
    target_role: str = Field(default="all", min_length=2, max_length=120)
    is_first_win: bool = False
    sla_days: int = Field(default=14, ge=-30, le=120)


class TaskTemplateCreateOut(BaseModel):
    task_key: str
    title: str
    target_role: str
    assigned_employee_ids: list[str]


class AuditLogOut(BaseModel):
    id: int
    actor_id: Optional[str] = None
    actor_role: str
    action: str
    target_type: str
    target_id: str
    pii_masked: bool
    details_json: str
    created_at: datetime

    model_config = {"from_attributes": True}


class ManagerLoadOut(BaseModel):
    manager_id: str
    manager_name: str
    department: str
    active_joiners: int
    overdue_company_tasks: int


class ProcessDebtOut(BaseModel):
    task_key: str
    title: str
    owner_type: str
    affected_joiner_count: int
    affected_employee_ids: list[str]


class HROverviewOut(BaseModel):
    total_joiners: int
    avg_progress_pct: float
    avg_health_score: float
    locked_access_count: int
    phase_breakdown: dict[str, dict[str, Any]]
    department_averages: dict[str, dict[str, Any]]
    manager_load: list[ManagerLoadOut]
    process_debt: list[ProcessDebtOut]
    critical_path_rollup: list[dict[str, Any]]
    survey_summary: dict[str, Any]
    joiners: list[EmployeeSummaryOut]


class DSAREmployeeOut(BaseModel):
    name: str
    email: str
    department: str
    designation: str
    entity: str
    role_type: str
    manager_name: Optional[str] = None
    buddy_name: Optional[str] = None
    join_date: date
    current_phase: str


class DSARMetricsOut(BaseModel):
    overall_progress_pct: float
    joiner_output_pct: float
    company_delivery_pct: float
    completed_tasks: int
    total_tasks: int
    overdue_tasks: int
    sensitive_access_status: Literal["LOCKED", "UNLOCKED"]
    days_to_first_win: Optional[int] = None
    first_win_completed: bool
    critical_path_blockers: list[BlockerOut]


class DSARTaskOut(BaseModel):
    task_key: str
    title: str
    description: str
    phase: str
    timeline_label: str
    pillar: str
    owner_type: str
    status: str
    due_date: date
    completed_at: Optional[datetime] = None
    feedback_note: Optional[str] = None
    overdue_days: int = 0
    is_blocked: bool = False
    depends_on_key: Optional[str] = None
    is_compliance: bool = False
    is_first_win: bool = False


class DSARSurveyOut(BaseModel):
    survey_type: str
    score: Optional[int] = None
    comment: Optional[str] = None
    submitted_at: datetime


class DSARActivityEventOut(BaseModel):
    event_type: str
    title: str
    actor_name: Optional[str] = None
    actor_role: Optional[str] = None
    importance: str
    created_at: datetime
    metadata: Optional[dict[str, Any]] = None


class DSARExportOut(BaseModel):
    exported_at: datetime
    employee: DSAREmployeeOut
    metrics: DSARMetricsOut
    tasks: list[DSARTaskOut]
    surveys: list[DSARSurveyOut]
    activity_events: list[DSARActivityEventOut]

