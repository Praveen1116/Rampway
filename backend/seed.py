"""Idempotent seed script for Rampway (run via: python -m backend.seed)."""

import json
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy.orm import Session

from backend.db import SessionLocal, init_db
from backend.models import ActivityEvent, AuditLog, Employee, EmployeeTask, Survey, TaskTemplate

# 4 Managers / HR (demo contacts aligned with docs/05_support_directory.pdf)
LEADERS = [
    {
        "id": "mgr_rahul",
        "name": "Rahul Verma",
        "email": "rahul.verma-demo@acevector.example",
        "department": "Technology",
        "designation": "Engineering Manager",
        "entity": "Snapdeal",
        "role_type": "manager",
        "manager_id": None,
        "buddy_name": None,
        "days_ago": 730,
        "current_phase": "active",
    },
    {
        "id": "mgr_neha",
        "name": "Neha Kapoor",
        "email": "neha.kapoor-demo@acevector.example",
        "department": "Technology",
        "designation": "Product Engineering Manager",
        "entity": "Unicommerce",
        "role_type": "manager",
        "manager_id": None,
        "buddy_name": None,
        "days_ago": 680,
        "current_phase": "active",
    },
    {
        "id": "hr_ananya",
        "name": "Ananya Sharma",
        "email": "ananya.sharma-demo@acevector.example",
        "department": "HR",
        "designation": "People Operations Lead",
        "entity": "Snapdeal",
        "role_type": "hr",
        "manager_id": None,
        "buddy_name": None,
        "days_ago": 910,
        "current_phase": "active",
    },
    {
        "id": "mgr_vikram",
        "name": "Vikram Singh",
        "email": "vikram.singh-demo@acevector.example",
        "department": "Customer Success",
        "designation": "Customer Success Manager",
        "entity": "Shipway",
        "role_type": "manager",
        "manager_id": None,
        "buddy_name": None,
        "days_ago": 540,
        "current_phase": "active",
    },
]

# 5 Fictional PDF New Joiners
JOINERS = [
    {
        "id": "emp_aarav",
        "name": "Aarav Mehta",
        "email": "aarav.mehta-demo@acevector.example",
        "department": "Technology",
        "designation": "Software Engineer",
        "entity": "Snapdeal",
        "role_type": "joiner",
        "manager_id": "mgr_rahul",
        "buddy_name": "Karan Joshi",
        "days_ago": 24,
        "current_phase": "onboarding",
    },
    {
        "id": "emp_priya",
        "name": "Priya Nair",
        "email": "priya.nair-demo@acevector.example",
        "department": "Technology",
        "designation": "Product Engineer",
        "entity": "Unicommerce",
        "role_type": "joiner",
        "manager_id": "mgr_neha",
        "buddy_name": "Divya Menon",
        "days_ago": 14,
        "current_phase": "onboarding",
    },
    {
        "id": "emp_rohan",
        "name": "Rohan Gupta",
        "email": "rohan.gupta-demo@acevector.example",
        "department": "HR",
        "designation": "Talent Acquisition Associate",
        "entity": "Snapdeal",
        "role_type": "joiner",
        "manager_id": "hr_ananya",
        "buddy_name": "Meera Kulkarni",
        "days_ago": 82,
        "current_phase": "post_onboarding",
    },
    {
        "id": "emp_sneha",
        "name": "Sneha Iyer",
        "email": "sneha.iyer-demo@acevector.example",
        "department": "HR",
        "designation": "People Operations Associate",
        "entity": "Stellaro",
        "role_type": "joiner",
        "manager_id": "hr_ananya",
        "buddy_name": "Ritu Deshmukh",
        "days_ago": 11,
        "current_phase": "onboarding",
    },
    {
        "id": "emp_kabir",
        "name": "Kabir Malhotra",
        "email": "kabir.malhotra-demo@acevector.example",
        "department": "Customer Success",
        "designation": "Customer Success Associate",
        "entity": "Shipway",
        "role_type": "joiner",
        "manager_id": "mgr_vikram",
        "buddy_name": "Siddharth Rao",
        "days_ago": 21,
        "current_phase": "onboarding",
    },
]

