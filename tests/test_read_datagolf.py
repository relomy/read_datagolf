import json
import logging
import runpy
import sys
from pathlib import Path

import pytest
from synthetic_live_payload import golfer_row, synthetic_payload

import read_datagolf.cli.read_datagolf as read_datagolf
import read_datagolf.datagolf_api as datagolf_api
from read_datagolf.live import parse_live_field


class FakeSheetService:
    def __init__(self, _repo, sport):
        self.sport = sport
        self.writes = []

    def get_players(self):
        return ["JOHN DOE", "JANE ROE"]

    def write_columns(self, start_col, end_col, values, start_row=2):
        self.writes.append((start_col, end_col, values, start_row))


def _live_inputs(*golfers):
    """A payload of golfers ``(dg_name, place, score, thru, today, cut)`` as the CLI sees it."""
    rows = [
        golfer_row(
            index,
            name,
            current_pos=place,
            current_score=score,
            thru=thru,
            today=today,
            cut=cut,
        )
        for index, (name, place, score, thru, today, cut) in enumerate(golfers, start=1)
    ]
    payload = {**synthetic_payload(), "main": rows}
    return parse_live_field(payload), datagolf_api.build_players_dict(payload, payload)


DOE = ("Doe, John", "1", -1, "F", -2, 0.1)
POSTON = ("Poston, J.T.", "3", -3, "9", -1, 0.98)
DOE_ROW = ["1", "-1", "F", "-2", "10%"]


def test_get_dg_ranks_empty_players():
    field, dict_players = _live_inputs(DOE)

    with pytest.raises(Exception, match="No data found"):
        read_datagolf.get_dg_ranks([], field, dict_players)


def test_get_dg_ranks_exact_match():
    field, dict_players = _live_inputs(DOE)

    assert read_datagolf.get_dg_ranks(["John Doe"], field, dict_players) == [DOE_ROW]


def test_get_dg_ranks_exact_match_ignores_periods_and_case(caplog):
    field, dict_players = _live_inputs(POSTON)

    with caplog.at_level(logging.INFO):
        values = read_datagolf.get_dg_ranks(["JT POSTON"], field, dict_players)

    assert values == [["3", "-3", "9", "-1", "98%"]]
    assert not any("auto-matched" in record.message for record in caplog.records)


def test_get_dg_ranks_auto_matches_a_close_name_and_logs_it(caplog):
    field, dict_players = _live_inputs(DOE)

    with caplog.at_level(logging.INFO):
        values = read_datagolf.get_dg_ranks(["Jon Doe"], field, dict_players)

    assert values == [DOE_ROW]
    assert any("Jon Doe: auto-matched to Doe, John" in r.message for r in caplog.records)


def test_get_dg_ranks_applies_the_packaged_name_corrections():
    field, dict_players = _live_inputs(("Kim, S.H.", "T7", -5, "F", -3, 1))

    values = read_datagolf.get_dg_ranks(["Seonghyeon Kim"], field, dict_players)

    assert values == [["T7", "-5", "F", "-3", "100%"]]


def test_get_dg_ranks_gives_one_datagolf_golfer_to_one_sheet_name():
    field, dict_players = _live_inputs(("Spaun, Jonny", "2", -4, "F", -2, 1))

    values = read_datagolf.get_dg_ranks(["Jon Spaun", "Johnny Spaun"], field, dict_players)

    assert values == [["???", "", "", "", ""], ["2", "-4", "F", "-2", "100%"]]


def test_get_dg_ranks_fills_every_row_of_a_repeated_sheet_name():
    field, dict_players = _live_inputs(DOE)

    values = read_datagolf.get_dg_ranks(["John Doe", "John Doe"], field, dict_players)

    assert values == [DOE_ROW, DOE_ROW]


def test_get_dg_ranks_unmatched_logs_candidates(caplog):
    field, dict_players = _live_inputs(("Spaun, Jonathan", "1", -1, "F", -2, 0.1), DOE)

    with caplog.at_level(logging.WARNING):
        values = read_datagolf.get_dg_ranks(["J.J. Spaun"], field, dict_players)

    assert values == [["???", "", "", "", ""]]
    messages = [record.message for record in caplog.records]
    assert any("jj spaun unmatched; best candidate jonathan spaun scored" in m for m in messages)
    assert any("jj spaun unmatched; top candidates: jonathan spaun (" in m for m in messages)
    assert any("API contains last-name matches: jonathan spaun" in m for m in messages)


def test_get_dg_ranks_unmatched_logs_when_last_name_missing(caplog):
    field, dict_players = _live_inputs(("Hisatsune, Ryo", "1", -1, "F", -2, 0.1))

    with caplog.at_level(logging.WARNING):
        values = read_datagolf.get_dg_ranks(["JJ Spaun"], field, dict_players)

    assert values == [["???", "", "", "", ""]]
    assert any(
        "API has no players with last name spaun" in record.message for record in caplog.records
    )


