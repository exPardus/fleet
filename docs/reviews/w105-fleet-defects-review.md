# YELLOW — w105 fleet defects review

**Head:** `bbd3ba96ef8eb6f16829ebb1a292d33552c39254` (branch `w105/fleet-defects`) atop base `d2ce086`, 10 commits.
**Reviewer:** `w105-review`, Opus 5.5, 2026-09-28. Read-only on live homes; all probes ran in temporary repos and homes.

**Verdict:** YELLOW (merge, with nits). Each of the ten commits does what it claims, and none of them weakens a pin. `_wave_sync_merges` passed every adversarial history I built. All 21 allowlist entries hold `load_registry` lexically inside `with fleet_lock():`, and no view verb reaches them. The lane's suite claim was off by one. My full 3.12 run had **2** failures, not 1. The second failure is an intermittent race in the Codex host that predates w105: w105 does not touch `bin/fleet_codex.py`. It does not block this merge, but it needs its own follow-up (N1).

## 1. `_wave_sync_merges` (f4133eb): can a foreign merge get through as a "sync"?

The rule treats a merge as a sync when it is off the first-parent mainline and every non-first parent is an ancestor of the landing's first parent (`before`). Mainline merges are excluded explicitly (`fields[0] in mainline`), so a mainline merge with a foreign subject can never be classified as a sync. Beyond the lane's three tests, I ran these real-git adversarial histories (`bin/fleet.py` imported; script kept in the job's tmp directory):

| History | sync | UNPARSED | Correct? |
|---|---|---|---|
| Octopus merge inside the lane: `main` + unlanded foreign branch | none | the octopus | yes: one foreign parent is enough to reject it |
| Reversed-parent sync (main first, lane second) fast-forwarded into the lane | none | the merge | yes: conservative |
| Lane merges branch `b` before `b` lands later in the same wave | none | the merge | yes: `b` is not an ancestor of `before` at the landing that carried it |
| Lane merges a commit from before the wave (no-op) | none | none | yes: git creates no merge commit |
| Lane is **based on** an unlanded foreign branch F, and F had synced `main` | F's sync merge | none | acceptable, see N2 |

Mainline landings that fast-forward a lane still put the lane's sync merge on the first-parent chain, so it stays UNPARSED. That is correct, because such a lane has no `merge(<lane>):` line. The changelog gate skips sync merges only. SPEC §wave-close and SKILL.md were updated in the same commit.

## 2. The 21 `load_registry` allowlist additions (6899aa2)

I checked them with an AST walk over `bin/*.py` (script kept in the job's tmp directory):

- **Lexical lock:** every `load_registry()` call in all 21 functions sits inside `with fleet_lock():`. There are 0 unlocked calls. The functions checked: `_cmd_spawn_codex_native` 5582/5654, `_cmd_spawn_codex_mcx` 5701/5710/5721, `_dispatch_codex_supervisor_body` 17087/17168/17246, `_cmd_codex_sup_handoff_begin` 17729/17879, `_reconcile_codex_handoff_predecessor` 15670/15718, and 16 others with one call each.
- **View reachability:** I traced the call graph from each view root that `commands/*.md` runs with `!`: `cmd_status --stale-ok` (returns before any lock), `cmd_peek`, `cmd_result`, `cmd_doctor`, `cmd_sup_status`, `cmd_knowledge`. I also traced every `fleet.*` symbol that `bin/fleet_statusline.py` imports, including `status_snapshot`. None of these reaches any of the 21 entries. The only view-adjacent path is **bare** `fleet status`, which reaches the send-supervisor quartet (`_reserve/_clear/_commit_codex_supervisor_operation`, `_freeze_codex_supervisor_preclaim`) through `notify_lane_done`. Bare `status` is the probing, persisting verb (it already takes `fleet_lock` + `load_registry` itself), not the view, so this is allowed.
- `_persist_codex_result_observation` now uses `read_registry_no_repair`. The new pin `test_codex_result_persistence_refuses_a_corrupt_registry_without_quarantine` checks that the corrupt file is left byte-identical and that no quarantine sibling appears. Removing `_cmd_spawn_codex` from the allowlist is also correct: it now routes to its two spawn paths and no longer calls `load_registry` itself.

## 3. Test-side fixes: none weakens a pin

- **1ece2f0 (symlink interpreter):** the tests still run the shim through a path that contains a space (or through a path without one). Only the way the binary is placed changed. A copied python-build-standalone binary cannot find its stdlib. Copying remains the fallback.
- **20dea7e (fleet_codex sibling):** codex spec §5 names `bin/fleet_codex.py` as the synchronous adapter. The pin gets stronger: `fleet_codex` itself is now checked and limited to stdlib + `fleet_errors`.
- **f022bd3 (clock per row):** an import-time `NOW` aged each row by the length of the run (about 40 minutes), which pushed it past the launch-claim window. Reading the clock per row restores the intended "fresh" row. The window under test is unchanged.
- **96ac680 (ready_timeout 5→20 in `_ensure`):** readiness is polled every 25 ms, so a larger bound only matters on a slow host. The tests that pin the timeout path (`ready_timeout=1`, `0.2`, `2` at lines 527–619) are untouched.
- **ea88a6a:** the three pins that expect a drive-qualified path to be refused now spell the drive (`C:`) on every OS. POSIX absolute-path flattening stays pinned by `test_a_posix_absolute_and_a_unc_path_are_flattened_not_escapes`. The `_q_outline_rels` absolute early-return restores the documented refusal for an absolute path outside the root.
- **a6b3067 (`testpaths = tests`):** fixes the conftest collision from `tools/fingers`, and the collected count is unchanged. **09f43f2** adds a pin only. **bbd3ba9** names the Codex heartbeat writers one by one instead of widening the predicate, which is the right shape.

## 4. Docs currency

`tests/test_docs_currency.py` covers only `bin/*.py` changes. f4133eb updates SPEC.md and SKILL.md. 6899aa2, ea88a6a and bbd3ba9 each carry `Docs: n/a -- <reason>`, and a6b3067 also carries one voluntarily. The five test-only commits fall outside that population. `test_docs_currency` passes.

## 5. Suite

- **3.12 full suite:** `nice -n 10 flock /tmp/fleet-tests.lock uv run --no-project --python 3.12 --with pytest python -m pytest -q` gave **2 failed, 5758 passed, 18 skipped, 3 xfailed in 649.79s**.
  - `test_steering.py::TestPlatformAdapterBoundary::test_no_os_branches_in_bin_or_tools_outside_the_one_exemption` fails on `os.name` in `bin/fleet_codex.py`. The lane expected this one and left it for a design decision. It fails deterministically, and it also fails when `test_steering.py` runs alone.
  - `test_codex_host_ipc.py::test_two_concurrent_starters_share_one_host_and_one_app_server` fails with `UnsafeHostState: Codex host key has invalid length`. This one is **intermittent**: it passed 10 of 10 isolated reruns on 3.12. See N1.
- **3.10, targeted:** `test_wave_close`, `test_w105_defects`, `test_load_registry_callers`, `test_views_doctrine`, `test_fleet_index`, `test_index_split`, `test_terminal_surface`, `test_w103_registry_hygiene`, `test_codex_host_ipc`, `test_liveness_readers`, `test_docs_currency`, `test_doctrine_citations` gave **685 passed, 3 skipped**.

## Nits and follow-ups (non-blocking)

- **N1: key-creation race, predates w105, needs a follow-up lane.** `bin/fleet_codex.py:328-336` `_create_key` does `O_CREAT|O_EXCL`, *then* `os.write`. Meanwhile `CodexHostClient.ensure` calls `cls._existing(home)` at `:957` **before** it takes `_host_lock`. `_existing` calls `_read_key` on any existing `host.key` (`:1035-1036`). A second starter can therefore read the empty file in that window.
  - Failing case: open `host.key` with `O_EXCL` without writing, then call `_read_key`. That raises `UnsafeHostState('Codex host key has invalid length')`, which is exactly what the full suite showed.
  - This is a product defect. A concurrent `fleet spawn` of two Codex lanes could hit it. It is not a test flake to be fixed by widening a timeout.
  - Suggested fix: write the key to a temporary file, fsync it, then `os.link(tmp, path)` (which keeps the EXCL semantics) and unlink the temporary file. Alternatively, move the pre-lock `_existing` read so a zero-length key is never fatal before the lock is held.
- **N2:** a lane built on top of an unlanded foreign branch F carries F's sync merge through as a "sync". F's non-merge commits were never visible to the audit either, so this is no weaker than before. Before f4133eb, though, the F sync merge happened to surface as UNPARSED. I would accept this rule as it stands.
- **N3 (lane flag, agreed):** `/fleet:result` on a native Codex supervisor still contacts the host, takes `fleet_lock` and calls `save_registry` (`_persist_codex_result_observation`, fleet.py:6200). That is still a views-doctrine violation, now without quarantine. `test_views_doctrine` does not cover this branch. I recommend a follow-up that moves the persistence out of the view path, or pins it as a named exception.
- **N4 (lane flag, broader than stated):** the Codex supervisor heartbeat is refreshed by `_commit_codex_supervisor_operation` (fleet.py:2111-2114). It is reached through `notify_lane_done → _cmd_send_codex_supervisor` from `fleet send`, and also from bare `fleet status`, `fleet wait` and the `lane-done` Stop hook (`cmd_lane_done`). In each case a real steer or turn start is committed, so the heartbeat truthfully records a turn being started. Non-blocking, but the census docstring should say that the writer is reached from lane-completion delivery.
- **N5:** the bbd3ba9 message says "8 native Codex supervisor writers by name". The census names 6 functions covering 8 sites. The docstring ("17 write sites") is correct.