# Exact 22 LaUnChpad tasks (6 Pre-Joining, 12 Onboarding Day 1-30, 4 Post-Onboarding Day 30-90)
LAUNCHPAD_TASKS = [
    # --- Pre-Joining (6) ---
    {
        "task_key": "pre_joining_docs",
        "title": "Joining Documentation",
        "description": "Submit ID proofs, education certificates, prior-employment docs, and bank verification.",
        "phase": "pre_joining",
        "timeline_label": "Day -14 to -7",
        "pillar": "understand",
        "owner_type": "joiner",
        "depends_on_key": None,
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": -10,
    },
    {
        "task_key": "welcome_communication",
        "title": "Welcome Communication",
        "description": "Send Day-1 arrival logistics, schedule, and team welcome email.",
        "phase": "pre_joining",
        "timeline_label": "Day -10",
        "pillar": "connect",
        "owner_type": "hr",
        "depends_on_key": "pre_joining_docs",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": -9,
    },
    {
        "task_key": "manager_brief",
        "title": "Manager Briefing",
        "description": "Align hiring manager on joining readiness, Day-1 plan, and buddy pairing.",
        "phase": "pre_joining",
        "timeline_label": "Day -7",
        "pillar": "connect",
        "owner_type": "manager",
        "depends_on_key": "welcome_communication",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": -7,
    },
    {
        "task_key": "success_measures",
        "title": "Success Measures & Expectations",
        "description": "Draft 30/60/90-day outcomes and role success metrics prior to Day 1.",
        "phase": "pre_joining",
        "timeline_label": "Day -5",
        "pillar": "understand",
        "owner_type": "manager",
        "depends_on_key": "manager_brief",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": -5,
    },
    {
        "task_key": "manager_buddy_calls",
        "title": "Manager & Buddy Intro Calls",
        "description": "Host warm pre-joining intro call with hiring manager and assigned buddy.",
        "phase": "pre_joining",
        "timeline_label": "Day -3",
        "pillar": "connect",
        "owner_type": "manager",
        "depends_on_key": "manager_brief",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": -3,
    },
    {
        "task_key": "pre_joining_readiness",
        "title": "Pre-Joining Readiness Check",
        "description": "Confirm device preferences, Day-1 reporting time, and pending forms.",
        "phase": "pre_joining",
        "timeline_label": "Day -1",
        "pillar": "build",
        "owner_type": "joiner",
        "depends_on_key": "pre_joining_docs",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": -1,
    },
    # --- Onboarding · Day 1-30 (12) ---
    {
        "task_key": "joining_essentials",
        "title": "Joining Essentials & Welcome Kit",
        "description": "Reception check-in, ID badge issuance, welcome kit, and HR document verification.",
        "phase": "onboarding",
        "timeline_label": "Day 1",
        "pillar": "understand",
        "owner_type": "hr",
        "depends_on_key": "pre_joining_readiness",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": 1,
    },
    {
        "task_key": "business_orientation",
        "title": "Business Orientation",
        "description": "Walk through AceVector's ecosystem (Snapdeal, Unicommerce/Shipway, Stellaro/Rangita) and values.",
        "phase": "onboarding",
        "timeline_label": "Day 1-2",
        "pillar": "understand",
        "owner_type": "hr",
        "depends_on_key": "joining_essentials",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": 2,
    },
    {
        "task_key": "workspace_systems_setup",
        "title": "Workspace & Systems Setup",
        "description": "Provision laptop, corporate email, MFA, Slack, GitHub/Jira, and VPN access.",
        "phase": "onboarding",
        "timeline_label": "Day 1-2",
        "pillar": "build",
        "owner_type": "it",
        "depends_on_key": "joining_essentials",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": 2,
    },
    {
        "task_key": "meet_buddy_team_lunch",
        "title": "Meet Your Buddy & Team Lunch",
        "description": "First-day welcome lunch and introductions with teammates and stakeholders.",
        "phase": "onboarding",
        "timeline_label": "Day 1",
        "pillar": "connect",
        "owner_type": "manager",
        "depends_on_key": "joining_essentials",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": 1,
    },
    {
        "task_key": "support_directory",
        "title": "Employee Support Directory Walkthrough",
        "description": "Share HR, People Partner, IT Helpdesk, Security, Admin, and IC/POSH contacts.",
        "phase": "onboarding",
        "timeline_label": "Day 1-2",
        "pillar": "understand",
        "owner_type": "hr",
        "depends_on_key": "joining_essentials",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": 2,
    },
    {
        "task_key": "posh_pii_training",
        "title": "POSH & PII Training",
        "description": "Mandatory Week-1 POSH awareness quiz and PII handling acknowledgement. Unlocks sensitive system access.",
        "phase": "onboarding",
        "timeline_label": "Week 1",
        "pillar": "understand",
        "owner_type": "joiner",
        "depends_on_key": "joining_essentials",
        "is_compliance": True,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": 5,
    },
    {
        "task_key": "job_specific_training",
        "title": "Job-Specific Training",
        "description": "Complete core functional playbooks, tooling modules, and domain walkthroughs.",
        "phase": "onboarding",
        "timeline_label": "Day 3-14",
        "pillar": "build",
        "owner_type": "joiner",
        "depends_on_key": "workspace_systems_setup",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": 14,
    },
    {
        "task_key": "role_expectations_goals",
        "title": "Role Expectations & 30/60/90 Goal Setting",
        "description": "Finalize measurable 30/60/90-day goals and weekly 1:1 cadence with hiring manager.",
        "phase": "onboarding",
        "timeline_label": "Day 5-7",
        "pillar": "build",
        "owner_type": "manager",
        "depends_on_key": "meet_buddy_team_lunch",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": 7,
    },
    {
        "task_key": "role_shadowing",
        "title": "Role Shadowing & Buddy Check-in",
        "description": "Shadow key workflows, customer calls, or code reviews alongside buddy and peers.",
        "phase": "onboarding",
        "timeline_label": "Day 7-15",
        "pillar": "connect",
        "owner_type": "joiner",
        "depends_on_key": "job_specific_training",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": 15,
    },
    {
        "task_key": "functional_business_overview",
        "title": "Functional & Business Overview",
        "description": "Deep-dive on business metrics, cross-team dependencies, and group KPIs.",
        "phase": "onboarding",
        "timeline_label": "Day 10-18",
        "pillar": "understand",
        "owner_type": "manager",
        "depends_on_key": "business_orientation",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": 18,
    },
    {
        "task_key": "manager_feedback_checkin",
        "title": "Manager Feedback & Mid-Check-in",
        "description": "Structured Day-20 progress feedback, blocker removal, and growth coaching.",
        "phase": "onboarding",
        "timeline_label": "Day 18-20",
        "pillar": "contribute",
        "owner_type": "manager",
        "depends_on_key": "job_specific_training",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": 20,
    },
    {
        "task_key": "go_live_readiness",
        "title": "Go-Live Readiness & Sign-Off",
        "description": "Confirm independent ownership readiness and lift any remaining shadow guardrails.",
        "phase": "onboarding",
        "timeline_label": "Day 25-30",
        "pillar": "contribute",
        "owner_type": "manager",
        "depends_on_key": "manager_feedback_checkin",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": 28,
    },
    # --- Post-Onboarding · Day 30-90 (4) ---
    {
        "task_key": "survey_day_30",
        "title": "30-Day Experience Survey",
        "description": "Share candid feedback on pre-joining, orientation, tooling, and manager support.",
        "phase": "post_onboarding",
        "timeline_label": "Day 30",
        "pillar": "contribute",
        "owner_type": "joiner",
        "depends_on_key": "go_live_readiness",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": 30,
    },
    {
        "task_key": "skip_level_alignment",
        "title": "Skip-Level & Role Alignment Discussion",
        "description": "Check-in with skip-level leader on role fit, career trajectory, and team collaboration.",
        "phase": "post_onboarding",
        "timeline_label": "Day 45-60",
        "pillar": "connect",
        "owner_type": "manager",
        "depends_on_key": "survey_day_30",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": 50,
    },
    {
        "task_key": "milestone_review_90",
        "title": "90-Day Milestone Check-in & People Review",
        "description": "Formal Day-90 milestone review capturing achievements, readiness, and next-quarter goals.",
        "phase": "post_onboarding",
        "timeline_label": "Day 80-90",
        "pillar": "contribute",
        "owner_type": "hr",
        "depends_on_key": "skip_level_alignment",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": 85,
    },
    {
        "task_key": "survey_day_90",
        "title": "90-Day Experience Survey",
        "description": "Final onboarding pulse survey covering clarity, belonging, and impact readiness.",
        "phase": "post_onboarding",
        "timeline_label": "Day 90",
        "pillar": "contribute",
        "owner_type": "joiner",
        "depends_on_key": "milestone_review_90",
        "is_compliance": False,
        "target_role": "all",
        "is_first_win": False,
        "sla_days": 90,
    },
]

