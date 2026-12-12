"""Fetch and parse DataGolf's live PGA field. Depends only on ``requests``."""

from __future__ import annotations

import json
import logging
import math
import re
import time
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cache
from importlib import resources
from typing import Any, Literal

import requests
from jellyfish import jaro_winkler_similarity

BASE_URL = "https://letzig.datagolf.com/live-model"
LIVE_URL = f"{BASE_URL}/get-main-data/pga"
DEFAULT_BACKOFF = 0.5

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LiveGolfer:
    """One golfer's live state. ``None`` means DataGolf sent nothing usable."""

    dg_id: int | None
    name: str
    position: str | None
    score_to_par: float | None
    today: float | None
    thru: str | None
    tee_time: str | None
    make_cut: float | None
    win: float | None
    top5: float | None
    top10: float | None
    top20: float | None


@dataclass(frozen=True)
class CutProbability:
    """DataGolf's probability that the cut falls at ``score``."""

    score: float | None
    probability: float | None


@dataclass(frozen=True)
class LiveField:
    """One parsed snapshot of the whole live field."""

    event_name: str | None
    as_of: datetime
    cut_info: dict[str, Any] = field(default_factory=dict)
    cuts: tuple[CutProbability, ...] = ()
    golfers: tuple[LiveGolfer, ...] = ()


def _number(value: Any) -> float | None:
    """A finite number, else ``None`` (missing, NaN, or not numeric)."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if math.isnan(value):
        return None
    return value


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    text = str(value)
    return text or None


def _dg_id(value: Any) -> int | None:
    """DataGolf's integer id, else ``None``. Matching never depends on it."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _parse_golfer(row: dict[str, Any]) -> LiveGolfer | None:
    """One golfer, or ``None`` when the row has no usable name."""
    name = row.get("name")
    if not isinstance(name, str) or not name.strip():
        return None
    return LiveGolfer(
        dg_id=_dg_id(row.get("dg_id")),
        name=name,
        position=_text(row.get("current_pos")),
        score_to_par=_number(row.get("current_score")),
        today=_number(row.get("today")),
        thru=_text(row.get("thru")),
        tee_time=_text(row.get("teetime")),
        make_cut=_number(row.get("cut")),
        win=_number(row.get("win")),
        top5=_number(row.get("top5")),
        top10=_number(row.get("top10")),
        top20=_number(row.get("top20")),
    )


def _parse_cut(row: dict[str, Any]) -> CutProbability:
    return CutProbability(score=_number(row.get("Score")), probability=_number(row.get("prob")))


def _event_name(others: dict[str, Any]) -> str | None:
    """The event name, or ``None`` when DataGolf sent none or not text."""
    try:
        name = others["event_name"][0]["event_name"]
    except (KeyError, IndexError, TypeError):
        return None
    return name if isinstance(name, str) and name.strip() else None


def _parse(payload: Any) -> LiveField:
    others = payload["others"]
    as_of = datetime.fromisoformat(others["iso"])
    if as_of.tzinfo is None:
        as_of = as_of.replace(tzinfo=UTC)
    main = payload["main"]
    if not isinstance(main, list):
        raise ValueError("'main' is not a list")
    return LiveField(
        event_name=_event_name(others),
        as_of=as_of.astimezone(UTC),
        cut_info=dict(payload.get("cut_info") or {}),
        cuts=tuple(_parse_cut(row) for row in payload.get("cuts") or []),
        golfers=tuple(g for g in (_parse_golfer(row) for row in main) if g is not None),
    )


def parse_live_field(payload: Any) -> LiveField:
    """Parse a ``get-main-data/pga`` payload into a ``LiveField``.

    Pure. Raises ``ValueError`` on any malformed payload; never returns partial data.
    """
    try:
        return _parse(payload)
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise ValueError(f"malformed live payload: {exc!r}") from exc


def _parse_json_or_jsonp(text: str) -> Any:
    """Parse plain JSON (bare ``NaN`` allowed) or a JSONP-wrapped body."""
    stripped = text.lstrip()
    if stripped.startswith(("{", "[")):
        return json.loads(stripped)
    start = text.find("(")
    end = text.rfind(")")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("Invalid JSONP response")
    return json.loads(text[start + 1 : end])


def request_json(
    url: str,
    *,
    timeout: float,
    retries: int,
    params: dict[str, Any] | None = None,
    backoff: float = DEFAULT_BACKOFF,
    session: Any | None = None,
) -> Any:
    """GET ``url`` and parse the body, retrying up to ``retries`` extra times.

    ``timeout`` is passed to every attempt. Sleeps ``backoff * 2**n`` between
    attempts. Raises the last failure when every attempt fails.
    """
    sess = session or requests.Session()
    attempts = max(retries, 0) + 1
    for attempt in range(attempts):
        try:
            if attempt == 0:
                logger.info("Requesting %s", url)
            else:
                logger.warning("Retrying %s (attempt %d)", url, attempt + 1)
            resp = sess.get(url, params=params, timeout=timeout)
            resp.raise_for_status()
            return _parse_json_or_jsonp(resp.text)
        except Exception:
            if attempt == attempts - 1:
                raise
            time.sleep(backoff * (2**attempt))
    raise AssertionError("unreachable")  # pragma: no cover


