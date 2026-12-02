"""同事务双写联查影子对账：主表行与 create 审计行同时存在或同时缺失。

本测锁定「审计必随主写」的事务边界：审计插入失败时业务行必须回滚，
不得留下写成功却审计空的影子行。
"""
from __future__ import annotations


def _counts() -> tuple[int, int]:
    import db
    from db import fetch_one

    with db.connect() as conn:
        apps = fetch_one(conn, "SELECT COUNT(*) AS n FROM dock_applications")["n"]
        creates = fetch_one(
            conn,
            "SELECT COUNT(*) AS n FROM audit_log "
            "WHERE entity='dock_applications' AND action='create'",
        )["n"]
    return apps, creates


def test_audit_insert_failure_rolls_back_business_row(clean_db, monkeypatch):
    """audit_log 插入抛错时，dock_applications 主行必须随事务回滚。"""
    import db
    from services import dock_intake

    real_execute = db.execute

    def sabotage(conn, sql, params=()):
        if "INSERT INTO audit_log" in sql and "dock_applications" in str(params):
            raise RuntimeError("模拟审计写入失败")
        return real_execute(conn, sql, params)

    # dock_intake imports execute by name; patch both the module and db alias.
    monkeypatch.setattr(dock_intake, "execute", sabotage)

    try:
        dock_intake.create_application(
            {
                "ship_id": 1,
                "apply_no": "DA-TX-ROLLBACK",
                "planned_berth": "4号坞位",
                "planned_start": "2026-09-01 08:00",
                "planned_end": "2026-09-09 18:00",
                "priority": "普通",
            },
            "dispatcher",
        )
    except RuntimeError:
        pass

    apps, creates = _counts()
    assert apps == 0, "审计写失败却留下业务行：影子行未回滚"
    assert creates == 0


def test_healthy_write_keeps_one_to_one(clean_db):
    """健康写路径：业务行与 create 审计行严格一对一。"""
    from services.dock_intake import create_application

    create_application(
        {
            "ship_id": 1,
            "apply_no": "DA-TX-OK",
            "planned_berth": "4号坞位",
            "planned_start": "2026-09-01 08:00",
            "planned_end": "2026-09-09 18:00",
            "priority": "普通",
        },
        "dispatcher",
    )
    apps, creates = _counts()
    assert apps == 1 and creates == 1
