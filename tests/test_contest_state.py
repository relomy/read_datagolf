import sqlite3
from contextlib import closing

from read_datagolf.cli import read_datagolf


def _row(dk_id: int):
    return {
        "dk_id": dk_id,
        "sport": "GOLF",
        "name": "Contest",
        "start_date": "2024-01-01 00:00:00",
        "draft_group": 1,
        "total_prizes": 1000,
        "entries": 200,
        "positions_paid": 100,
        "entry_fee": 25,
        "entry_count": 0,
        "max_entry_count": 1,
        "completed": 0,
        "status": "LIVE",
    }


def _seed(db_path, row):
    # dk_results owns this table; the columns match its ContestDatabase.ensure_schema.
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute(
            """
            CREATE TABLE contests (
                dk_id INTEGER PRIMARY KEY,
                sport varchar(10) NOT NULL,
                name varchar(50) NOT NULL,
                start_date datetime NOT NULL,
                draft_group INTEGER NOT NULL,
                total_prizes INTEGER NOT NULL,
                entries INTEGER NOT NULL,
                positions_paid INTEGER,
                entry_fee INTEGER NOT NULL,
                entry_count INTEGER NOT NULL,
                max_entry_count INTEGER NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0,
                status TEXT,
                completed_at TEXT
            )
            """
        )
        columns = ", ".join(row)
        placeholders = ", ".join(f":{column}" for column in row)
        conn.execute(f"INSERT INTO contests ({columns}) VALUES ({placeholders})", row)
        conn.commit()


def test_contest_state_returns_none_without_env(monkeypatch):
    monkeypatch.delenv("DFS_STATE_DIR", raising=False)
    assert read_datagolf.get_live_golf_contest() is None


def test_contest_state_reads_live_contest(tmp_path, monkeypatch):
    monkeypatch.setenv("DFS_STATE_DIR", str(tmp_path))
    _seed(tmp_path / "contests.db", _row(99))
    row = read_datagolf.get_live_golf_contest()
    assert row is not None
    assert row.dk_id == 99


def test_contest_state_uses_live_only(tmp_path, monkeypatch):
    monkeypatch.setenv("DFS_STATE_DIR", str(tmp_path))
    _seed(tmp_path / "contests.db", _row(101) | {"status": "COMPLETE"})
    assert read_datagolf.get_live_golf_contest() is None
