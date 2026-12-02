"""Shared fixtures for drydock-bug-17 (写成功审计漏记) reproductions."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

# db.py binds DATA_DIR at import time. Pin a writable dir before any test
# module imports db so the default container path /data is never touched.
os.environ.setdefault(
    "DRYDOCK_DATA", tempfile.mkdtemp(prefix="drydock-dd17-")
)


@pytest.fixture()
def clean_db(tmp_path, monkeypatch):
    """Point the DB layer at a fresh per-test directory, schema initialised.

    Overriding both DATA_DIR and DB_PATH keeps these tests independent of
    whichever module-level DRYDOCK_DATA another test file happened to set.
    """
    import db

    data_dir = Path(tempfile.mkdtemp(prefix="drydock-dd17-", dir=str(tmp_path)))
    monkeypatch.setattr(db, "DATA_DIR", data_dir)
    monkeypatch.setattr(db, "DB_PATH", data_dir / "drydock.sqlite3")
    db.ensure_data_dir()
    db.init_schema()
    # Minimal registry row so dock applications satisfy the ship FK.
    with db.connect() as conn:
        db.execute(
            conn,
            """
            INSERT INTO ships (imo_code, ship_name, ship_type, gross_tonnage,
                               flag_state, dock_status, last_drydock_at, notes, created_at)
            VALUES ('9000001', '复现船', '散货船', 1000.0, '中国', '在港待坞',
                    NULL, 'bug17 fixture', '2026-05-01 00:00:00')
            """,
        )
    yield db
