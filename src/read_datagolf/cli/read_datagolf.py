"""Read from DataGolf live model API and upload results to DFS spreadsheet."""

from __future__ import annotations

import argparse
import json
import logging
import os
from collections.abc import Collection, Mapping
from datetime import UTC, datetime
from os import getenv
from time import strftime

from dfs_common import config as common_config
from dfs_common import contests, state
from jellyfish import jaro_winkler_similarity

from read_datagolf import config as app_config
from read_datagolf import logging as app_logging
from read_datagolf.datagolf_api import build_cutline_probs, build_players_dict, fetch_main_data
from read_datagolf.live import (
    LiveField,
    LiveGolfer,
    match_golfers,
    normalize_name,
    parse_live_field,
)
from read_datagolf.sheets_service import build_dfs_sheet_service

logger = logging.getLogger(__name__)

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover

    def load_dotenv(*_args, **_kwargs):
        return False


def get_live_golf_contest():
    try:
        db_path = state.contests_db_path()
    except RuntimeError:
        logger.debug("DFS_STATE_DIR is not configured; skipping contest lookup.")
        return None

    try:
        contest = contests.get_live_contest(db_path, sport="GOLF")
    except Exception as exc:
        raise RuntimeError("Contest lookup failed") from exc

    if contest and contest.status == "LIVE":
        return contest
    return None


def _player_last_name(normalized_name: str) -> str:
    tokens = normalized_name.split()
    return tokens[-1] if tokens else ""


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--force-run",
        action="store_true",
        help="Run without live-contest gating",
    )
    return parser.parse_args(argv)


def should_run(
    *,
    force_run: bool,
    settings: common_config.ReadDataGolfSettings | None = None,
) -> bool:
    cfg = settings or app_config.load_settings()
    use_contest_state = cfg.dg_use_contest_state
    has_state_dir = bool(cfg.dfs_state_dir or getenv("DFS_STATE_DIR"))

    if force_run:
        logger.info("--force-run enabled; skipping live-contest gating.")
        if use_contest_state and has_state_dir:
            try:
                _ = get_live_golf_contest()
            except RuntimeError:
                logger.warning(
                    "DFS_STATE_DIR set but contest lookup failed; continuing due to --force-run."
                )
        return True

    if not (use_contest_state and has_state_dir):
        logger.info(
            "Contest-state gating disabled (DG_USE_CONTEST_STATE/DFS_STATE_DIR not fully set); continuing."
        )
        return True

    try:
        return get_live_golf_contest() is not None
    except RuntimeError:
        logger.warning("DFS_STATE_DIR set but contest lookup failed; exiting.")
        return False


def _row_for_key(dict_players: Mapping[str, Mapping[str, str]], key: str) -> list[str]:
    stats = dict_players[key]
    return [
        stats["place"],
        stats["total_score"],
        stats["thru_hole"],
        stats["today_score"],
        stats["perc_make_cut"],
    ]


def _rank_candidates(player: str, normalized_keys: Collection[str]) -> list[tuple[float, str]]:
    suggestions = [
        (jaro_winkler_similarity(player, candidate), candidate) for candidate in normalized_keys
    ]
    suggestions.sort(reverse=True)
    return suggestions


def _log_best_candidate(
    player: str,
    best_candidate: str | None,
    best_score: float,
) -> None:
    if best_candidate is None:
        return
    logger.warning(
        "%s unmatched; best candidate %s scored %.3f",
        player,
        best_candidate,
        best_score,
    )


def _log_top_candidates(player: str, suggestions: list[tuple[float, str]]) -> None:
    top_candidates = ", ".join(f"{candidate} ({score:.3f})" for score, candidate in suggestions[:3])
    if top_candidates:
        logger.warning("%s unmatched; top candidates: %s", player, top_candidates)


def _log_last_name_matches(player: str, normalized_keys: Collection[str]) -> None:
    last_name = _player_last_name(player)
    if not last_name:
        return
    same_last = [name for name in normalized_keys if name.split() and name.split()[-1] == last_name]
    if same_last:
        logger.warning(
            "%s unmatched; API contains last-name matches: %s",
            player,
            ", ".join(same_last[:5]),
        )
    else:
        logger.warning("%s unmatched; API has no players with last name %s", player, last_name)


def _log_close_suggestions(player: str, suggestions: list[tuple[float, str]]) -> None:
    close = [(candidate, score) for score, candidate in suggestions[:5] if score >= 0.85]
    if close:
        close_text = ", ".join(f"{name} ({score:.3f})" for name, score in close)
        logger.warning("%s unmatched; suggestions above threshold: %s", player, close_text)


def _log_unmatched(
    player: str,
    best_candidate: str | None,
    best_score: float,
    suggestions: list[tuple[float, str]],
    normalized_keys: Collection[str],
) -> None:
    _log_best_candidate(player, best_candidate, best_score)
    _log_top_candidates(player, suggestions)
    _log_last_name_matches(player, normalized_keys)
    _log_close_suggestions(player, suggestions)


