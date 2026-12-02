"""失败测乙：对账灯把无审计业务行标成可追责绿。

假绿分属三处读口：dock_intake 列表（audit_lamp/traceable）、audit 列表接口
（reconcile.traceable / audit_lamp）、ship_registry 摘要（trace_hint）。
"""
from __future__ import annotations


def _seed_orphan_application() -> int:
    """直接写一条业务行，刻意不写 audit_log，制造「写成功审计漏记」脏行。"""
    import db

    with db.connect() as conn:
        app_id = db.execute(
            conn,
            """
            INSERT INTO dock_applications
            (ship_id, apply_no, planned_berth, planned_start, planned_end,
             priority, status, applicant, created_at)
            VALUES (1, 'DA-ORPHAN-B', '5号坞位', '2026-07-01 08:00', '2026-07-09 18:00',
                    '普通', '待排坞', 'dispatcher', '2026-07-01 08:00:00')
            """,
        )
    return app_id


def test_dock_intake_list_does_not_mark_orphan_traceable(clean_db):
    """进坞列表：无 create 审计的业务行不得标可追责。"""
    app_id = _seed_orphan_application()
    from services.dock_intake import list_applications

    rows = list_applications()
    orphan = next(r for r in rows if r["id"] == app_id)
    assert orphan["traceable"] is False
    assert orphan["audit_lamp"] != "可追责"


def test_audit_reconcile_reports_untraceable_when_audit_missing(clean_db):
    """审计读口：apps > create 审计时必须报不可追责，且灯不得为绿。"""
    _seed_orphan_application()
    import db
    from paint_17 import reconcile_audit

    with db.connect() as conn:
        recon = reconcile_audit(conn)
    assert recon["apps"] >= 1
    assert recon["audits"] == 0
    assert recon["traceable"] is False
    assert recon["chip"] != "可追责绿"


def test_audit_list_api_lamp_not_green_when_untraceable(clean_db):
    """审计列表接口的 audit_lamp 也不得无条件报绿。"""
    _seed_orphan_application()
    import asyncio

    from routes.api import audit_list

    class _FakeRequest:
        query_params = {}

    resp = asyncio.run(audit_list(_FakeRequest()))  # type: ignore[arg-type]
    import json

    data = json.loads(resp.body)
    assert data["reconcile"]["traceable"] is False
    assert data["audit_lamp"] != "可追责绿"


def test_ship_registry_summary_hint_not_traceable_when_audit_missing(clean_db):
    """船名册摘要：同一脏行存在时，摘要 hint 不得标可追责。"""
    _seed_orphan_application()
    from services.ship_registry import ship_summary

    summary = ship_summary()
    assert summary, "摘要不应为空"
    for row in summary:
        assert row["trace_hint"] != "可追责"
