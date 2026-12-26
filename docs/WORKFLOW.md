# Workflow

## Commits

- Required format: `type(scope): short summary`; the `(scope)` is optional.
- Types: `feat`, `fix`, `perf`, `refactor`, `test`, `docs`, `build`, `ci`, `chore`.
- Start the summary in lowercase and leave off the trailing period.
- Keep summary imperative and concise.
- Non-conforming commit messages are not allowed.

## Branch, PR, Review, and Merge

- Branch from `main` using a feature branch.
- Open a PR against `main` with a conventional-commit title
  (same format as commits).
- CI must pass before merge.
- The maintainer squash-merges the PR.

## Handoff

In the final response, include:

1. What changed (files and behavior).
2. What commands were run.
3. What passed or failed.
4. Any follow-up risk or next step, if applicable.
