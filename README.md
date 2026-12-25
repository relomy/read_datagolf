# read_datagolf

Read DataGolf live model data and upload results to a DFS spreadsheet.

## Tooling

For setup and development checks, see [`docs/TESTING.md`](docs/TESTING.md).
To apply formatting fixes, run `uv run --group quality ruff format .`; the
mandatory completion check is `scripts/check-quality.sh`.

## Entry Points

- Cron-safe wrapper: `read_datagolf.py`
- Internal CLI: `src/read_datagolf/cli/read_datagolf.py`

## Library use

`read_datagolf.live` fetches and parses DataGolf's live PGA field. Its runtime
dependencies are `requests` and `jellyfish` (plus `urllib3`, `certifi` and `idna`, pinned
only for their security floors); the sheet CLI's dependencies (Sheets, Selenium,
BeautifulSoup, dfs-common) live in the `app` dependency group, which `uv sync`
installs by default.

```python
from read_datagolf.live import fetch_live_field, parse_live_field

field = fetch_live_field(timeout=5, retries=0)  # raises on any failure
field = parse_live_field(saved_payload)  # pure; raises ValueError if malformed
```

`retries` counts attempts after the first. A missing or `NaN` value is `None`;
probabilities are fractions. A golfer's `dg_id` and the field's `event_name` are
`None` when DataGolf sends none; a golfer with no usable name is skipped.

### Matching DraftKings names

```python
from read_datagolf.live import match_golfers

matches = match_golfers(["Ludvig Åberg", "S.Y. Noh"], field)
matches["S.Y. Noh"]  # GolferMatch(golfer=LiveGolfer(...), matched_by="exact", score=None) or None
```

Each name pairs with at most one DataGolf golfer, one-to-one, in this order:
`exact` (equal after normalization: accents stripped, ø-type letters
transliterated, "Last, First" reordered, Jr/Sr/II/III/IV and parentheticals
dropped, periods/apostrophes/hyphens removed, casefolded), `correction` (an
entry of `src/read_datagolf/name_corrections.json`, applied by `dg_id` and then
by `dg_name`; an entry that finds neither leaves the golfer unmatched), then
`fuzzy` (Jaro-Winkler above 0.85, best score first). Matching never needs a
golfer's `dg_id`. To fix a pairing, add `{"dk_name", "dg_name", "dg_id"}` to the
data file (`dg_id` is optional); the snapshot's `live_golf` shows both values.

## Requirements

- Python `>=3.13,<3.14`
- `client_secret.json` at repo root for Google Sheets access
- Network access to DataGolf live model endpoint (`src/read_datagolf/datagolf_api.py`)

## Shared Infrastructure

- Google Sheets primitives are provided by `dfs_common`.
- `dfs-common` is installed as a git dependency pinned to a release tag (see
  `pyproject.toml:[tool.uv.sources]`); no sibling checkout is required.

## Configuration

- `DFS_STATE_DIR`: shared state directory containing `contests.db`.
- `DG_USE_CONTEST_STATE`: when truthy, gate runs on live GOLF contest state.
- `DG_SAVE_API`: when truthy, saves the full API payload to `datagolf_full_YYYYmmdd_HHMMSS.json`.
- `SPREADSHEET_ID`: optional override for target spreadsheet.
- `LOG_LEVEL`: logging level (defaults to `DEBUG`).

## Running

```bash
python read_datagolf.py
python read_datagolf.py --force-run
```
