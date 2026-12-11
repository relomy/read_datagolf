# Workflow

## Commits

- Required format: `type(scope): short summary`
- Use lowercase `type` (`feat`, `fix`, `test`, `docs`, `chore`, etc.)
- Keep summary imperative and concise.
- Non-conforming commit messages are not allowed.

## Branch, PR, Review, and Merge

- Branch from `main` using a feature branch.
- Open a PR against `main` with a conventional-commit title
  (`type(scope): short summary`).
- CI must pass before merge.
- The maintainer squash-merges the PR.

## Handoff

In the final response, include:

1. What changed (files and behavior).
2. What commands were run.
3. What passed or failed.
4. Any follow-up risk or next step, if applicable.