def test_parse_args_force_run():
    args = read_datagolf.parse_args(["--force-run"])
    assert args.force_run is True


def test_should_run_with_live_contest(monkeypatch):
    monkeypatch.setenv("DG_USE_CONTEST_STATE", "1")
    monkeypatch.setattr(read_datagolf, "get_live_golf_contest", lambda: object())
    assert read_datagolf.should_run(force_run=False) is True


def test_get_live_golf_contest_uses_dfs_common(monkeypatch):
    class LiveRow:
        status = "LIVE"

    monkeypatch.setattr(read_datagolf.state, "contests_db_path", lambda: "/tmp/contests.db")
    monkeypatch.setattr(
        read_datagolf.contests,
        "get_live_contest",
        lambda db_path, sport: (
            LiveRow() if db_path == "/tmp/contests.db" and sport == "GOLF" else None
        ),
    )

    row = read_datagolf.get_live_golf_contest()
    assert row is not None
    assert row.status == "LIVE"


def test_should_not_run_without_live_contest(monkeypatch):
    monkeypatch.setenv("DG_USE_CONTEST_STATE", "1")
    monkeypatch.setenv("DFS_STATE_DIR", "/tmp/dfs_state")
    monkeypatch.setattr(read_datagolf, "get_live_golf_contest", lambda: None)
    assert read_datagolf.should_run(force_run=False) is False


def test_should_run_skips_lookup_when_contest_state_disabled(monkeypatch):
    def _fail():
        raise AssertionError("contest lookup should not run")

    monkeypatch.delenv("DG_USE_CONTEST_STATE", raising=False)
    monkeypatch.delenv("DFS_STATE_DIR", raising=False)
    monkeypatch.setattr(read_datagolf, "get_live_golf_contest", _fail)
    settings = read_datagolf.common_config.ReadDataGolfSettings(
        spreadsheet_id=None,
        dfs_state_dir=None,
        dg_use_contest_state=False,
        dg_save_api=False,
    )
    assert read_datagolf.should_run(force_run=False, settings=settings) is True


def test_should_run_uses_settings_when_env_missing(monkeypatch):
    def _return_live():
        return object()

    monkeypatch.delenv("DG_USE_CONTEST_STATE", raising=False)
    monkeypatch.delenv("DFS_STATE_DIR", raising=False)
    monkeypatch.setattr(read_datagolf, "get_live_golf_contest", _return_live)
    settings = read_datagolf.common_config.ReadDataGolfSettings(
        spreadsheet_id=None,
        dfs_state_dir="/tmp/state",
        dg_use_contest_state=True,
        dg_save_api=False,
    )
    assert read_datagolf.should_run(force_run=False, settings=settings) is True


def test_force_run_skips_lookup_logs(monkeypatch, caplog):
    def _fail():
        raise RuntimeError("boom")

    monkeypatch.setenv("DFS_STATE_DIR", "/tmp/dfs-state")
    monkeypatch.setattr(read_datagolf, "get_live_golf_contest", _fail)
    with caplog.at_level(logging.INFO):
        assert read_datagolf.should_run(force_run=True) is True
    assert "--force-run enabled" in caplog.text


def test_main_exits_without_live_contest(monkeypatch, caplog):
    monkeypatch.setenv("DG_USE_CONTEST_STATE", "1")
    monkeypatch.setenv("DFS_STATE_DIR", "/tmp/dfs_state")
    monkeypatch.setattr(read_datagolf, "get_live_golf_contest", lambda: None)

    def _boom(*_args, **_kwargs):
        raise AssertionError("fetch_main_data should not run")

    monkeypatch.setattr(read_datagolf, "fetch_main_data", _boom)
    with caplog.at_level(logging.INFO):
        read_datagolf.main([])
    assert "No live contests found; exiting." in caplog.text


