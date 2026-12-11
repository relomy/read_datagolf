# Issue tracker

Issues and specs live in GitHub Issues for `relomy/read_datagolf`.
Use `gh` from this checkout and pass `--repo relomy/read_datagolf`
when the target could be ambiguous. Follow the repository's command
guidance for GitHub authentication.

- Publish, fetch, and list tickets with `gh issue create`, `gh issue view`,
  and `gh issue list`. Use `--body-file` for multiline issue bodies.
- Use `gh issue comment`, `gh issue edit`, and `gh issue close` to record
  decisions, update labels, and close tickets.
- Use GitHub sub-issues for parent relationships and native issue
  dependencies for blockers. A ticket is ready when all blockers are closed.

**PRs as a request surface: no.**

## Wayfinding

Keep the map in an issue labeled `wayfinder:map`. Link tickets as
sub-issues and label them with the corresponding `wayfinder:<type>`.
Claim the first open, unassigned ticket in map order with no open
blockers. Record the outcome on the ticket, close it, and link the
decision from the map.
