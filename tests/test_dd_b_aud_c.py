"""争用失败测：连点同一申请业务双行而审计仍空或缺锁。

真正的失败面是「写成功但审计漏记」。并发下要保证：同一 apply_no 的两次
并发提交只产生一行业务行、一行 create 审计；且不留无审计的业务行。
"""
from __future__ import annotations

import threading


def _counts():
    import db
    from db import fetch_one

    with db.connect() as conn:
        apps = fetch_one(conn, "SELECT COUNT(*) AS n FROM dock_applications")["n"]
        creates = fetch_one(
            conn,
            "SELECT COUNT(*) AS n FROM audit_log "
            "WHERE entity='dock_applications' AND action='create'",
        )["n"]
        by_no = fetch_one(
            conn,
            "SELECT apply_no, COUNT(*) AS n FROM dock_applications GROUP BY apply_no",
        )
    return apps, creates, by_no


PAYLOAD = {
    "ship_id": 1,
    "apply_no": "DA-RACE-001",
    "planned_berth": "3号坞位",
    "planned_start": "2026-08-01 08:00",
    "planned_end": "2026-08-09 18:00",
    "priority": "高",
}


def test_concurrent_double_submit_single_business_single_audit(clean_db):
    """连点同一申请：业务单行 + create 审计单行，账实相符。"""
    from services.dock_intake import create_application

    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    def worker():
        try:
            barrier.wait(timeout=5)
            create_application(dict(PAYLOAD), "dispatcher")
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15)

    apps, creates, _ = _counts()
    assert apps == 1, "同一申请号连点应幂等收敛为一行业务行"
    assert creates == 1, "业务行与 create 审计必须一一对应（审计禁漏记）"


def test_race_leaves_no_orphan_business_row(clean_db):
    """并发写后不得存在无 create 审计的业务行。"""
    import db
    from db import fetch_all
    from services.dock_intake import create_application

    errors: list[BaseException] = []

    def worker(no: str):
        try:
            create_application({**PAYLOAD, "apply_no": no}, "dispatcher")
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(f"DA-RACE-1{i}",)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15)

    with db.connect() as conn:
        orphans = fetch_all(
            conn,
            """
            SELECT a.id, a.apply_no FROM dock_applications a
            LEFT JOIN audit_log l
              ON l.entity='dock_applications' AND l.action='create' AND l.entity_id=a.id
            WHERE l.id IS NULL
            """,
        )
    assert orphans == [], f"存在写成功但审计漏记的业务行: {orphans}"
