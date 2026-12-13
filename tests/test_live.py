"""Tests for the importable read_datagolf.live library."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from synthetic_live_payload import synthetic_body, synthetic_payload

from read_datagolf import live


def test_parse_reads_event_name_and_utc_as_of():
    field = live.parse_live_field(synthetic_payload())

    assert field.event_name == "Synthetic Open Championship"
    assert field.as_of == datetime(2026, 12, 11, 21, 34, 12, tzinfo=UTC)


def _golfers_by_id():
    return {g.dg_id: g for g in live.parse_live_field(synthetic_payload()).golfers}


def test_parse_keeps_every_golfer_with_datagolfs_name_as_sent():
    field = live.parse_live_field(synthetic_payload())

    assert [g.name for g in field.golfers] == [
        "Golfer, Example",
        "Hale Jr, Blaine",
        "Noh, S.Y.",
        "Card III, Jay",
    ]
    assert [g.dg_id for g in field.golfers] == [10001, 10002, 10003, 10004]


def test_finished_round_golfer_carries_position_score_today_thru_and_probabilities():
    assert _golfers_by_id()[10001] == live.LiveGolfer(
        dg_id=10001,
        name="Golfer, Example",
        position="T5",
        score_to_par=-6,
        today=-3.0,
        thru="F",
        tee_time="9:55",
        make_cut=1,
        win=0.1,
        top5=0.3,
        top10=0.5,
        top20=0.7,
    )


def test_probabilities_come_from_plain_fields_not_dh_or_start():
    golfer = _golfers_by_id()[10004]

    # plain cut is 0.97; cut_dh and cut_start in the same row are 1 and 0.5
    assert golfer.make_cut == 0.97
    assert golfer.top10 == 0.5  # top10_dh 0.45, top10_start 0.3, top10_start_dh 0.28


def test_withdrawn_golfer_has_absent_today_and_probabilities_not_zero():
    assert _golfers_by_id()[10002] == live.LiveGolfer(
        dg_id=10002,
        name="Hale Jr, Blaine",
        position="WD",
        score_to_par=2,
        today=None,
        thru="WD",
        tee_time="8:10",
        make_cut=None,
        win=None,
        top5=None,
        top10=None,
        top20=None,
    )


def test_not_started_golfer_has_tee_time_and_dash_thru():
    golfer = _golfers_by_id()[10003]

    assert golfer.thru == "-"
    assert golfer.tee_time == "13:20"
    assert golfer.today == 0.0
    assert golfer.win == 0.0005


def test_cut_info_is_kept_as_sent_even_when_cuts_are_non_empty():
    field = live.parse_live_field(synthetic_payload())

    assert field.cut_info == {"cut": "no", "cut_rounds": -1}
    assert len(field.cuts) == 3


def test_cuts_carry_score_and_probability_and_drop_html_notables():
    field = live.parse_live_field(synthetic_payload())

    assert [(c.score, c.probability) for c in field.cuts] == [(1.0, 0.4), (2.0, 0.35), (3.0, 0.25)]
    assert not hasattr(field.cuts[0], "notables")


def test_cut_entry_with_nan_probability_is_absent_not_zero():
    payload = synthetic_payload()
    payload["cuts"] = [{"Score": 1.0, "notables": "", "prob": float("nan")}]

    assert live.parse_live_field(payload).cuts[0].probability is None


def test_missing_cuts_and_cut_info_parse_as_empty():
    payload = synthetic_payload()
    del payload["cuts"]
    del payload["cut_info"]

    field = live.parse_live_field(payload)

    assert field.cuts == ()
    assert field.cut_info == {}


def _without(path):
    payload = synthetic_payload()
    target = payload
    for key in path[:-1]:
        target = target[key]
    del target[path[-1]]
    return payload


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        {},
        _without(["main"]),
        _without(["others", "iso"]),
        {**synthetic_payload(), "others": {**synthetic_payload()["others"], "iso": "not a date"}},
        {**synthetic_payload(), "main": "oops"},
    ],
    ids=[
        "none",
        "list",
        "empty",
        "no-main",
        "no-iso",
        "bad-iso",
        "main-not-list",
    ],
)
def test_malformed_payload_raises_value_error(payload):
    with pytest.raises(ValueError):
        live.parse_live_field(payload)


def _field_with_main(rows):
    return live.parse_live_field({**synthetic_payload(), "main": rows})


def test_golfer_without_dg_id_is_kept_with_no_id():
    field = _field_with_main([{"name": "Golfer, Example", "current_pos": "T5"}])

    assert [(g.name, g.dg_id, g.position) for g in field.golfers] == [
        ("Golfer, Example", None, "T5")
    ]


@pytest.mark.parametrize("dg_id", ["1", 1.5, True, None])
def test_golfer_with_unusable_dg_id_is_kept_with_no_id(dg_id):
    field = _field_with_main([{"dg_id": dg_id, "name": "Golfer, Example"}])

    assert [(g.name, g.dg_id) for g in field.golfers] == [("Golfer, Example", None)]


@pytest.mark.parametrize("row", [{"dg_id": 1}, {"dg_id": 1, "name": ""}, {"dg_id": 1, "name": 7}])
def test_golfer_without_a_usable_name_is_skipped_not_the_whole_field(row):
    field = _field_with_main([row, {"dg_id": 2, "name": "Golfer, Example"}])

    assert [g.dg_id for g in field.golfers] == [2]


@pytest.mark.parametrize(
    "others",
    [
        {"iso": "2026-12-11T21:34:12Z"},
        {"iso": "2026-12-11T21:34:12Z", "event_name": []},
        {"iso": "2026-12-11T21:34:12Z", "event_name": [{"event_name": 7}]},
        {"iso": "2026-12-11T21:34:12Z", "event_name": [{}]},
        {"iso": "2026-12-11T21:34:12Z", "event_name": [{"event_name": ""}]},
    ],
)
def test_missing_or_non_text_event_name_is_none(others):
    field = live.parse_live_field({**synthetic_payload(), "others": others})

    assert field.event_name is None
    assert field.as_of == datetime(2026, 12, 11, 21, 34, 12, tzinfo=UTC)


class FakeResponse:
    def __init__(self, text, status_error=None):
        self.text = text
        self._status_error = status_error

    def raise_for_status(self):
        if self._status_error:
            raise self._status_error


class FakeSession:
    def __init__(self, results):
        self._results = list(results)
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append({"url": url, "params": params, "timeout": timeout})
        result = self._results[len(self.calls) - 1]
        if isinstance(result, Exception):
            raise result
        return result


@pytest.fixture
def sleeps(monkeypatch):
    recorded = []
    monkeypatch.setattr(live.time, "sleep", recorded.append)
    return recorded


def test_fetch_passes_the_callers_time_limit_to_the_get(sleeps):
    session = FakeSession([FakeResponse(synthetic_body())])

    live.fetch_live_field(timeout=5, retries=0, session=session)

    assert [c["timeout"] for c in session.calls] == [5]
    assert session.calls[0]["url"].endswith("/get-main-data/pga")


def test_fetch_parses_a_body_with_bare_nan(sleeps):
    body = synthetic_body()
    assert "NaN" in body
    session = FakeSession([FakeResponse(body)])

    field = live.fetch_live_field(timeout=5, retries=0, session=session)

    withdrawn = next(g for g in field.golfers if g.position == "WD")
    assert withdrawn.today is None
    assert field.event_name == "Synthetic Open Championship"


def test_fetch_with_zero_retries_makes_one_attempt_and_raises(sleeps):
    session = FakeSession([RuntimeError("boom"), FakeResponse(synthetic_body())])

    with pytest.raises(RuntimeError, match="boom"):
        live.fetch_live_field(timeout=5, retries=0, session=session)

    assert len(session.calls) == 1
    assert sleeps == []


def test_fetch_retries_the_callers_count_with_backoff_then_succeeds(sleeps):
    session = FakeSession(
        [
            RuntimeError("one"),
            FakeResponse("", RuntimeError("http 500")),
            FakeResponse(synthetic_body()),
        ]
    )

    field = live.fetch_live_field(timeout=5, retries=2, session=session)

    assert len(session.calls) == 3
    assert sleeps == [live.DEFAULT_BACKOFF, live.DEFAULT_BACKOFF * 2]
    assert len(field.golfers) == 4


def test_fetch_raises_the_last_error_when_retries_are_exhausted(sleeps):
    session = FakeSession([RuntimeError("one"), RuntimeError("two"), RuntimeError("three")])

    with pytest.raises(RuntimeError, match="three"):
        live.fetch_live_field(timeout=5, retries=2, session=session)

    assert len(session.calls) == 3


def test_fetch_raises_on_an_unparseable_body_never_partial_data(sleeps):
    session = FakeSession([FakeResponse("<html>maintenance</html>")])

    with pytest.raises(ValueError):
        live.fetch_live_field(timeout=5, retries=0, session=session)


def test_fetch_raises_when_the_payload_has_the_wrong_shape(sleeps):
    session = FakeSession([FakeResponse('{"main": []}')])

    with pytest.raises(ValueError):
        live.fetch_live_field(timeout=5, retries=0, session=session)


def test_last_first_to_display():
    assert live.last_first_to_display("Doe, John") == "John Doe"
    assert live.last_first_to_display("Single") == "Single"


class _FakeResource:
    def __init__(self, text: str) -> None:
        self._text = text

    def joinpath(self, _name: str) -> _FakeResource:
        return self

    def read_text(self, _encoding: str) -> str:
        return self._text


@pytest.mark.parametrize(
    "entry",
    [
        {"dk_name": 1, "dg_name": "A B"},
        {"dk_name": "A B", "dg_name": None},
        {"dk_name": "A B", "dg_name": "A B", "dg_id": "abc"},
    ],
)
def test_load_name_corrections_malformed_raises_value_error(
    monkeypatch: pytest.MonkeyPatch, entry: dict[str, object]
) -> None:
    import json

    live.load_name_corrections.cache_clear()
    monkeypatch.setattr(live.resources, "files", lambda _pkg: _FakeResource(json.dumps([entry])))
    try:
        with pytest.raises(ValueError, match="name correction"):
            live.load_name_corrections()
    finally:
        live.load_name_corrections.cache_clear()