# 1 role-specific "First Real Win" milestone task per designation
FIRST_WIN_TASKS = [
    {
        "task_key": "first_win_swe",
        "title": "First Real Win: Ship Production Bug Fix",
        "description": "Submit, review, and merge your first scoped PR to production with test coverage.",
        "phase": "onboarding",
        "timeline_label": "Day 14-21",
        "pillar": "contribute",
        "owner_type": "joiner",
        "depends_on_key": "job_specific_training",
        "is_compliance": False,
        "target_role": "Software Engineer",
        "is_first_win": True,
        "sla_days": 21,
    },
    {
        "task_key": "first_win_pe",
        "title": "First Real Win: End-to-End Feature Slice",
        "description": "Deliver one instrumented UI/API feature slice from spec to staging demo.",
        "phase": "onboarding",
        "timeline_label": "Day 14-21",
        "pillar": "contribute",
        "owner_type": "joiner",
        "depends_on_key": "job_specific_training",
        "is_compliance": False,
        "target_role": "Product Engineer",
        "is_first_win": True,
        "sla_days": 21,
    },
    {
        "task_key": "first_win_ta",
        "title": "First Real Win: Close First Candidate Pipeline",
        "description": "Independently source, screen, and hand off a calibrated candidate slate to a hiring manager.",
        "phase": "onboarding",
        "timeline_label": "Day 14-21",
        "pillar": "contribute",
        "owner_type": "joiner",
        "depends_on_key": "job_specific_training",
        "is_compliance": False,
        "target_role": "Talent Acquisition Associate",
        "is_first_win": True,
        "sla_days": 21,
    },
    {
        "task_key": "first_win_po",
        "title": "First Real Win: Run Weekly Onboarding Ops Audit",
        "description": "Complete one end-to-end documentation and compliance tracker audit for a joining batch.",
        "phase": "onboarding",
        "timeline_label": "Day 14-21",
        "pillar": "contribute",
        "owner_type": "joiner",
        "depends_on_key": "posh_pii_training",
        "is_compliance": False,
        "target_role": "People Operations Associate",
        "is_first_win": True,
        "sla_days": 21,
    },
    {
        "task_key": "first_win_cs",
        "title": "First Real Win: Lead Live Merchant QBR Call",
        "description": "Own agenda, health metrics, and action follow-up for your first live customer check-in.",
        "phase": "onboarding",
        "timeline_label": "Day 14-21",
        "pillar": "contribute",
        "owner_type": "joiner",
        "depends_on_key": "job_specific_training",
        "is_compliance": False,
        "target_role": "Customer Success Associate",
        "is_first_win": True,
        "sla_days": 21,
    },
]

