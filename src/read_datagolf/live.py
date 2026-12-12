"""Fetch and parse DataGolf's live PGA field. Depends only on ``requests``."""

from __future__ import annotations

import json
import logging
import math
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import requests

BASE_URL = "https://letzig.datagolf.com/live-model"
LIVE_URL = f"{BASE_URL}/get-main-data/pga"
DEFAULT_BACKOFF = 0.5

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LiveGolfer:
    """One golfer's live state. ``None`` means DataGolf sent nothing usable."""

    dg_id: int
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

    event_name: str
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


def _parse_golfer(row: dict[str, Any]) -> LiveGolfer:
    dg_id = row["dg_id"]
    name = row["name"]
    if isinstance(dg_id, bool) or not isinstance(dg_id, int) or not isinstance(name, str):
        raise ValueError(f"golfer needs an integer dg_id and a name: {dg_id!r}, {name!r}")
    return LiveGolfer(
        dg_id=dg_id,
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


def _parse(payload: Any) -> LiveField:
    others = payload["others"]
    event_name = others["event_name"][0]["event_name"]
    if not isinstance(event_name, str):
        raise ValueError(f"event name is not text: {event_name!r}")
    as_of = datetime.fromisoformat(others["iso"])
    if as_of.tzinfo is None:
        as_of = as_of.replace(tzinfo=UTC)
    main = payload["main"]
    if not isinstance(main, list):
        raise ValueError("'main' is not a list")
    return LiveField(
        event_name=event_name,
        as_of=as_of.astimezone(UTC),
        cut_info=dict(payload.get("cut_info") or {}),
        cuts=tuple(_parse_cut(row) for row in payload.get("cuts") or []),
        golfers=tuple(_parse_golfer(row) for row in main),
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


# Name normalization, moved unchanged from the CLI so callers compare names the
# way the GOLF sheet does. Better normalization and matching are a later change.


def last_first_to_display(name: str) -> str:
    """Reorder "Last, First" to "First Last"; other names pass through."""
    if "," in name:
        last, first = [part.strip() for part in name.split(",", 1)]
        return f"{first} {last}".strip()
    return name


def normalize_display_name(name: str) -> str:
    name = re.sub(r" *\\(\\w+\\) *", "", name)
    name = name.upper().replace("-", "")
    name = re.sub(r"\\s+", " ", name).strip()
    return name


def normalize_player_name(name: str) -> str:
    return name.upper().replace("-", "").replace(".", "")
