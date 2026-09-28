# Review: w106 statusline interface mode

- Branch under review: `w106/statusline-homes` @ `e7813ea` (base `d2ce086`)
- Reviewer: w106-review (claude-opus-5-5), 2026-09-28, independent
- Scope: `git diff d2ce086..e7813ea`, checked against root `CLAUDE.md` and
  `docs/specs/terminal-surface.md` §4.3

## Verdict: YELLOW. Merge; the nits below are optional

No blocking findings. The views doctrine holds, interface detection is exact on
state that already exists, single-home machines never enter interface mode, and
the row rules match the spec text. The four existing tests that were edited
follow the operator-requested removal of the `+N dead` tail. None of them was
weakened.

## Tests run

`nice -n 10 uv run --no-project --python 3.1x --with pytest python -m pytest -q
tests/test_statusline_interface.py tests/test_views_doctrine.py
tests/test_statusline_home.py tests/test_statusline_home_tag.py
tests/test_terminal_surface.py`

| Python | Result |
|---|---|
| 3.10 | 556 passed, 2 skipped, 2 failed |
| 3.12 | 556 passed, 2 skipped, 2 failed |

The same two tests fail on both versions:
`TestCollaboratorInstall::test_fleet_python_may_be_a_path_containing_spaces` and
`TestCollaboratorInstall::test_fleet_python_still_accepts_a_multi_word_command`.
The error is `Could not find platform independent libraries <prefix>`. These are
**pre-existing and environmental**: they fail the same way at base `d2ce086` on
3.12. They copy or symlink a uv interpreter, and w106 does not touch that code.

I did not run the full suite. The targeted set above covers every file the diff
touches.

I also ran a throwaway probe to check paths the tests do not exercise. It used
the new test module's fixtures and lived in the job's tmp directory, not in the
repository. Its output is quoted below.

## 1. Views doctrine: PASS

- The new code reads two small marker files per listed home
  (`_read_marker`, `bin/fleet_statusline.py:790`). It then makes one
  `fleet.status_snapshot()` call per candidate home by swapping
  `fleet.FLEET_HOME`. The swap is restored in `finally`
  (`bin/fleet_statusline.py:913-941`).
- `fleet.py` builds every state path from `FLEET_HOME` at call time (`state_dir()`
  and the related helpers). There is no `lru_cache` or module-level path
  constant, so the swap cannot read one home's files under another home's
  nameplate.
- The code makes no tmux call and starts no subprocess. `$TMUX_PANE` is read
  from the inherited environment (`:1099`). It takes no lock and writes nothing.
  A corrupt registry is read, not quarantined. `TestDoctrine` pins this with
  `open`, `io.open`, `subprocess.run`, `Popen` and `fleet_lock` guarded, and it
  checks the corrupt `{bad` file byte-for-byte afterwards.
- `tests/test_views_doctrine.py` still passes and still pins
  `status_snapshot()` as non-quarantining. Interface mode reaches the registry
  only through that function, so the existing pin covers it.
- Every exit path returns 0. `main()` keeps its outer `BaseException` guard.
  `interface_homes`, `interface_view_homes` and the per-home loop each have
  their own guard. `test_a_crash_anywhere_exits_zero` covers this.
- The delegate chain is unchanged.

## 2. Interface detection: PASS

- A home matches this session only when one of these is exactly true:
  - `$TMUX_PANE` matches `%<digits>` (the same shape `interface-register`
    accepts) and equals that home's `state/interface-pane` after whitespace is
    stripped.
  - The blob's `session_id` is non-empty and equals that home's
    `state/interface-session`.
- An empty sid or pane never matches, including against an empty file. Malformed
  pane ids are parametrised in `test_a_malformed_pane_matches_nothing`.
- Candidates come only from `population["homes"]`, which is the operator's own
  homes list. A session that is not the interface gets `[]` and renders the
  single row it rendered before (`test_another_pane_is_not_the_interface`).
- On a single-home machine, `population_is_multi_home` gates the feature off
  whatever registration files exist
  (`test_a_single_home_machine_never_enters_interface_mode`).
- The only residual is pane-id reuse, and the spec already records it. The
  exposure is slightly wider than the spec says:
  - Any Claude session later started in the registered pane gets the interface
    bar.
  - A tmux pane on a different server socket (`tmux -L`) with the same `%N`
    also gets it.

  Either way, this puts the operator's own home rows on the operator's own
  screen. It triggers no action and writes nothing, so pull-only is not
  violated. Not blocking.

## 3. Row rules: PASS

