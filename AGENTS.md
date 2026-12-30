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
- Ship one package from the default branch. Keep the Python API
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
