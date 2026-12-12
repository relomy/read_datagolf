"""Golfer matching on the synthetic live field: normalization, corrections, fuzzy."""

from __future__ import annotations

import pytest
from synthetic_live_payload import golfer_row, synthetic_payload

from read_datagolf import live


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Hale Jr, Blaine", "blaine hale"),
        ("Card III, Jay", "jay card"),
        ("Noh, S.Y.", "sy noh"),
        ("Ewart, A.J.", "aj ewart"),
        ("A.J. Ewart", "aj ewart"),
        ("Ted Potter Jr.", "ted potter"),
        ("Ted Potter, Jr.", "ted potter"),
        ("Ted Potter Sr", "ted potter"),
        ("Billy Hurley IV", "billy hurley"),
        ("Joe Smith (a)", "joe smith"),
        ("Smith, Joe (am)", "joe smith"),
        ("  Joe   Smith ", "joe smith"),
        ("Åberg, Ludvig", "ludvig aberg"),
        ("Højgaard, Nicolai", "nicolai hojgaard"),
        ("Højgaard, Rasmus", "rasmus hojgaard"),
        ("Łukasz Stępień", "lukasz stepien"),
        ("Zoë Strauß", "zoe strauss"),
        ("Æthelred Œuvre", "aethelred oeuvre"),
        ("Rory McIlroy", "rory mcilroy"),
        ("Mac O'Neil", "mac oneil"),
        ("Si-Woo Kim", "siwoo kim"),
        ("Jr", "jr"),
        ("", ""),
    ],
)
def test_normalize_name(name, expected):
    assert live.normalize_name(name) == expected


def _field(*extra_rows, base=True):
    """The synthetic field, plus any extra golfers; ``base=False`` drops the 4 base golfers."""
    payload = synthetic_payload()
    payload["main"] = (payload["main"] if base else []) + list(extra_rows)
    return live.parse_live_field(payload)


def _by(matches):
    """``{dk_name: (dg_name, matched_by)}``; ``None`` for an unmatched golfer."""
    return {
        dk: None if match is None else (match.golfer.name, match.matched_by)
        for dk, match in matches.items()
    }


def _matched(matches, dk_name):
    match = matches[dk_name]
    assert match is not None, f"{dk_name} should have matched"
    return match


NO_CORRECTIONS: tuple[live.NameCorrection, ...] = ()


def test_exact_match_on_synthetic_payload_names_suffixes_and_initials():
    names = ["Example Golfer", "Blaine Hale Jr.", "S.Y. Noh", "Jay Card III", "Nobody Here"]

    matches = live.match_golfers(names, _field(), NO_CORRECTIONS)

    assert _by(matches) == {
        "Example Golfer": ("Golfer, Example", "exact"),
        "Blaine Hale Jr.": ("Hale Jr, Blaine", "exact"),
        "S.Y. Noh": ("Noh, S.Y.", "exact"),
        "Jay Card III": ("Card III, Jay", "exact"),
        "Nobody Here": None,
    }
    assert _matched(matches, "Blaine Hale Jr.").golfer.dg_id == 10002


@pytest.mark.parametrize(
    ("dk_name", "dg_name"),
    [
        ("A.J. Ewart", "Ewart, A.J."),
        ("AJ Ewart", "Ewart, A.J."),
        ("Nicolai Hojgaard", "Højgaard, Nicolai"),
        ("Nicolai Højgaard", "Hojgaard, Nicolai"),
        ("Joe Smith (a)", "Smith, Joe"),
        ("Joe Smith", "Smith, Joe (a)"),
    ],
)
def test_exact_match_ignores_initial_periods_oslash_and_parentheticals(dk_name, dg_name):
    field = _field(golfer_row(10005, dg_name), base=False)

    matches = live.match_golfers([dk_name], field, NO_CORRECTIONS)

    assert _by(matches) == {dk_name: (dg_name, "exact")}


def test_a_name_shared_by_two_datagolf_golfers_gives_no_exact_match():
    field = _field(golfer_row(1, "Smith, Joe"), golfer_row(2, "Joe Smith"), base=False)

    matches = live.match_golfers(["Joe Smith"], field, NO_CORRECTIONS)

    assert _matched(matches, "Joe Smith").matched_by == "fuzzy"


