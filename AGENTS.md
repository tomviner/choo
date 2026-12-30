# Agent Notes

## Development commands
- **Lint:** `uv run ruff check .`
- **Format:** `uv run ruff format .`
- **Tests:** `uv run --group test pytest`

## Design and review

- Start from a passenger's decision: which train, when, where, and what
  could change the trip? Show relevant disruption without an extra flag.
  Distinguish unavailable information from an all-clear.
- Prefer memorable defaults and example-led help to more switches or
  guessed intent. Show alternatives when a station is ambiguous.
- Keep `main` as the only long-lived branch. Ship one package from it. Keep the Python API
  (`traintimes.sdk`) usable independently of terminal output. Rail semantics
  belong in the shared library, presentation in the CLI. Protect existing
  imports, scripts and machine-readable output.
- A change should solve a concrete passenger or developer problem. Test
  the user-visible behaviour, including failure cases. Prefer removing
  complexity to adding another abstraction or dependency.
- Before closing an issue, record the outcome **on the issue**. Say what
  shipped or was decided, why, how it was checked, and what remains. Link
  the relevant change and any open follow-up. A closed investigation does
  not mean its proposed feature shipped.

Use a single Rich rendering for terminal and HTML at the same width. Fix
narrow layouts here, not in a browser or separate mobile presentation.
Show the command above terminal output in examples, previews and screenshots.
Write for someone using Choo today. Explain how it works, not how it
changed. Keep history in the changelog only: one short line per release.

## Release history

- Add a short passenger or Python user note to `CHANGELOG.md` under
  `## Unreleased` with each user-visible change. Describe the effect, not
  the implementation. Keep unreleased work out of PyPI.
- Run `scripts/release.sh` for a normal release. It dates those notes and
  refreshes the generated **Release history** at the end of README.md (the
  PyPI description). Don't edit that section by hand. For corrections to
  published history, run `python3 scripts/changelog.py "$(uv version --short)" --write`.
- Update `RTT.md` when API coverage changes. Check the live PyPI description,
  changelog link and both artifacts after publication.