def fetch_payload(
    *,
    timeout: float,
    retries: int,
    backoff: float = DEFAULT_BACKOFF,
    session: Any | None = None,
) -> Any:
    """Fetch the raw live PGA payload (for callers that also save or reformat it)."""
    return request_json(
        LIVE_URL, timeout=timeout, retries=retries, backoff=backoff, session=session
    )


def fetch_live_field(
    *,
    timeout: float,
    retries: int,
    backoff: float = DEFAULT_BACKOFF,
    session: Any | None = None,
) -> LiveField:
    """Fetch and parse the whole live PGA field.

    The caller sets the per-request ``timeout`` (seconds) and the number of
    ``retries`` after the first attempt. Raises on any network, HTTP or parse
    failure; never returns partial data.
    """
    payload = fetch_payload(timeout=timeout, retries=retries, backoff=backoff, session=session)
    return parse_live_field(payload)


# Name normalization and golfer matching.

_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv"})
_PARENTHETICAL = re.compile(r"\([^)]*\)")
_DROPPED_PUNCTUATION = dict.fromkeys(
    map(ord, ".'\u2019\u02bc`\u00b4-\u2010\u2011\u2012\u2013\u2014")
)
# Letters NFKD cannot decompose. Applied after casefolding, so lower case only.
_TRANSLITERATIONS = str.maketrans(
    {
        "ø": "o",
        "æ": "ae",
        "œ": "oe",
        "ł": "l",
        "đ": "d",
        "ð": "d",
        "þ": "th",
        "ħ": "h",
        "ı": "i",
        "ŋ": "n",
        "ß": "ss",
    }
)


def last_first_to_display(name: str) -> str:
    """Reorder "Last, First" to "First Last"; other names pass through."""
    if "," in name:
        last, first = [part.strip() for part in name.split(",", 1)]
        return f"{first} {last}".strip()
    return name


def _fold(text: str) -> str:
    """Casefold, transliterate ø-type letters, strip accents and punctuation."""
    text = text.casefold().translate(_TRANSLITERATIONS)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.translate(_DROPPED_PUNCTUATION)


def _is_suffix(text: str) -> bool:
    return _fold(text).strip() in _SUFFIXES


def _reorder_last_first(name: str) -> str:
    """ "Last, First" becomes "First Last"; a lone trailing ", Jr" is left in place."""
    if "," not in name:
        return name
    last, first = (part.strip() for part in name.split(",", 1))
    if _is_suffix(first):
        return f"{last} {first}"
    return f"{first} {last}"


def normalize_name(name: str) -> str:
    """The form both sides of a golfer match are compared in.

    Parentheticals are dropped, "Last, First" is reordered, accents are stripped,
    ø-type letters are transliterated, generational suffixes (Jr, Sr, II, III,
    IV) are dropped, periods, apostrophes and hyphens are removed, whitespace is
    collapsed and the result is casefolded.
    """
    name = _PARENTHETICAL.sub(" ", name)
    tokens = _fold(_reorder_last_first(name)).split()
    while len(tokens) > 1 and tokens[-1] in _SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


FUZZY_THRESHOLD = 0.85
CORRECTIONS_FILE = "name_corrections.json"

MatchedBy = Literal["exact", "correction", "fuzzy"]


@dataclass(frozen=True)
class NameCorrection:
    """A pairing for a DraftKings name no normalization or fuzzy match gets right.

    ``dg_id`` is optional: it is the stronger key, ``dg_name`` the fallback.
    ``dg_name`` is compared after normalization, so either name order works.
    """

    dk_name: str
    dg_name: str
    dg_id: int | None = None


@dataclass(frozen=True)
class GolferMatch:
    """A DraftKings golfer paired with one DataGolf golfer.

    ``score`` is the Jaro-Winkler similarity, set only when ``matched_by`` is ``fuzzy``.
    """

    golfer: LiveGolfer
    matched_by: MatchedBy
    score: float | None = None


def _parse_correction(entry: Any) -> NameCorrection:
    dg_id = entry.get("dg_id")
    if not isinstance(entry.get("dk_name"), str) or not isinstance(entry.get("dg_name"), str):
        raise ValueError(f"name correction needs dk_name and dg_name: {entry!r}")
    if dg_id is not None and (isinstance(dg_id, bool) or not isinstance(dg_id, int)):
        raise ValueError(f"name correction dg_id must be an integer: {entry!r}")
    return NameCorrection(dk_name=entry["dk_name"], dg_name=entry["dg_name"], dg_id=dg_id)


@cache
def load_name_corrections() -> tuple[NameCorrection, ...]:
    """The packaged corrections (``name_corrections.json``), in file order."""
    text = resources.files("read_datagolf").joinpath(CORRECTIONS_FILE).read_text("utf-8")
    return tuple(_parse_correction(entry) for entry in json.loads(text))