def test_exact_matches_are_one_to_one():
    field = _field(golfer_row(1, "Spaun, J.J."), base=False)

    matches = live.match_golfers(["J.J. Spaun", "JJ Spaun"], field, NO_CORRECTIONS)

    assert _by(matches) == {"J.J. Spaun": ("Spaun, J.J.", "exact"), "JJ Spaun": None}


def test_fuzzy_pairs_the_best_score_first_not_the_first_listed():
    field = _field(golfer_row(1, "Spaun, Jonny"), base=False)

    # "Johnny" scores 0.978 against "jonny spaun", "Jon" 0.958: only one can have it.
    matches = live.match_golfers(["Jon Spaun", "Johnny Spaun"], field, NO_CORRECTIONS)

    assert _by(matches) == {"Jon Spaun": None, "Johnny Spaun": ("Spaun, Jonny", "fuzzy")}
    assert _matched(matches, "Johnny Spaun").score == pytest.approx(0.978, abs=0.001)


def test_fuzzy_never_takes_a_golfer_an_exact_match_already_has():
    field = _field(golfer_row(1, "Burns, Sam"), golfer_row(2, "Bruns, Sam"), base=False)

    matches = live.match_golfers(["Sam Bruns", "Sam Burns"], field, NO_CORRECTIONS)

    assert _by(matches) == {
        "Sam Bruns": ("Bruns, Sam", "exact"),
        "Sam Burns": ("Burns, Sam", "exact"),
    }


def test_fuzzy_skips_a_golfer_already_taken_and_uses_the_next_best():
    field = _field(golfer_row(1, "Burns, Sam"), golfer_row(2, "Burns, Samuel"), base=False)

    matches = live.match_golfers(["Sam Burns", "Sam Bruns"], field, NO_CORRECTIONS)

    # "Sam Burns" is exact; "Sam Bruns" (0.978 to sam burns, taken) falls to "samuel burns".
    assert _matched(matches, "Sam Burns").golfer.dg_id == 1
    assert _matched(matches, "Sam Bruns").golfer.dg_id == 2
    assert _matched(matches, "Sam Bruns").matched_by == "fuzzy"


def test_fuzzy_requires_a_score_above_the_threshold():
    field = _field(golfer_row(1, "Spaun, Jonathan"), base=False)

    assert live.match_golfers(["JJ Spaun"], field, NO_CORRECTIONS) == {"JJ Spaun": None}


def test_fuzzy_ties_break_by_name_whatever_the_field_order():
    rows = [golfer_row(1, "Smith, Joe"), golfer_row(2, "Joe Smith")]

    forward = live.match_golfers(["Joey Smith"], _field(*rows, base=False), NO_CORRECTIONS)
    backward = live.match_golfers(["Joey Smith"], _field(*rows[::-1], base=False), NO_CORRECTIONS)

    assert _by(forward) == _by(backward) == {"Joey Smith": ("Joe Smith", "fuzzy")}


def test_the_same_input_gives_the_same_result():
    field = _field(golfer_row(1, "Spaun, Jonny"), golfer_row(2, "Burns, Samuel"))
    names = ["Johnny Spaun", "Jon Spaun", "Sam Burns", "Jay Card III", "Nobody"]

    first = live.match_golfers(names, field, NO_CORRECTIONS)

    assert live.match_golfers(names, field, NO_CORRECTIONS) == first
    assert list(first) == names


def test_a_repeated_draftkings_name_is_matched_once():
    matches = live.match_golfers(["S.Y. Noh", "S.Y. Noh"], _field(), NO_CORRECTIONS)

    assert list(matches) == ["S.Y. Noh"]


def test_a_golfer_with_no_dg_id_still_matches():
    field = _field(golfer_row(None, "Ewart, A.J."), base=False)

    matches = live.match_golfers(["A.J. Ewart"], field, NO_CORRECTIONS)

    assert _matched(matches, "A.J. Ewart").golfer.dg_id is None
    assert _matched(matches, "A.J. Ewart").matched_by == "exact"


MATTIAS = live.NameCorrection(dk_name="Mattias Schmid", dg_name="Schmid, Matti", dg_id=10010)


def test_correction_applies_by_dg_id_before_dg_name():
    field = _field(golfer_row(10010, "Schmid, Matti"), golfer_row(10011, "Schmid, Matthias"))
    by_id = live.NameCorrection(dk_name="Mattias Schmid", dg_name="Schmid, Matthias", dg_id=10010)

    matches = live.match_golfers(["Mattias Schmid"], field, [by_id])

    assert _by(matches) == {"Mattias Schmid": ("Schmid, Matti", "correction")}