ALL_TEMPLATES = LAUNCHPAD_TASKS + FIRST_WIN_TASKS

# Per-joiner scenario status overrides (default is "not_started")
# Tuple: (completed_keys, in_progress_keys, notes_by_key, completed_day_offset_override)
SCENARIOS: dict[str, dict] = {
    # ~74% (17/23): Tech training & First Real Win done; manager feedback overdue blocking go-live!
    "emp_aarav": {
        "completed": {
            "pre_joining_docs", "welcome_communication", "manager_brief",
            "success_measures", "manager_buddy_calls", "pre_joining_readiness",
            "joining_essentials", "business_orientation", "workspace_systems_setup",
            "meet_buddy_team_lunch", "support_directory", "posh_pii_training",
            "job_specific_training", "role_expectations_goals", "role_shadowing",
            "functional_business_overview", "first_win_swe",
        },
        "in_progress": {"go_live_readiness"},
        "notes": {
            "job_specific_training": "Completed backend & API architecture modules ahead of schedule.",
            "first_win_swe": "Merged PR #142 resolving checkout timeout retry bug.",
            "manager_feedback_checkin": "Awaiting Rahul's structured Day-20 feedback before sign-off.",
        },
        "completed_days": {"first_win_swe": 19},
    },
    # ~43% (10/23): Job-specific training & role shadowing in progress
    "emp_priya": {
        "completed": {
            "pre_joining_docs", "welcome_communication", "manager_brief",
            "success_measures", "manager_buddy_calls", "pre_joining_readiness",
            "joining_essentials", "workspace_systems_setup", "meet_buddy_team_lunch",
            "posh_pii_training",
        },
        "in_progress": {"job_specific_training", "role_shadowing"},
        "notes": {
            "job_specific_training": "Working through Unicommerce OMS module 3 of 5.",
            "role_shadowing": "Shadowing sprint demos with Divya Menon this week.",
        },
        "completed_days": {},
    },
    # ~91% (21/23): Almost completed; 90-day milestone review approaching
    "emp_rohan": {
        "completed": {
            "pre_joining_docs", "welcome_communication", "manager_brief",
            "success_measures", "manager_buddy_calls", "pre_joining_readiness",
            "joining_essentials", "business_orientation", "workspace_systems_setup",
            "meet_buddy_team_lunch", "support_directory", "posh_pii_training",
            "job_specific_training", "role_expectations_goals", "role_shadowing",
            "functional_business_overview", "manager_feedback_checkin", "go_live_readiness",
            "survey_day_30", "skip_level_alignment", "first_win_ta",
        },
        "in_progress": {"milestone_review_90"},
        "notes": {
            "first_win_ta": "Delivered calibrated slate for 2 engineering roles in Week 3.",
            "milestone_review_90": "Scheduled with Ananya Sharma for next week.",
        },
        "completed_days": {"first_win_ta": 18},
    },
    # ~35% (8/23): POSH training overdue (LOCKED!) and business orientation in progress
    "emp_sneha": {
        "completed": {
            "pre_joining_docs", "welcome_communication", "manager_brief",
            "success_measures", "manager_buddy_calls", "pre_joining_readiness",
            "joining_essentials", "support_directory",
        },
        "in_progress": {"business_orientation", "workspace_systems_setup"},
        "notes": {
            "posh_pii_training": "Pending — sensitive HRIS and PII access remain LOCKED until completed.",
            "business_orientation": "Rescheduled session pending confirmation.",
        },
        "completed_days": {},
    },
    # ~61% (14/23): Customer & product training done; functional business overview overdue/pending
    "emp_kabir": {
        "completed": {
            "pre_joining_docs", "welcome_communication", "manager_brief",
            "success_measures", "manager_buddy_calls", "pre_joining_readiness",
            "joining_essentials", "business_orientation", "workspace_systems_setup",
            "meet_buddy_team_lunch", "support_directory", "posh_pii_training",
            "job_specific_training", "role_expectations_goals",
        },
        "in_progress": {"functional_business_overview", "role_shadowing", "first_win_cs"},
        "notes": {
            "job_specific_training": "Completed Shipway NDR & carrier routing certification.",
            "functional_business_overview": "Pending cross-team KPI review with Vikram Singh.",
        },
        "completed_days": {},
    },
}


