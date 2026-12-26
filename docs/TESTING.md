# Testing

## Repository Context

- Stack: Python
- Python: `>=3.13,<3.14`
- Package manager / runner: `uv`
- Source code: `src/`
- Tests: `tests/`
- Dependency groups: `test` (pytest), `app` and `dev` (py-standard) are installed
  by default (`default-groups = ["test", "app", "dev"]`); `quality` contains Ruff, Ty, Xenon, and
  complexity-ratchet. `app` holds the sheet CLI's dependencies (BeautifulSoup,
  Selenium, `python-dotenv`, `dfs-common` and their
  security floors); the library `read_datagolf.live` needs only the core
  `requests`, `jellyfish`, `urllib3`, `certifi` and `idna`. To check the library alone,
  use `uv sync --locked --no-default-groups` or a clean virtualenv.
- Dependency: `dfs-common` from `relomy/dfs-common` (git dependency pinned
  to a release tag, currently `v0.4.0`; see `pyproject.toml:[tool.uv.sources]`)

## Setup and Checks

Use these defaults unless blocked by an environment issue:

1. `uv sync --locked --all-groups`
2. `uv run --locked pytest`
3. `scripts/check-quality.sh` — py-standard check, format check, lint, types, complexity floor, and
   the complexity ratchet against `origin/main`.

Ruff, Ty, and Xenon live in the `quality` group, so run them as
`uv run --locked --group quality <tool>` (plain `uv run --locked ruff ...`
fails). The README's `uv run --group quality ruff format .` command applies
formatting fixes. It is distinct from the format check inside `scripts/check-quality.sh`.

Before claiming completion, run relevant tests for touched functionality, the
mandatory pre-merge `scripts/check-quality.sh` gate with the same priority as
tests. Report failing checks with exact commands and failure summaries.

## dfs-common Dependency

`dfs-common` installs from the public `relomy/dfs-common` repo over git; no
sibling checkout or GitHub credentials are needed.

`uv sync` installs whatever `uv.lock` has recorded for the pinned tag; it
does not advance on its own, and `uv lock --upgrade-package dfs-common` alone
will not move past the pinned tag. To refresh, bump `tag` for `dfs-common` in
`pyproject.toml` first, then:

```bash
uv lock --upgrade-package dfs-common
uv sync --locked --all-groups
uv run --locked pytest
```

Commit the `pyproject.toml` and `uv.lock` diff once the refreshed dependency
has been tested. Use `uv sync --locked` (or `uv run --locked ...`) for verification
that must fail on lockfile drift instead of rewriting it (this is what CI
runs).

For temporary local development against unpublished `dfs_common` changes,
`[tool.uv.sources]` can be swapped for an editable sibling path
(`{ path = "../dfs_common", editable = true }`) — revert it before committing.

## py-standard

The repo follows [py-standard](https://github.com/relomy/py-standard) `v0.4.0`
(shared Ruff base, canonical `[tool.ty]` settings, tool pins, commit-subject
rule). It is a `dev` dependency, pinned to its tag under `[tool.uv.sources]` in
`pyproject.toml`. The base Ruff rules are listed inline in
`[tool.ruff.lint] extend-select`; nothing is copied or inherited, and
`py-standard-check` verifies the list. `scripts/check-quality.sh` runs
`py-standard-check`, and CI runs that script.

Contributors can run the local mode after `uv sync --locked --all-groups`:

```bash
uv run --locked py-standard-check --local
```

Local mode also compares `.venv` with `uv.lock`; the fix for any mismatch is
`uv sync`. A local pass predicts a CI pass.

Upgrades are manual tag bumps: change the tag in `[tool.uv.sources]`, update the
`extend-select` list and tool pins to match the new tag's README, run `uv lock`,
and update the version in this document. Scripts, hooks and CI carry no tag.

### Commit subjects

Commit subjects and PR titles are checked by `py-standard-commit-subject`; the
rule is in [`WORKFLOW.md`](WORKFLOW.md#commits). CI checks PR titles. Enable the
`commit-msg` hook once per clone, and run `uv sync` in each fresh checkout:

```bash
git config core.hooksPath .githooks
```

Keep the path relative so each worktree runs its own hook. The setting is shared
by all worktrees of a clone, so a worktree on a commit without `.githooks/` runs
no hook. With it set, Git no longer runs hooks in `.git/hooks`.