def test_correction_applies_by_dg_name_when_the_id_is_unknown():
    field = _field(golfer_row(10010, "Schmid, Matti"))
    by_name = live.NameCorrection(dk_name="Mattias Schmid", dg_name="Matti Schmid", dg_id=None)

    matches = live.match_golfers(["Mattias Schmid"], field, [by_name])

    assert _by(matches) == {"Mattias Schmid": ("Schmid, Matti", "correction")}


def test_correction_falls_back_to_dg_name_when_its_id_is_not_in_the_field():
    field = _field(golfer_row(10010, "Schmid, Matti"))
    stale_id = live.NameCorrection(dk_name="Mattias Schmid", dg_name="Schmid, Matti", dg_id=99999)

    matches = live.match_golfers(["Mattias Schmid"], field, [stale_id])

    assert _by(matches) == {"Mattias Schmid": ("Schmid, Matti", "correction")}


def test_correction_finds_a_golfer_with_no_dg_id_by_name():
    field = _field(golfer_row(None, "Schmid, Matti"))

    matches = live.match_golfers(["Mattias Schmid"], field, [MATTIAS])

    assert _by(matches) == {"Mattias Schmid": ("Schmid, Matti", "correction")}


def test_correction_that_finds_neither_leaves_the_golfer_unmatched_not_fuzzy():
    # "Mattias Schmidt" is a 0.987 fuzzy match for the DraftKings name.
    field = _field(golfer_row(10012, "Schmidt, Mattias"))

    matches = live.match_golfers(["Mattias Schmid"], field, [MATTIAS])

    assert matches == {"Mattias Schmid": None}


def test_correction_matches_the_draftkings_name_after_normalization():
    field = _field(golfer_row(10010, "Schmid, Matti"))

    matches = live.match_golfers(["MATTIAS  SCHMID (a)"], field, [MATTIAS])

    assert _matched(matches, "MATTIAS  SCHMID (a)").matched_by == "correction"


def test_exact_match_wins_over_a_correction():
    field = _field(golfer_row(10010, "Schmid, Matti"), golfer_row(10013, "Schmid, Mattias"))

    matches = live.match_golfers(["Mattias Schmid"], field, [MATTIAS])

    assert _by(matches) == {"Mattias Schmid": ("Schmid, Mattias", "exact")}


def test_correction_target_already_taken_by_an_exact_match_is_unmatched():
    field = _field(golfer_row(10010, "Schmid, Matti"))

    matches = live.match_golfers(["Matti Schmid", "Mattias Schmid"], field, [MATTIAS])

    assert _by(matches) == {"Matti Schmid": ("Schmid, Matti", "exact"), "Mattias Schmid": None}


def test_a_corrected_golfer_is_unavailable_to_fuzzy_matching():
    field = _field(golfer_row(10010, "Schmid, Matti"))

    matches = live.match_golfers(["Mattias Schmid", "Matti Schmidd"], field, [MATTIAS])

    assert _by(matches) == {
        "Mattias Schmid": ("Schmid, Matti", "correction"),
        "Matti Schmidd": None,
    }


def test_packaged_corrections_hold_the_five_existing_fixes():
    corrections = {c.dk_name: c.dg_name for c in live.load_name_corrections()}

    assert corrections == {
        "Ted Potter Jr.": "Potter Jr, Ted",
        "Billy Hurley": "Hurley III, Billy",
        "Sam Stevens": "Stevens, Samuel",
        "Mattias Schmid": "Schmid, Matti",
        "Seonghyeon Kim": "Kim, S.H.",
    }
    assert all(c.dg_id is None for c in live.load_name_corrections())


def test_default_corrections_are_the_packaged_file():
    field = _field(
        golfer_row(1, "Kim, S.H."), golfer_row(2, "Stevens, Samuel"), golfer_row(3, "Schmid, Matti")
    )

    matches = live.match_golfers(["Seonghyeon Kim", "Sam Stevens", "Mattias Schmid"], field)

    assert {dk: _matched(matches, dk).matched_by for dk in matches} == {
        "Seonghyeon Kim": "correction",
        "Sam Stevens": "correction",
        "Mattias Schmid": "correction",
    }