def _owner_id_for(owner_type: str, emp: Employee) -> str:
    if owner_type == "joiner":
        return emp.id
    if owner_type == "manager":
        return emp.manager_id or "hr_ananya"
    return "hr_ananya"


def seed_database(db: Session, today: date | None = None) -> dict[str, int]:
    today = today or date.today()
    counts = {"employees": 0, "templates": 0, "tasks": 0, "surveys": 0, "events": 0, "audit_logs": 0}

    # 1. Seed leaders + joiners
    for row in LEADERS + JOINERS:
        if db.get(Employee, row["id"]) is None:
            db.add(
                Employee(
                    id=row["id"],
                    name=row["name"],
                    email=row["email"],
                    department=row["department"],
                    designation=row["designation"],
                    entity=row["entity"],
                    role_type=row["role_type"],
                    manager_id=row["manager_id"],
                    buddy_name=row["buddy_name"],
                    join_date=today - timedelta(days=row["days_ago"]),
                    current_phase=row["current_phase"],
                )
            )
            counts["employees"] += 1
    db.flush()

    # 2. Seed task templates (22 LaUnChpad + 5 role-specific First Real Win)
    for tpl in ALL_TEMPLATES:
        exists = db.query(TaskTemplate).filter_by(task_key=tpl["task_key"]).first()
        if exists is None:
            db.add(TaskTemplate(**tpl))
            counts["templates"] += 1
    db.flush()

    templates = db.query(TaskTemplate).all()

    # 3. Seed employee_tasks for each joiner
    for jrow in JOINERS:
        emp = db.get(Employee, jrow["id"])
        assert emp is not None
        scenario = SCENARIOS[emp.id]
        completed_set = scenario["completed"]
        in_progress_set = scenario["in_progress"]
        notes = scenario["notes"]
        comp_days = scenario["completed_days"]

        for tpl in templates:
            if tpl.target_role != "all" and tpl.target_role != emp.designation:
                continue
            existing = (
                db.query(EmployeeTask)
                .filter_by(employee_id=emp.id, task_key=tpl.task_key)
                .first()
            )
            if existing is not None:
                continue

            if tpl.task_key in completed_set:
                status = "completed"
                day_offset = comp_days.get(tpl.task_key, tpl.sla_days)
                comp_date = min(today, emp.join_date + timedelta(days=day_offset))
                completed_at = datetime.combine(comp_date, time(11, 30), tzinfo=timezone.utc)
            elif tpl.task_key in in_progress_set:
                status = "in_progress"
                completed_at = None
            else:
                status = "not_started"
                completed_at = None

            db.add(
                EmployeeTask(
                    employee_id=emp.id,
                    task_key=tpl.task_key,
                    status=status,
                    due_date=emp.join_date + timedelta(days=tpl.sla_days),
                    completed_at=completed_at,
                    owner_id=_owner_id_for(tpl.owner_type, emp),
                    feedback_note=notes.get(tpl.task_key),
                )
            )
            counts["tasks"] += 1
    db.flush()

    # 4. Seed sample Day-30 survey (Rohan — positive)
    if db.query(Survey).filter_by(employee_id="emp_rohan", survey_type="day_30").first() is None:
        db.add(
            Survey(
                employee_id="emp_rohan",
                survey_type="day_30",
                score=5,
                comment="Very smooth onboarding! Buddy check-ins and clear goals helped me ship quickly.",
                submitted_at=datetime.now(timezone.utc) - timedelta(days=50),
            )
        )
        counts["surveys"] += 1

    # 5. Seed initial activity_events (only if empty so reruns are idempotent)
    if db.query(ActivityEvent).count() == 0:
        now = datetime.now(timezone.utc)
        initial_events = [
            ActivityEvent(
                employee_id="emp_aarav",
                event_type="task_completed",
                title="Aarav completed First Real Win: Ship Production Bug Fix",
                actor_id="emp_aarav",
                importance="high",
                metadata_json=json.dumps({"task_key": "first_win_swe"}),
                created_at=now - timedelta(days=5),
            ),
            ActivityEvent(
                employee_id="emp_aarav",
                event_type="blocker_flagged",
                title="Manager feedback check-in overdue — blocking Go-Live Readiness",
                actor_id="mgr_rahul",
                importance="high",
                metadata_json=json.dumps({"task_key": "manager_feedback_checkin"}),
                created_at=now - timedelta(days=1),
            ),
            ActivityEvent(
                employee_id="emp_priya",
                event_type="task_in_progress",
                title="Priya started role shadowing with Divya Menon",
                actor_id="emp_priya",
                importance="low",
                metadata_json=json.dumps({"task_key": "role_shadowing"}),
                created_at=now - timedelta(days=2),
            ),
            ActivityEvent(
                employee_id="emp_rohan",
                event_type="survey_submitted",
                title="Rohan submitted Day-30 Experience Survey (5/5)",
                actor_id="emp_rohan",
                importance="medium",
                metadata_json=json.dumps({"survey_type": "day_30", "score": 5}),
                created_at=now - timedelta(days=50),
            ),
            ActivityEvent(
                employee_id="emp_sneha",
                event_type="compliance_overdue",
                title="POSH & PII Training overdue — sensitive access remains LOCKED",
                actor_id="hr_ananya",
                importance="high",
                metadata_json=json.dumps({"task_key": "posh_pii_training"}),
                created_at=now - timedelta(hours=18),
            ),
            ActivityEvent(
                employee_id="emp_kabir",
                event_type="task_completed",
                title="Kabir completed Job-Specific Training (Shipway certification)",
                actor_id="emp_kabir",
                importance="medium",
                metadata_json=json.dumps({"task_key": "job_specific_training"}),
                created_at=now - timedelta(days=3),
            ),
        ]
        db.add_all(initial_events)
        counts["events"] += len(initial_events)

    # 6. Seed one initial audit log entry if empty
    if db.query(AuditLog).count() == 0:
        db.add(
            AuditLog(
                actor_id="system",
                actor_role="hr",
                action="seed_initialized",
                target_type="system",
                target_id="rampway_demo",
                pii_masked=True,
                details_json=json.dumps({"joiners": len(JOINERS), "templates": len(ALL_TEMPLATES)}),
            )
        )
        counts["audit_logs"] += 1

    db.commit()
    return counts


def main() -> None:
    init_db()
    with SessionLocal() as db:
        counts = seed_database(db)
    print(f"Seed complete: {counts}")


if __name__ == "__main__":
    main()