def _live_field_or_names_only(
    payload: object, dict_players: Mapping[str, Mapping[str, str]]
) -> LiveField:
    """The parsed live field; if the library rejects the payload, a names-only stand-in.

    The sheet needs only golfer names (to match against) and the stats already in
    ``dict_players``, so a payload the library cannot parse (no ``others.iso``, say)
    must not stop the sheet write. ``as_of`` of the stand-in is not meaningful.
    """
    try:
        return parse_live_field(payload)
    except ValueError as exc:
        logger.warning("Live field did not parse (%s); matching sheet names on names only", exc)
        absent = dict.fromkeys(
            (
                "dg_id",
                "position",
                "score_to_par",
                "today",
                "thru",
                "tee_time",
                "make_cut",
                "win",
                "top5",
                "top10",
                "top20",
            )
        )
        golfers = tuple(LiveGolfer(name=name, **absent) for name in dict_players)
        return LiveField(event_name=None, as_of=datetime.now(UTC), golfers=golfers)


def get_dg_ranks(
    players: Collection[str],
    field: LiveField,
    dict_players: Mapping[str, Mapping[str, str]],
) -> list[list[str]]:
    """Compare DFS sheet player names against the DataGolf field.

    Args:
        players: Collection of player names from the DFS sheet.
        field: The parsed live field the sheet names are matched against.
        dict_players: Mapping of DataGolf golfer names, as sent, to DataGolf
            stats built by `datagolf_api.build_players_dict`.

    Returns:
        List of rows with [place, total_score, thru_hole, today_score,
        perc_make_cut] for each player in `players`. Unmatched rows are filled
        with placeholders.

    Notes:
        Matching is `read_datagolf.live.match_golfers`: exact, then name
        corrections, then one-to-one Jaro-Winkler matches above 0.85.
    """
    if not players:
        raise RuntimeError("No data found.")

    matches = match_golfers(players, field)
    # Normalized DataGolf names, for the unmatched-golfer diagnostics only.
    normalized_keys = {normalize_name(g.name) for g in field.golfers}

    values: list[list[str]] = []
    for player in players:
        match = matches[player]
        if match is not None and match.golfer.name in dict_players:
            if match.matched_by == "fuzzy":
                logger.info("%s: auto-matched to %s (%.3f)", player, match.golfer.name, match.score)
            values.append(_row_for_key(dict_players, match.golfer.name))
            continue

        normalized = normalize_name(player)
        suggestions = _rank_candidates(normalized, normalized_keys)
        best_score, best_candidate = suggestions[0] if suggestions else (0.0, None)
        values.append(["???", "", "", "", ""])
        _log_unmatched(normalized, best_candidate, best_score, suggestions, normalized_keys)

    return values


def _apply_settings_to_env(settings: common_config.ReadDataGolfSettings) -> None:
    if settings.dfs_state_dir and not getenv("DFS_STATE_DIR"):
        os.environ["DFS_STATE_DIR"] = settings.dfs_state_dir
    if settings.spreadsheet_id and not getenv("SPREADSHEET_ID"):
        os.environ["SPREADSHEET_ID"] = settings.spreadsheet_id


def main(argv: list[str] | None = None) -> None:
    """Fetch live model data and write standings to the DFS sheet.

    TODO(read_datagolf.main): Confirm expected worksheet names and column layout
        for the DFS sheet beyond the hardcoded "GOLF" usage.
    """
    args = parse_args(argv)
    settings = app_config.load_settings()
    _apply_settings_to_env(settings)
    if not should_run(force_run=args.force_run, settings=settings):
        logger.info("No live contests found; exiting.")
        return
    # Fetch full data once; includes place/score/thru/today/cut for all players.
    logger.info("Fetching full live-model data for PGA")
    full_data = fetch_main_data(mode="full", tour="pga")
    if settings.dg_save_api:
        ts = strftime("%Y%m%d_%H%M%S")
        path = f"datagolf_full_{ts}.json"
        with open(path, "w", encoding="utf-8") as fp:
            json.dump(full_data, fp, ensure_ascii=False)
        logger.info("Saved API response to %s", path)
    dict_players = build_players_dict(full_data, full_data)
    field = _live_field_or_names_only(full_data, dict_players)
    logger.info("Loaded %d players from API", len(dict_players))

    # create DFSsheet object
    sport = "GOLF"
    sheet = build_dfs_sheet_service(sport)
    logger.info("Opened DFS sheet for sport=%s", sport)

    if getenv("DG_USE_CONTEST_STATE", "").lower() in {"1", "true", "yes"}:
        live = get_live_golf_contest()
        if live:
            sheet.add_contest_details(live.name, live.positions_paid)

    # get players from DFS sheet
    sheet_players = sheet.get_players()
    logger.info("Loaded %d players from DFS sheet", len(sheet_players))

    # look up players from sheet in dg dict and write to sheet
    logger.info("Getting DG ranks for %d players", len(dict_players))
    dg_ranks = get_dg_ranks(sheet_players, field, dict_players)
    if dg_ranks:
        logger.info("Writing %d player rows to sheet", len(dg_ranks))
        sheet.write_columns("F", "J", dg_ranks)

    # write datagolf probabilities to K/L
    dg_probs = build_cutline_probs(full_data)
    if dg_probs:
        logger.info("Writing %d cutline rows to sheet", len(dg_probs))
        sheet.write_columns("L", "N", dg_probs, start_row=4)


def run_cli(argv: list[str] | None = None) -> None:
    app_logging.configure_logging()
    load_dotenv()
    main(argv)


if __name__ == "__main__":
    run_cli()
