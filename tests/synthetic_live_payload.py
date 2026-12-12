"""Synthetic DataGolf ``get-main-data/pga`` payload in the capture's exact shape.

Every value is invented. Golfer names are real only because name handling needs
realistic cases. Never replace this with real DataGolf output.
"""

from __future__ import annotations

import copy
import json
from typing import Any

NAN = float("nan")

_EXAMPLE_ROW: dict[str, Any] = {
    "course": "XX",
    "current_pos": "T5",
    "current_score": -6,
    "cut": 1,
    "cut_dh": 1,
    "cut_start": 0.5,
    "cut_start_dh": 0.5,
    "dg_id": 10001,
    "end_hole": 18,
    "flag": "USA",
    "name": "Golfer, Example",
    "player_num": 20001,
    "round": 2,
    "teetime": "9:55",
    "thru": "F",
    "thru_sort": 18.0,
    "time": "11-12-2026 16:34",
    "today": -3.0,
    "top10": 0.5,
    "top10_dh": 0.45,
    "top10_start": 0.3,
    "top10_start_dh": 0.28,
    "top20": 0.7,
    "top20_dh": 0.66,
    "top20_start": 0.4,
    "top20_start_dh": 0.38,
    "top5": 0.3,
    "top5_dh": 0.27,
    "top5_start": 0.2,
    "top5_start_dh": 0.18,
    "win": 0.1,
    "win_dh": 0.1,
    "win_start": 0.05,
    "win_start_dh": 0.05,
}

_PROBABILITY_FIELDS = [
    f"{stem}{suffix}"
    for stem in ("cut", "top10", "top20", "top5", "win")
    for suffix in ("", "_dh", "_start", "_start_dh")
]


def _row(**overrides: Any) -> dict[str, Any]:
    row = copy.deepcopy(_EXAMPLE_ROW)
    row.update(overrides)
    return row


def example_row(**overrides: Any) -> dict[str, Any]:
    """One finished-round golfer (the spec's example record) with overrides."""
    return _row(**overrides)


def golfer_row(dg_id: int | None, name: str, **overrides: Any) -> dict[str, Any]:
    """An extra golfer for matching cases; ``dg_id=None`` leaves the id out."""
    row = _row(name=name, player_num=dg_id, **overrides)
    if dg_id is None:
        del row["dg_id"]
    else:
        row["dg_id"] = dg_id
    return row


def withdrawn_row() -> dict[str, Any]:
    row = _row(
        dg_id=10002,
        player_num=20002,
        name="Hale Jr, Blaine",
        current_pos="WD",
        current_score=2,
        thru="WD",
        thru_sort=NAN,
        today=NAN,
        teetime="8:10",
    )
    for field in _PROBABILITY_FIELDS:
        row[field] = NAN
    return row


def not_started_row() -> dict[str, Any]:
    return _row(
        dg_id=10003,
        player_num=20003,
        name="Noh, S.Y.",
        current_pos="T63",
        current_score=0,
        thru="-",
        thru_sort=0.0,
        today=0.0,
        teetime="13:20",
        cut=0.42,
        win=0.0005,
        top5=0.004,
        top10=0.012,
        top20=0.03,
    )


def mid_round_row() -> dict[str, Any]:
    return _row(
        dg_id=10004,
        player_num=20004,
        name="Card III, Jay",
        current_pos="3",
        current_score=-9,
        thru="14",
        thru_sort=14.0,
        today=-4.0,
        teetime="7:40",
        cut=0.97,
    )


def synthetic_payload() -> dict[str, Any]:
    """Return a fresh payload with the capture's top-level keys and quirks."""
    return {
        "ams": [],
        "course": [],
        "custom_avail": False,
        "cut_info": {"cut": "no", "cut_rounds": -1},
        "cuts": [
            {"Score": 1.0, "notables": "<a class='thru-notable'>F</a>", "prob": 0.4},
            {"Score": 2.0, "notables": "<a class='thru-notable'>14</a>", "prob": 0.35},
            {"Score": 3.0, "notables": "", "prob": 0.25},
        ],
        "hole_totals": [],
        "main": [example_row(), withdrawn_row(), not_started_row(), mid_round_row()],
        "other_events": [],
        "others": {
            "event_name": [{"event_name": "Synthetic Open Championship"}],
            "iso": "2026-12-11T21:34:12Z",
        },
        "placehold": {},
        "player_scores": {},
        "tournament_status": "in progress",
        "weather": [],
        "winning_score": NAN,
    }


def synthetic_body() -> str:
    """The payload as the endpoint sends it: plain JSON with bare ``NaN``."""
    return json.dumps(synthetic_payload())
