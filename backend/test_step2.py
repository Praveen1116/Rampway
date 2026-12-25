"""Verification script for Step 2 (idempotent seed, scoring, RBAC, audit logs).

Uses a temporary SQLite copy so running tests does not pollute the seeded rampway.db.
Run via: .venv/bin/python -m backend.test_step2
"""

import os
import tempfile

# Point SQLITE_PATH to a clean temp DB before importing backend modules
_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()
os.environ["SQLITE_PATH"] = _tmp.name

from fastapi.testclient import TestClient  # noqa: E402

from backend.db import SessionLocal, init_db  # noqa: E402
from backend.main import app  # noqa: E402
from backend.models import ActivityEvent, AuditLog, Employee, EmployeeTask, TaskTemplate  # noqa: E402
from backend.seed import seed_database  # noqa: E402


def run() -> None:
    try:
        init_db()

        # 1. Seed idempotency check (run twice)
        with SessionLocal() as db:
            first = seed_database(db)
            second = seed_database(db)
            assert first["employees"] == 9, f"Expected 9 employees, got {first}"
            assert first["templates"] == 27, f"Expected 27 templates (22 base + 5 first_win), got {first}"
            assert first["tasks"] == 115, f"Expected 115 employee_tasks (5 * 23), got {first}"
            assert all(v == 0 for v in second.values()), f"Second seed was not idempotent: {second}"
            print(f"[PASS] Idempotent seed: run1={first}, run2={second}")

        client = TestClient(app)

        # 2. Demo users & health
        assert client.get("/health").json() == {"status": "ok", "app": "Rampway"}
        demo_users = client.get("/api/demo-users").json()
        assert len(demo_users) == 9
        print("[PASS] GET /health and /api/demo-users (9 users)")

        # 3. RBAC checks
        assert client.get("/api/employees").status_code == 401
        assert client.get("/api/hr/audit-logs", headers={"x-demo-user-id": "emp_aarav"}).status_code == 403
        assert client.get("/api/hr/overview", headers={"x-demo-user-id": "emp_aarav"}).status_code == 403
        assert client.get("/api/employees/emp_priya/dashboard", headers={"x-demo-user-id": "emp_aarav"}).status_code == 403
        assert client.get("/api/employees/emp_priya/my-data", headers={"x-demo-user-id": "emp_aarav"}).status_code == 403
        assert client.get("/api/employees/emp_priya/dashboard", headers={"x-demo-user-id": "mgr_rahul"}).status_code == 403
        print("[PASS] RBAC 401/403 enforcement verified")

        # 4. Sneha LOCKED compliance check
        sneha = client.get("/api/employees/emp_sneha/dashboard", headers={"x-demo-user-id": "emp_sneha"}).json()
        assert sneha["metrics"]["sensitive_access_status"] == "LOCKED"
        assert any("POSH" in s for s in sneha["metrics"]["risk_signals"])
        assert sneha["welcome_line"] == "Your first friends at Stellaro"
        print(
            f"[PASS] Sneha: progress={sneha['metrics']['overall_progress_pct']}%, "
            f"status={sneha['metrics']['sensitive_access_status']}, "
            f"health={sneha['metrics']['health_score']}"
        )

        # 5. Aarav manager-side blocker check
        aarav = client.get("/api/employees/emp_aarav/dashboard", headers={"x-demo-user-id": "emp_aarav"}).json()
        m = aarav["metrics"]
        assert m["joiner_output_pct"] > m["company_delivery_pct"], f"Expected joiner > company: {m}"
        assert any(b["task_key"] == "manager_feedback_checkin" for b in m["critical_path_blockers"])
        assert m["sensitive_access_status"] == "UNLOCKED"
        print(
            f"[PASS] Aarav: progress={m['overall_progress_pct']}%, "
            f"joiner={m['joiner_output_pct']}% > company={m['company_delivery_pct']}%, "
            f"days_to_first_win={m['days_to_first_win']}, "
            f"blockers={[b['task_key'] for b in m['critical_path_blockers']]}"
        )

        # 6. Manual bypass of POSH & PII blocked with 409; non-compliance task PATCH updates normally
        posh_task = next(t for t in sneha["tasks"] if t["task_key"] == "posh_pii_training")
        bypass_res = client.patch(
            f"/api/tasks/{posh_task['id']}",
            headers={"x-demo-user-id": "hr_ananya"},
            json={"status": "completed", "feedback_note": "Attempt manual bypass"},
        )
        assert bypass_res.status_code == 409, f"Expected 409 manual bypass block, got {bypass_res.status_code}"

        with SessionLocal() as db:
            ev_before = db.query(ActivityEvent).count()
            al_before = db.query(AuditLog).count()

        other_task = next(
            t for t in sneha["tasks"]
            if t["task_key"] != "posh_pii_training" and not t["is_compliance"] and not t["is_blocked"] and t["status"] != "completed"
        )
        patch_res = client.patch(
            f"/api/tasks/{other_task['id']}",
            headers={"x-demo-user-id": "hr_ananya"},
            json={"status": "in_progress", "feedback_note": "Checked progress"},
        )
        assert patch_res.status_code == 200

        with SessionLocal() as db:
            assert db.query(ActivityEvent).count() == ev_before + 1
            assert db.query(AuditLog).count() == al_before + 1
        print("[PASS] POSH manual bypass blocked (409) and PATCH /api/tasks/{id} appended activity_event + audit_log")

        # 7. Survey submit
        s_res = client.post(
            "/api/surveys",
            headers={"x-demo-user-id": "emp_aarav"},
            json={"survey_type": "day_30", "score": 2, "comment": "Manager feedback is delayed."},
        )
        assert s_res.status_code == 201
        print("[PASS] POST /api/surveys submitted and logged")

        # 8. HR-only live template adaptation for Product Engineer
        assert client.post(
            "/api/tasks/template",
            headers={"x-demo-user-id": "emp_priya"},
            json={
                "task_key": "pe_telemetry_review",
                "title": "Product Telemetry Review",
                "description": "Review funnel metrics",
                "phase": "onboarding",
                "timeline_label": "Day 15",
                "pillar": "build",
                "owner_type": "joiner",
                "target_role": "Product Engineer",
                "sla_days": 15,
            },
        ).status_code == 403

        tpl_res = client.post(
            "/api/tasks/template",
            headers={"x-demo-user-id": "hr_ananya"},
            json={
                "task_key": "pe_telemetry_review",
                "title": "Product Telemetry Review",
                "description": "Review funnel metrics and instrumentation standards",
                "phase": "onboarding",
                "timeline_label": "Day 15",
                "pillar": "build",
                "owner_type": "joiner",
                "target_role": "Product Engineer",
                "sla_days": 15,
            },
        )
        assert tpl_res.status_code == 201
        assert tpl_res.json()["assigned_employee_ids"] == ["emp_priya"]
        print("[PASS] POST /api/tasks/template auto-assigned to Product Engineer (emp_priya)")

        # 9. HR overview + audit logs + DSAR export
        ov = client.get("/api/hr/overview", headers={"x-demo-user-id": "hr_ananya"}).json()
        assert ov["total_joiners"] == 5
        assert len(ov["manager_load"]) == 4
        assert any(d["task_key"] == "role_shadowing" for d in ov["process_debt"])
        logs = client.get("/api/hr/audit-logs", headers={"x-demo-user-id": "hr_ananya"}).json()
        assert len(logs) >= 4
        dsar = client.get("/api/employees/emp_aarav/my-data", headers={"x-demo-user-id": "emp_aarav"}).json()
        assert dsar["employee"]["name"] == "Aarav Mehta"
        assert dsar["employee"]["manager_name"] == "Rahul Verma"
        assert "id" not in dsar["employee"] and "manager_id" not in dsar["employee"]
        assert "risk_signals" not in dsar["metrics"]
        print(
            f"[PASS] HR overview (avg_progress={ov['avg_progress_pct']}%, "
            f"process_debt={[d['task_key'] for d in ov['process_debt']]}), "
            f"audit_logs={len(logs)}, DSAR export OK"
        )
    finally:
        if os.path.exists(_tmp.name):
            os.unlink(_tmp.name)


if __name__ == "__main__":
    run()