| Rule | Code | Test |
|---|---|---|
| `sup working` when a live body is working | `_sup_state` :833 | `test_working_supervisor` |
| `idle <age>` from the freshest idle body; `stale` past 2 h | :838-842 | `idle_carries_its_age`, `old_idle_is_stale` |
| held claim with no live body uses heartbeat | :843-849 | `held_claim_with_no_live_body_uses_the_heartbeat` |
| `none` / no doctrine → suppressed unless working | :879 | `a_frozen_home_is_suppressed`, `frozen_home_drops_out_beside_a_live_one` |
| `done N unread` = stopped lanes newer than sup's turn | :893-903 | `lanes_finished_since_the_supervisors_turn_are_unread` |
| `N bodies` alarm kept | :885 | `two_live_bodies_still_alarm` |
| registry fault never suppressed | :867 | `a_registry_fault_is_never_suppressed`, `TestDoctrine` |
| at most 4 rows, `+N homes` last | :942-944 | `test_at_most_four_rows` (7 homes → `+4 homes`) |
| ASCII only, nameplate unforgeable | `home_nameplate` via `_safe` | `every_row_is_pure_ascii`, `hostile_directory_name...` |
| resolved home first, dedup by `home_identity` | `interface_view_homes` | `the_resolved_home_is_not_listed_twice`, `registered_pane_selects_the_home` |

The probe confirmed three paths that no test covers. They all match the spec:

- When §5 resolves no home, the terminus leads the bar:
  `['[fleet]: no home -- not initialized', '[pm:bef8]  work 1']`
- A listed home that was never initialised renders
  `[ghost:7448]  not initialized` rather than being suppressed.
- A held claim with no `heartbeat_at` renders `sup stale`, with no age.

## 4. The four existing test files that were edited: JUSTIFIED

| Test | Change | Assessment |
|---|---|---|
| `test_terminal_surface.py` `test_dead_is_not_rendered_at_all` | `"+11 dead" in` → `line == "[fleet]  work 1"` | Stronger: exact equality. |
| `test_terminal_surface.py` `test_an_all_dead_fleet_says_so...` | → `line == "[fleet]  no live workers"` | Stronger: exact equality. |
| `test_terminal_surface.py` `test_grey_is_reserved_for_inert_words` | asserts **no** grey on a live line, plus exactly one grey `no live workers` on an inert one | Keeps the "grey means inert" property and adds a negative check. |
| `test_terminal_surface.py` `test_a_dead_supervisor_body_is_not_rendered` | adds `"bodies" not in line` | Stronger. |
| `test_statusline_home.py:318` | `"+1 dead"` → `"no live workers"` | Still discriminating: the data home has only a dead worker, and the install home has a working one. |
| `test_statusline_home.py:954` | → `"dead" not in line` | Follows the spec change. |
| `test_statusline_home_tag.py:302` | expected tail drops `  +1 dead` | Follows the spec change. |

The spec (§4.3) was edited in the same commit. Its bucket-order and colour
paragraphs now say that dead rows are not rendered at all, so the tests and the
spec agree.

## Nits (non-blocking, in priority order)

1. **A read that raises is shown as `frozen`.** At `bin/fleet_statusline.py:937-938`,
   if every candidate home's `status_snapshot()` raises, the bar prints grey
   `[<home>] frozen`. The code's own principle for faults is that "silence would
   read as frozen" (`render_home_row` docstring). A home that could not be read
   is not known to be frozen.
   - Probe: `render_interface_rows([a], snapshot=<raises>)` returned `['[a:2c03] frozen']`.
   - Suggested fix: count the homes that raised, and render `[<home>] ?` or
     `unreadable` when at least one did.
2. **Four paths have no test.** No test covers:
   - `sup ?`
   - held-without-heartbeat `sup stale`
   - the terminus word leading the interface bar
   - `done` omitted when there is no supervisor evidence

   All four behave as the spec says (probe above). Pinning them would take four
   short tests.
3. **The wall-clock claim is untested.** §4.3 says "< 20 ms … Asserted by
   test", and w106 extends that sentence. No test in `tests/test_terminal_surface.py`
   or `tests/test_statusline*.py` times the statusline. There is no
   `perf_counter` or `monotonic` in either. This gap predates w106. Interface mode
   takes 5-28 ms per home by the author's own measurement, so the bar can
   exceed 20 ms, and the spec admits that. Reword the spec to "zero subprocesses
   asserted; the budget is measured, not asserted", or add a timing test.
4. **The dead-tail removal applies everywhere, not only in interface mode.** On
   single-home machines the row is no longer byte-identical to `d2ce086` when
   dead workers exist. This is intended: the operator asked for less noise, and
   the spec and tests were updated. The §5 "byte-identical to today" clause
   concerns home resolution, not this rendering change. Recorded so that nobody
   later reads the change as a regression.
5. **The pane-reuse residual needs two more cases.** The spec's residual
   paragraph should also mention that a later session in the same pane, or a
   pane with the same id on another tmux socket, gets the bar. See §2 above.

## Pre-existing (not w106)

A corrupt `supervisor/INCARNATION` makes `read_incarnation()` return `None`.
`_supervisor_tier_snapshot` then reports `none` rather than `unknown`, so both
the single row and the compact row say `sup none`.

- Probe: `[pm:be0a]  sup none  work 1`
- The spec's `?` word is therefore reachable only through an exception inside
  the snapshot.
- This is worth a separate item. It is not a w106 defect.
