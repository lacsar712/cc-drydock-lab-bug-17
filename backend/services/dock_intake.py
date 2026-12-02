"""进坞申请 service.

写成功审计漏记修复口：主表与 audit_log 的 create 行在同一事务内落库，
读口一律从 audit_log 反查可追责性，不再用旁路影子账册或硬编码绿灯。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one
from services.ship_registry import get_ship


def _audit_create_count(conn, app_id: int) -> int:
    row = fetch_one(
        conn,
        "SELECT COUNT(*) AS n FROM audit_log "
        "WHERE entity='dock_applications' AND action='create' AND entity_id=?",
        (app_id,),
    )
    return int(row["n"]) if row else 0


def list_applications(ship_id: int | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        base = """
        SELECT a.*, s.ship_name, s.imo_code,
               (SELECT COUNT(*) FROM audit_log l
                WHERE l.entity='dock_applications' AND l.action='create'
                  AND l.entity_id=a.id) AS audit_create_count
        FROM dock_applications a
        JOIN ships s ON s.id = a.ship_id
        """
        if ship_id:
            rows = fetch_all(conn, base + " WHERE a.ship_id = ? ORDER BY a.id DESC", (ship_id,))
        else:
            rows = fetch_all(conn, base + " ORDER BY a.id DESC")
        for r in rows:
            audited = int(r.pop("audit_create_count", 0) or 0) > 0
            r["audit_lamp"] = "可追责" if audited else "审计缺失"
            r["traceable"] = audited
        return rows


def create_application(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    ship = get_ship(int(payload["ship_id"]))
    if not ship:
        raise ValueError("船舶不存在")
    apply_no = str(payload["apply_no"])
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        # 串行化同号连点：先取写锁，再判存，再落主表 + 审计，一并提交。
        conn.execute("BEGIN IMMEDIATE")
        existing = fetch_one(
            conn,
            "SELECT id FROM dock_applications WHERE apply_no = ?",
            (apply_no,),
        )
        if existing:
            aid = int(existing["id"])
        else:
            aid = execute(
                conn,
                """
                INSERT INTO dock_applications
                (ship_id, apply_no, planned_berth, planned_start, planned_end,
                 priority, status, applicant, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(payload["ship_id"]),
                    apply_no,
                    payload["planned_berth"],
                    payload["planned_start"],
                    payload["planned_end"],
                    payload.get("priority", "普通"),
                    payload.get("status", "待排坞"),
                    actor,
                    now,
                ),
            )
            execute(
                conn,
                "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) "
                "VALUES (?,?,?,?,?,?)",
                (actor, "create", "dock_applications", aid, apply_no, now),
            )
    rows = list_applications()
    return next((r for r in rows if r["id"] == aid), {})


def advance_application(app_id: int, new_status: str, actor: str) -> dict[str, Any] | None:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        execute(
            conn,
            "UPDATE dock_applications SET status = ? WHERE id = ?",
            (new_status, app_id),
        )
        row = fetch_one(conn, "SELECT ship_id FROM dock_applications WHERE id = ?", (app_id,))
        if row and new_status == "进坞中":
            execute(
                conn,
                "UPDATE ships SET dock_status = '坞内检修' WHERE id = ?",
                (row["ship_id"],),
            )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "advance", "dock_applications", app_id, new_status, now),
        )
    with connect() as conn:
        return fetch_one(
            conn,
            """
            SELECT a.*, s.ship_name FROM dock_applications a
            JOIN ships s ON s.id = a.ship_id WHERE a.id = ?
            """,
            (app_id,),
        )
