from __future__ import annotations

import json
from datetime import datetime
from urllib.parse import unquote

from dfs_common.sheets import SheetClient

from read_datagolf.dfs_sheet_repository import DfsSheetRepository
from read_datagolf.dfs_sheet_service import DfsSheetService


class FakeResponse:
    status_code = 200

    def __init__(self, payload):
        self._payload = payload
        self.content = json.dumps(payload).encode()

    def json(self):
        return self._payload


class FakeSession:
    """Answers the Sheets v4 requests that SheetClient sends."""

    def __init__(self, values_by_range=None):
        self.values_by_range = values_by_range or {}
        self.updated = []
        self.cleared = []

    def request(self, method, url, params=None, json=None, timeout=None):
        _, _, path = url.partition("/spreadsheets/abc")
        cell_range = unquote(path.removeprefix("/values/"))
        if method == "GET" and not path:
            return FakeResponse({"sheets": []})
        if method == "GET" and path.startswith("/values/"):
            return FakeResponse({"values": self.values_by_range.get(cell_range, [])})
        if method == "PUT" and path.startswith("/values/"):
            self.updated.append((cell_range, json))
            return FakeResponse({})
        if method == "POST" and cell_range.endswith(":clear"):
            cell_range = cell_range.removesuffix(":clear")
            self.cleared.append(cell_range)
            return FakeResponse({"clearedRange": cell_range})
        raise AssertionError(f"Unexpected request: {method} {url}")


def _make_sheet(sport, values_by_range=None):
    session = FakeSession(values_by_range=values_by_range)
    client = SheetClient(spreadsheet_id="abc", session=session)
    repo = DfsSheetRepository(client)
    return DfsSheetService(repo, sport), session


def test_service_init_and_get_players():
    values_by_range = {
        "GOLF!A1:E1": [["Name", "Other"]],
        "GOLF!A2:E": [["Alice", "x"], ["Bob", "y"]],
    }
    sheet, _session = _make_sheet("GOLF", values_by_range=values_by_range)

    assert sheet.get_players() == ["Alice", "Bob"]


def test_service_clear_and_write_methods():
    values_by_range = {
        "GOLF!A1:E1": [["Name"]],
        "GOLF!A2:E": [["Alice"]],
    }
    sheet, session = _make_sheet("GOLF", values_by_range=values_by_range)

    sheet.clear_standings()
    sheet.clear_lineups()
    sheet.write_players([["A"]])
    sheet.write_column("F", [["B"]])
    sheet.write_columns("F", "J", [["C", "D", "E", "F", "G"]])
    sheet.write_lineup_range([["X"]])

    assert session.cleared == ["GOLF!A2:E", "GOLF!L8:Z56"]
    assert session.updated[0][0] == "GOLF!A2:E"
    assert session.updated[1][0] == "GOLF!F2:F"
    assert session.updated[2][0] == "GOLF!F2:J"
    assert session.updated[3][0] == "GOLF!L8:Z56"


def test_service_header_writes():
    values_by_range = {
        "GOLF!A1:E1": [["Name"]],
        "GOLF!A2:E": [["Alice"]],
    }
    sheet, session = _make_sheet("GOLF", values_by_range=values_by_range)

    sheet.add_last_updated(datetime(2024, 1, 2, 3, 4, 5))
    sheet.add_contest_details("Contest", 10)
    sheet.add_min_cash(5)
    sheet.add_non_cashing_info([["A", "B"]])
    sheet.add_train_info([["C", "D"]])

    ranges = [call[0] for call in session.updated]
    assert "GOLF!L1:Q1" in ranges
    assert "GOLF!X1:Y1" in ranges
    assert "GOLF!W1:W1" in ranges
    assert "GOLF!X3:Y16" in ranges
    assert "GOLF!AA3:AM10" in ranges


def test_get_lineup_values():
    values_by_range = {
        "GOLF!A1:E1": [["Name"]],
        "GOLF!A2:E": [["Alice"]],
        "GOLF!L8:Z56": [["L1"]],
    }
    sheet, _session = _make_sheet("GOLF", values_by_range=values_by_range)

    assert sheet.get_lineup_values() == [["L1"]]
