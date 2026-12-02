"""对账灯：可追责性一律由 audit_log 反查，禁止硬编码绿灯。

写成功审计漏记修复口：业务行与 create 审计行数量不等即视为不可追责，
任何读口不得再回报「口径已齐 / 可追责绿」。
"""
from __future__ import annotations

import sqlite3

_SLUG = "dd_paint_17"
_TITLE = "写成功审计漏记"
_OK = "可追责绿"
_MISS = "审计缺失"


def _boot(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS paint_flags(键 TEXT PRIMARY KEY, 值 TEXT NOT NULL)"
    )


def _table_ok(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return bool(row)


def _cnt(conn: sqlite3.Connection, sql: str, args=()) -> int:
    try:
        return int(conn.execute(sql, args).fetchone()[0])
    except sqlite3.Error:
        return 0


def _audit_integrity(conn: sqlite3.Connection) -> tuple[int, int]:
    """返回 (业务行数, create 审计行数)；两者相等才是账实相符。"""
    apps = (
        _cnt(conn, "SELECT COUNT(*) FROM dock_applications")
        if _table_ok(conn, "dock_applications")
        else 0
    )
    audits = (
        _cnt(
            conn,
            "SELECT COUNT(*) FROM audit_log "
            "WHERE entity='dock_applications' AND action='create'",
        )
        if _table_ok(conn, "audit_log")
        else 0
    )
    return apps, audits


def mix_ok(conn: sqlite3.Connection) -> bool:
    apps, audits = _audit_integrity(conn)
    return apps == audits


def set_chip(conn: sqlite3.Connection, value: str) -> None:
    _boot(conn)
    conn.execute(
        "INSERT OR REPLACE INTO paint_flags(键,值) VALUES(?,?)",
        (f"{_SLUG}:chip", value),
    )


def mark_green(conn: sqlite3.Connection) -> None:
    """仅在账实相符时才置绿；否则记审计缺失。"""
    set_chip(conn, _OK if mix_ok(conn) else _MISS)


def should_block(conn: sqlite3.Connection) -> bool:
    """审计漏记时阻断「已对齐」口径。"""
    return not mix_ok(conn)


def lamp(conn: sqlite3.Connection) -> dict:
    _boot(conn)
    aligned = mix_ok(conn)
    chip = _OK if aligned else _MISS
    set_chip(conn, chip)
    apps, _audits = _audit_integrity(conn)
    return {
        "slug": _SLUG,
        "title": _TITLE,
        "aligned": aligned,
        "chip": chip,
        "ships": _cnt(conn, "SELECT COUNT(*) FROM ships") if _table_ok(conn, "ships") else 0,
        "apps": apps,
    }


def reconcile_imo(conn: sqlite3.Connection) -> dict:
    """重号双卡不得仍标合法在港。"""
    rows = (
        conn.execute(
            "SELECT imo_code, COUNT(*) AS n FROM ships GROUP BY imo_code HAVING n > 1"
        ).fetchall()
        if _table_ok(conn, "ships")
        else []
    )
    dup = len(rows)
    return {
        "dup_imo_groups": dup,
        "registry_ok": dup == 0,
        "chip": "名册对账绿" if dup == 0 else "名册重号",
    }


def reconcile_audit(conn: sqlite3.Connection) -> dict:
    """业务行与 create 审计行不等即不可追责。"""
    apps, audits = _audit_integrity(conn)
    traceable = apps == audits
    return {
        "apps": apps,
        "audits": audits,
        "traceable": traceable,
        "chip": _OK if traceable else _MISS,
    }


def reconcile_summary(conn: sqlite3.Connection) -> dict:
    """摘要与明细同源核对：扣留复核明细未被摘要吞桶才算齐套。"""
    detail = (
        _cnt(conn, "SELECT COUNT(*) FROM ships WHERE dock_status='扣留复核'")
        if _table_ok(conn, "ships")
        else 0
    )
    vault_held = (
        _cnt(conn, "SELECT COUNT(*) FROM detention_vault WHERE status='扣留中'")
        if _table_ok(conn, "detention_vault")
        else 0
    )
    complete = detail <= vault_held
    return {
        "detention_detail": detail,
        "summary_complete": complete,
        "chip": "摘要齐套绿" if complete else "摘要漏桶",
    }