def test_main_writes_data_and_saves_api(monkeypatch, tmp_path):
    full_data = {"full": "data"}
    dict_players = {
        "JOHN DOE": {
            "place": "1",
            "total_score": "-1",
            "thru_hole": "F",
            "today_score": "-2",
            "perc_make_cut": "10%",
        }
    }
    dg_ranks = [["1", "-1", "F", "-2", "10%"]]
    dg_probs = [["-1", None, "10%"]]

    monkeypatch.setenv("DG_SAVE_API", "1")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(read_datagolf, "fetch_main_data", lambda *args, **kwargs: full_data)
    monkeypatch.setattr(read_datagolf, "parse_live_field", lambda data: "field")
    monkeypatch.setattr(read_datagolf, "build_players_dict", lambda *args, **kwargs: dict_players)
    monkeypatch.setattr(read_datagolf, "get_dg_ranks", lambda *args, **kwargs: dg_ranks)
    monkeypatch.setattr(read_datagolf, "build_cutline_probs", lambda *args, **kwargs: dg_probs)
    monkeypatch.setattr(
        read_datagolf,
        "build_dfs_sheet_service",
        lambda sport, **_kwargs: FakeSheetService(None, sport),
    )
    monkeypatch.setattr(
        read_datagolf,
        "build_dfs_sheet_service",
        lambda sport, **_kwargs: FakeSheetService(None, sport),
    )
    monkeypatch.setattr(read_datagolf, "strftime", lambda *_args, **_kwargs: "20240203_040506")

    read_datagolf.main(["--force-run"])

    saved = tmp_path / "datagolf_full_20240203_040506.json"
    assert saved.exists()
    assert json.loads(saved.read_text()) == full_data


def test_main_skips_empty_writes(monkeypatch):
    monkeypatch.setattr(read_datagolf, "fetch_main_data", lambda *args, **kwargs: {"full": "data"})
    monkeypatch.setattr(read_datagolf, "parse_live_field", lambda data: "field")
    monkeypatch.setattr(
        read_datagolf, "build_players_dict", lambda *args, **kwargs: {"JOHN DOE": {}}
    )
    monkeypatch.setattr(read_datagolf, "get_dg_ranks", lambda *args, **kwargs: [])
    monkeypatch.setattr(read_datagolf, "build_cutline_probs", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        read_datagolf,
        "build_dfs_sheet_service",
        lambda sport, **_kwargs: FakeSheetService(None, sport),
    )

    read_datagolf.main(["--force-run"])


def test_main_help_exits_without_runtime(monkeypatch):
    def _boom(*_args, **_kwargs):
        raise AssertionError("fetch_main_data should not run for --help")

    monkeypatch.setattr(read_datagolf, "fetch_main_data", _boom)

    with pytest.raises(SystemExit) as exc:
        read_datagolf.main(["--help"])

    assert exc.value.code == 0


def test_main_block_runs(monkeypatch):
    monkeypatch.setenv("DG_SAVE_API", "0")
    monkeypatch.setattr(read_datagolf.app_logging, "configure_logging", lambda: None)
    monkeypatch.setattr(read_datagolf, "load_dotenv", lambda *_args, **_kwargs: False)
    monkeypatch.setattr(sys, "argv", ["read_datagolf.py", "--force-run"])
    monkeypatch.setattr(datagolf_api, "fetch_main_data", lambda *args, **kwargs: {"full": "data"})
    monkeypatch.setattr(
        datagolf_api,
        "build_players_dict",
        lambda *args, **kwargs: {
            "JOHN DOE": {
                "place": "1",
                "total_score": "-1",
                "thru_hole": "F",
                "today_score": "-2",
                "perc_make_cut": "10%",
            }
        },
    )
    monkeypatch.setattr(datagolf_api, "build_cutline_probs", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        read_datagolf,
        "build_dfs_sheet_service",
        lambda sport, **_kwargs: FakeSheetService(None, sport),
    )

    wrapper_path = Path(__file__).resolve().parents[1] / "read_datagolf.py"
    src_path = str(wrapper_path.parent / "src")
    if src_path in sys.path:
        sys.path.remove(src_path)
    sys.path.append(src_path)
    runpy.run_path(str(wrapper_path), run_name="__main__")


@pytest.mark.parametrize(
    "mangle",
    [
        lambda payload: payload.pop("others"),
        lambda payload: payload["others"].pop("iso"),
        lambda payload: payload["others"].update(iso="not a time"),
    ],
    ids=["no-others", "no-iso", "bad-iso"],
)
def test_main_still_writes_the_sheet_when_the_live_field_does_not_parse(monkeypatch, mangle):
    """The CLI only needs names and stats; a payload the library rejects must not stop it."""
    payload = synthetic_payload()  # a fresh copy each call
    payload["main"] = [golfer_row(1, "Doe, John", current_pos="1")]
    mangle(payload)
    sheets = []

    def build_sheet(sport, **_kwargs):
        sheets.append(FakeSheetService(None, sport))
        return sheets[-1]

    monkeypatch.setattr(read_datagolf, "fetch_main_data", lambda *args, **kwargs: payload)
    monkeypatch.setattr(read_datagolf, "build_dfs_sheet_service", build_sheet)

    read_datagolf.main(["--force-run"])

    writes = {(start, end): values for start, end, values, _ in sheets[0].writes}
    assert writes[("F", "J")][0][0] == "1"  # JOHN DOE matched by exact name
    assert writes[("F", "J")][1] == ["???", "", "", "", ""]
