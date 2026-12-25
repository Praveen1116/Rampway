from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Employee(Base):
    __tablename__ = "employees"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    department: Mapped[str] = mapped_column(String(80), nullable=False)
    designation: Mapped[str] = mapped_column(String(120), nullable=False)
    entity: Mapped[str] = mapped_column(String(40), nullable=False)  # Snapdeal / Unicommerce / Shipway / Stellaro
    role_type: Mapped[str] = mapped_column(String(20), nullable=False)  # joiner / manager / hr
    manager_id: Mapped[Optional[str]] = mapped_column(String(64), ForeignKey("employees.id"), nullable=True)
    buddy_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    join_date: Mapped[date] = mapped_column(Date, nullable=False)
    current_phase: Mapped[str] = mapped_column(String(32), nullable=False, default="onboarding")


class TaskTemplate(Base):
    __tablename__ = "task_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    phase: Mapped[str] = mapped_column(String(32), nullable=False)  # pre_joining / onboarding / post_onboarding
    timeline_label: Mapped[str] = mapped_column(String(40), nullable=False)
    pillar: Mapped[str] = mapped_column(String(24), nullable=False)  # understand / connect / build / contribute
    owner_type: Mapped[str] = mapped_column(String(20), nullable=False)  # joiner / manager / hr / it
    depends_on_key: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    is_compliance: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    target_role: Mapped[str] = mapped_column(String(120), nullable=False, default="all")
    is_first_win: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sla_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)


class EmployeeTask(Base):
    __tablename__ = "employee_tasks"
    __table_args__ = (UniqueConstraint("employee_id", "task_key", name="uq_employee_task"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    employee_id: Mapped[str] = mapped_column(String(64), ForeignKey("employees.id"), nullable=False, index=True)
    task_key: Mapped[str] = mapped_column(String(80), ForeignKey("task_templates.task_key"), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="not_started")  # not_started / in_progress / completed
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    owner_id: Mapped[Optional[str]] = mapped_column(String(64), ForeignKey("employees.id"), nullable=True)
    feedback_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class Survey(Base):
    __tablename__ = "surveys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    employee_id: Mapped[str] = mapped_column(String(64), ForeignKey("employees.id"), nullable=False, index=True)
    survey_type: Mapped[str] = mapped_column(String(16), nullable=False)  # day_30 / day_90
    score: Mapped[int] = mapped_column(Integer, nullable=False)  # 1-5
    comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ActivityEvent(Base):
    __tablename__ = "activity_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    employee_id: Mapped[str] = mapped_column(String(64), ForeignKey("employees.id"), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    actor_id: Mapped[Optional[str]] = mapped_column(String(64), ForeignKey("employees.id"), nullable=True)
    importance: Mapped[str] = mapped_column(String(16), nullable=False, default="low")  # low / medium / high
    metadata_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ActionQueueItem(Base):
    __tablename__ = "action_queue"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    target_owner_id: Mapped[str] = mapped_column(String(64), ForeignKey("employees.id"), nullable=False)
    target_role: Mapped[str] = mapped_column(String(20), nullable=False)
    action_type: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)  # ai_review / joiner_nudge / manager_digest
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="normal")  # critical / high / normal
    bundled_employee_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    draft_body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending_approval")
    outcome_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditLog(Base):
    """Append-only audit trail. No update or delete endpoints are exposed."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    actor_role: Mapped[str] = mapped_column(String(24), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    target_type: Mapped[str] = mapped_column(String(48), nullable=False)
    target_id: Mapped[str] = mapped_column(String(80), nullable=False)
    pii_masked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    details_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class AppState(Base):
    """Minimal persisted key-value config (e.g., demo clock offset)."""

    __tablename__ = "app_state"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(200), nullable=False, default="0")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ComplianceQuiz(Base):
    """HR-owned POSH & PII proof quiz generated from the active policy PDF."""

    __tablename__ = "compliance_quizzes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    policy_source: Mapped[str] = mapped_column(String(160), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    questions_json: Mapped[str] = mapped_column(Text, nullable=False)
    pass_threshold: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")  # draft / active / archived
    created_by: Mapped[str] = mapped_column(String(64), ForeignKey("employees.id"), nullable=False)
    approved_by: Mapped[Optional[str]] = mapped_column(String(64), ForeignKey("employees.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class ComplianceQuizAttempt(Base):
    """Deterministic grading record for each joiner attempt on a POSH & PII quiz."""

    __tablename__ = "compliance_quiz_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    quiz_id: Mapped[int] = mapped_column(Integer, ForeignKey("compliance_quizzes.id"), nullable=False, index=True)
    employee_id: Mapped[str] = mapped_column(String(64), ForeignKey("employees.id"), nullable=False, index=True)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    total: Mapped[int] = mapped_column(Integer, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

