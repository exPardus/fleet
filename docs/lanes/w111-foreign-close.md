# w111-foreign-close

DONE means: the targeted regressions pass on both required interpreters and the
foreign-home and hotfix contracts are documented.

Verdict: DONE — foreign homes use their own floor and landing-gate
configuration, and hotfix merges no longer masquerade as worker lanes.

Implementation commit: `4916aa0528e84c0f7d20fee26cbd86f7e3eb39bd`.

## Items and evidence

- Foreign `fleet land`: `bin/fleet_land.py` reads the home checkout's
  `supervisor/wave-close.json`; configured homes default to no fleet-only gates
  and can select built-in or `{name, command}` gates. The fleet home keeps its
  historical docs-currency and receipts defaults. Regression:
  `tests/test_fleet_land.py::test_foreign_home_config_disables_fleet_only_land_gates`,
  built-in/custom gate pass/fail, and nested-directory home-vs-lane precedence
  tests.
- Foreign `wave-close`: the existing per-home floor config now accepts the
  landing-gate selection, and the docs specify the same-home behavior.
- Hotfix merges: `merge(hotfix/<name>): ...` is excluded from worker joining,
  listed in throughput, contributes workers `0`, and counts in UNPARSED/UNJOINED
  denominators; unknown merge classes remain UNPARSED. Regressions include
  real-git hotfix-plus-unknown refusal tests in `tests/test_wave_close.py`.

## Checks

- Python 3.10: **137 passed** (`tests/test_fleet_land.py`,
  `tests/test_wave_close.py`, `tests/test_self_citations.py`,
  `tests/test_docs_currency.py`).
- Python 3.12: **137 passed** (same targeted files).
- `python3.10 -m py_compile bin/fleet.py bin/fleet_land.py`: passed.
- `git diff --check`: passed.

Follow-ups: none.
