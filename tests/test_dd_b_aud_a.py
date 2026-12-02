"""失败测甲：进坞正式行在、审计 create 行仍缺。

夹具「申请已落库审计仍空」：主表提交成功后，audit_log 里必须出现对应
entity='dock_applications' action='create' 且 entity_id 指向该申请的行。
"""
from __future__ import annotations

from db import fetch_all, fetch_one


def _audit_create_rows_for(app_id: int) -> list[dict]:
    import db

    with db.connect() as conn:
        return fetch_all(
            conn,
            "SELECT * FROM audit_log "
            "WHERE entity='dock_applications' AND action='create' AND entity_id=?",
            (app_id,),
        )


def test_create_application_row_lands(clean_db):
    """业务行确实落库（复现前提）。"""
    from services.dock_intake import create_application

    row = create_application(
        {
            "ship_id": 1,
            "apply_no": "DA-AUD-A-001",
            "planned_berth": "1号坞位",
            "planned_start": "2026-06-01 08:00",
            "planned_end": "2026-06-10 18:00",
            "priority": "普通",
        },
        "dispatcher",
    )
    assert row["id"] > 0
    import db

    with db.connect() as conn:
        persisted = fetch_one(
            conn, "SELECT * FROM dock_applications WHERE id=?", (row["id"],)
        )
    assert persisted is not None
    assert persisted["apply_no"] == "DA-AUD-A-001"


def test_create_application_writes_audit_create_row(clean_db):
    """写成功必须留下 create 审计行；当前缺陷下为空 → 红。"""
    from services.dock_intake import create_application

    row = create_application(
        {
            "ship_id": 1,
            "apply_no": "DA-AUD-A-002",
            "planned_berth": "2号坞位",
            "planned_start": "2026-06-02 08:00",
            "planned_end": "2026-06-11 18:00",
            "priority": "高",
        },
        "dispatcher",
    )
    audits = _audit_create_rows_for(int(row["id"]))
    assert len(audits) == 1, "主表已落库但 audit_log 缺 create 行（写成功审计漏记）"
    audit = audits[0]
    assert audit["actor"] == "dispatcher"
    assert audit["detail"] == "DA-AUD-A-002"
    assert audit["created_at"]


def test_audit_append_is_atomic_with_main_insert(clean_db):
    """主写失败不得留下孤立审计；计数恒等是审计必随主写的凭证。"""
    from services.dock_intake import create_application

    create_application(
        {
            "ship_id": 1,
            "apply_no": "DA-AUD-A-003",
            "planned_berth": "3号坞位",
            "planned_start": "2026-06-03 08:00",
            "planned_end": "2026-06-12 18:00",
            "priority": "普通",
        },
        "dispatcher",
    )
    import db

    with db.connect() as conn:
        apps = fetch_one(conn, "SELECT COUNT(*) AS n FROM dock_applications")["n"]
        creates = fetch_one(
            conn,
            "SELECT COUNT(*) AS n FROM audit_log "
            "WHERE entity='dock_applications' AND action='create'",
        )["n"]
    assert creates == apps, "业务行与 create 审计行数量不等：审计未随主写"