def _find_by_id(dg_id: int | None, available: dict[int, LiveGolfer]) -> int | None:
    if dg_id is None:
        return None
    return next((slot for slot, g in available.items() if g.dg_id == dg_id), None)


def _find_by_name(dg_name: str, available: dict[int, LiveGolfer]) -> int | None:
    key = normalize_name(dg_name)
    found = [slot for slot, g in available.items() if normalize_name(g.name) == key]
    return found[0] if len(found) == 1 else None


def _apply_correction(
    entries: Sequence[NameCorrection], available: dict[int, LiveGolfer]
) -> LiveGolfer | None:
    """Pair via the first entry that resolves (by DataGolf id, then name); ``available`` loses it."""
    for entry in entries:
        slot = _find_by_id(entry.dg_id, available)
        if slot is None:
            slot = _find_by_name(entry.dg_name, available)
        if slot is not None:
            return available.pop(slot)
    return None


def _exact_pass(keys: dict[str, str], available: dict[int, LiveGolfer]) -> dict[str, LiveGolfer]:
    """Pair equal normalized names; a name two DataGolf golfers share pairs with no one."""
    holders: dict[str, list[int]] = {}
    for slot, golfer in available.items():
        holders.setdefault(normalize_name(golfer.name), []).append(slot)
    paired: dict[str, LiveGolfer] = {}
    for dk_name, key in keys.items():
        slots = holders.get(key, [])
        if len(slots) == 1 and slots[0] in available:
            paired[dk_name] = available.pop(slots[0])
    return paired


def _correction_pass(
    keys: dict[str, str],
    entries: Sequence[NameCorrection],
    available: dict[int, LiveGolfer],
) -> tuple[dict[str, LiveGolfer], dict[str, str]]:
    """Apply corrections; returns the pairs and the names that have a correction entry.

    A name with an entry that finds nothing is in the second result, not the first.
    """
    by_key: dict[str, list[NameCorrection]] = {}
    for entry in entries:
        by_key.setdefault(normalize_name(entry.dk_name), []).append(entry)
    covered = {name: key for name, key in keys.items() if key in by_key}
    paired: dict[str, LiveGolfer] = {}
    for dk_name, key in covered.items():
        golfer = _apply_correction(by_key[key], available)
        if golfer is not None:
            paired[dk_name] = golfer
    return paired, covered


def _fuzzy_pass(
    keys: dict[str, str], available: dict[int, LiveGolfer]
) -> dict[str, tuple[LiveGolfer, float]]:
    """Greedy one-to-one pairing from the highest score down; ties break by name."""
    candidates = sorted(
        (-score, dk_name, golfer.name, slot)
        for dk_name, key in keys.items()
        for slot, golfer in available.items()
        if (score := jaro_winkler_similarity(key, normalize_name(golfer.name))) > FUZZY_THRESHOLD
    )
    paired: dict[str, tuple[LiveGolfer, float]] = {}
    taken: set[int] = set()
    for negative_score, dk_name, _, slot in candidates:
        if dk_name in paired or slot in taken:
            continue
        paired[dk_name] = (available[slot], -negative_score)
        taken.add(slot)
    return paired


def match_golfers(
    dk_names: Iterable[str],
    field: LiveField,
    corrections: Sequence[NameCorrection] | None = None,
) -> dict[str, GolferMatch | None]:
    """Pair each DraftKings name with at most one DataGolf golfer.

    Returns ``{dk_name: GolferMatch | None}`` in input order (a repeated name is
    matched once); ``None`` means no match. Matching is one-to-one: a paired
    DataGolf golfer is unavailable to every later step. In order:

    1. ``exact``: the normalized names are equal. A normalized name shared by
       two DataGolf golfers gives no exact match.
    2. ``correction``: an entry whose ``dk_name`` normalizes to the name applies
       by ``dg_id``, then by ``dg_name``. When neither is in the field the
       golfer is unmatched and never goes on to fuzzy matching.
    3. ``fuzzy``: Jaro-Winkler above ``FUZZY_THRESHOLD`` among the rest, paired
       greedily from the highest score down, ties broken by name.

    ``corrections`` defaults to the packaged file. Never depends on ``dg_id``
    being present on a golfer. Deterministic for the same input.
    """
    entries = load_name_corrections() if corrections is None else corrections
    keys = {name: normalize_name(name) for name in dict.fromkeys(dk_names)}
    available = dict(enumerate(field.golfers))
    result: dict[str, GolferMatch | None] = dict.fromkeys(keys)

    for dk_name, golfer in _exact_pass(keys, available).items():
        result[dk_name] = GolferMatch(golfer, "exact")
    rest = {name: key for name, key in keys.items() if result[name] is None}

    corrected, covered = _correction_pass(rest, entries, available)
    for dk_name, golfer in corrected.items():
        result[dk_name] = GolferMatch(golfer, "correction")

    uncovered = {name: key for name, key in rest.items() if name not in covered}
    for dk_name, (golfer, score) in _fuzzy_pass(uncovered, available).items():
        result[dk_name] = GolferMatch(golfer, "fuzzy", score)
    return result
