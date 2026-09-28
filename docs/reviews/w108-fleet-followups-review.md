# RED — w108 fleet follow-ups review

**Head:** `552dbcc` (branch `w108/fleet-followups`) atop base `a950bab`.
**Brief:** `state/briefs/w108-fleet-followups.md` (five fixes, each with a regression test).
**Reviewer:** independent Claude lane `w108-review` (claude-opus-5-5). Read-only; nothing fixed.

**Verdict:** RED, for one blocker that is quick to fix. The full suite goes from 1
failure at base (`test_steering`, fixed here) to **3 new failures on both Pythons**.
`bin/fleet.py:558` now imports `fleet_platform` at module load, but
`tests/fleet_sources.py:11` `IMPLEMENTATION_FILES` does not list
`fleet_platform.py`. Any staged install tree built from that list therefore cannot
start `fleet.py`. The lane reported a *filtered* suite, so this was not caught. A
wave-close floor check on this tree would fail.

Otherwise, all five fixes are correct and each new regression test fails when its
fix is reverted. Two operator documents contradict the new guard `WAKE` arm, and
three conditions of the new predicate have no test. Once B1 is fixed and the suite
reruns at 0 failures, this becomes YELLOW (merge + nits).

## Checks

Full suite at `552dbcc`, run as
`nice -n 10 flock /tmp/fleet-tests.lock uv run --no-project --python 3.1x --with pytest python -m pytest -q`
(unfiltered):

- **3.10:** `3 failed, 5831 passed, 18 skipped, 3 xfailed` (737 s)
- **3.12:** `3 failed, 5831 passed, 18 skipped, 3 xfailed` (688 s)

The failures are identical on both:

```
tests/test_sid_collision.py::TestTheRetargetIsRealAndStillOpen::test_a_sid_the_install_root_home_carries_retargets_a_destructive_verb
tests/test_sid_collision.py::TestTheRetargetIsRealAndStillOpen::test_without_the_collision_the_same_drive_stays_home
tests/test_sid_collision.py::TestTheRetargetIsRealAndStillOpen::test_the_shipped_sids_would_still_retarget_if_a_home_carried_them
  child: from fleet_platform import PLATFORM, ... -> ModuleNotFoundError: No module named 'fleet_platform'
```

`test_steering` (the base failure) now passes.

Targeted (8 touched test files, 3.12, scratch copy): `367 passed`, no skips. This
includes both Codex host socket files (`test_codex_host_ipc.py`,
`test_codex_interface_auth.py`), which the lane could not run.

Mutation probes (each fix reverted or weakened in a scratch copy, then only the
relevant test file run):

| Mutation | Result |
| --- | --- |
| M1 remove the new `WAKE` arm in `_sup_guard_decide` | 4 failed — pinned |
| M2 restore the unconditional `lane_done_notified = turn_key` | 1 failed — pinned |
| M3 write the key in place after the rename | 1 failed — pinned |
| M4 drop `_carry_adopted_lineages` in `cmd_sup_handoff_complete` | 1 failed — pinned |
| M5 drop the carry in `_rollback_codex_handoff_activation` | 1 failed — pinned |
| M5b drop the carry into `predecessor` at Codex handoff-begin | 1 failed — pinned |
| M6 ignore `archived_at` on the holder row | 1 failed — pinned |
| M10 accept a non-idle holder row | 1 failed — pinned |
| M7 drop `_lane_owned_by_claim` (any working lane wakes) | **all pass — unpinned** |
| M8 drop the lane `status == "working"` condition | **all pass — unpinned** |
| M9 drop the `_is_supervisor_shaped` lane exclusion | **all pass — unpinned** |

## Item by item

### 1. Guard wakes an idle holder with owned working lanes — correct

`_sup_guard_observe` (`bin/fleet.py:16289-16300`) sets
`idle_holder_with_working_lanes` only when all of these hold:

- the state is `held`;
- the holder's registry row exists, is `idle`, and is not archived;
- some non-archived, non-supervisor-shaped row is `working` and owned through
  `_lane_owned_by_claim`: lineage, adopted lineage, or the holder's sid union.

`_sup_guard_decide` (`:16445`) consults the flag only after every earlier gate has
passed: goals, registry, roster, handshake, pending, limited, over-band, seize,
fresh-heartbeat, and another-live-body. So:

- **Released or none claims:** never reach it, because `registry` is `None` unless
  the state is `held`.
- **Dead, archived, or missing rows:** still return `DISPATCH`. Tests cover the dead
  and archived cases; an existing test covers the no-row case.
- **dead-suspected, interrupted, or limited rows:** not `idle`, so they return
  `DISPATCH` (limited already pages earlier).
- **Other homes:** only this home's registry and claim are read, so they cannot
  match.
- **Wake storm:** at most one `cmd_send` per `--do` invocation (the existing retry
  loop). The source is read-only (`_registry_records_or_none`, never
  `load_registry`), so the views doctrine is intact.
- **Codex claims:** routed to `_cmd_codex_sup_guard` beforehand, which is unchanged.

Non-blocking notes:

- **N1a — raw registry status.** Lane `working` is the raw registry status, which is
  refreshed only by lock-holding verbs (`status`, `send`, `wait`, `clean`). A lane
  that finished, or died, and was never refreshed still counts as working. The
  result is a wake, not a dispatch. A woken holder normally refreshes, so this is
  benign. Still, the arm is really "idle holder with lanes not yet reconciled",
  and the same tick's lane-done sweep uses roster-recomputed status instead.
- **N1b — holder row still says idle but the session is gone from the daemon.**
  Before, this was `DISPATCH`. Now it is `WAKE`, and `_cmd_send_native` persists
  `dead-suspected` and raises. That tick reports
  `PAGE supervisor wake send failed: …dead-suspected…`, and the next tick returns
  `DISPATCH`. The interface is still paged either way; replacement is one tick later.
- **N1c — untested conditions.** Mutations M7, M8 and M9 survive. Add negative
  tests:
  - a working lane with a foreign lineage and spawner still returns `DISPATCH`;
  - an owned `idle` lane still returns `DISPATCH`;
  - a supervisor-shaped working row does not wake.

### 2. Monotonic lane-done marker (N2a) — correct

`_settle_lane_done` (`:19562-19565`) now records `lane_done_notified` only if the
lane's current turn key, re-read under `fleet.lock`, still equals the key this send
carried. Traces:

- **Old send settles after a newer send:** sees the newer key, so it does not write,
  and the marker stays at the newer key. No duplicate.
- **Old send settles first:** does not write. The newer send then writes its own
  key. No duplicate.
- **Same finish observed twice:** suppressed by the pending claim as before, and the
  settle writes it.
- **Loss:** a delivered-but-unrecorded older finish is never recomputed, because the
  key moved on. The newer finish has its own send. Nothing is lost.

The test nests a real second `notify_lane_done` inside the first send, and M2
proves it is load-bearing.

- **N2 (edge, not worth code now).** If the transcript is unreadable at settle time
  but was readable at claim time, the key shape changes (2 elements instead of 3).
  The finish then goes unrecorded and can be re-sent once. This is the same
  one-duplicate budget the SPEC already grants a killed send.

### 3. Codex host key — correct

`_create_key` (`bin/fleet_codex.py:334-352`) does the following:

- writes a unique `O_EXCL` temp file at 0600;
- checks for a short write and calls `fsync`;
- calls `chmod 0600` through the adapter on POSIX;
- calls `os.replace` into `host.key`;
- unlinks the temp file in `finally`.

The only caller is `ensure()`, under `_host_lock` and after `key_path.exists()`, so
moving `O_EXCL` from the final path to the temp does not re-open a two-creator race.
Pre-lock readers (`_existing`, `_validate_fixed_paths`) now see either no key or a
complete one. The test asserts the path is invisible and the fd is 0600 at write
time; M3 proves it is load-bearing.

On Windows `_validate_fixed_paths` refuses before any key work, so the Windows path
is unreachable, and `os.replace` would work there anyway.

- **N3 (nit).** Unlike `_atomic_json`, there is no directory `fsync` after the
  rename. Durability of the rename relies on the host's later `host.json` dir-fsync
  in the same directory. That is fine in practice, but not stated anywhere.

### 4. `bin/fleet_platform.py` — an extraction, not a duplicate; test passes for the right reason

`bin/` had exactly one adapter, the fenced block inside `fleet.py`. The commit moves
it verbatim into `bin/fleet_platform.py`:

- `_WindowsPlatform`, `_PosixPlatform`, `UnsupportedPlatformError` and the single
  `os.name` selector all move.
- Each class gains `is_windows` and `is_linux` attributes.
- `fleet.py` re-imports those names inside its fence, so `fleet.PLATFORM` and
  `fleet.UnsupportedPlatformError` keep their identity, and the unused `ctypes`
  import is removed.

This matches the leaf `docs/archive/lanes/w6x-split-research.md` proposed.
`fleet_platform` is stdlib-only and pinned in `test_index_split`. On Linux there is
no behaviour change: `is_linux` equals the old `sys.platform.startswith("linux")`
and `is_windows` equals `os.name == "nt"`.

`test_no_os_branches_in_bin_or_tools_outside_the_one_exemption` passes because
`fleet_codex.py` and `fleet_codex_host.py` no longer contain any needle. The
sanctioned `stop_outcome.py` exemption is unchanged, and `fleet.py` is still
fence-scanned. The one new exemption is the adapter file itself, which is
legitimate, with a fence test in its place.

Non-blocking notes:

- **N4a — the lint can now be sidestepped.** `PLATFORM.is_windows` and `is_linux`
  are OS booleans. Any file may now branch on `_platform().is_windows` and pass the
  lint, because the needles only catch `os.name`, `sys.platform` and similar. The
  OS-specific primitives also stay in `fleet_codex.py`: `/proc` reads,
  `SO_PEERCRED`, and `creationflags`. This satisfies the letter of SPEC §16.8, not
  its intent ("OS-specific primitives in the adapter"). Follow-ups:
  - add `is_windows` and `is_linux` to the needles, with the Codex modules as named
    exemptions; or
  - move those decisions into adapter methods.
- **N4b — the replacement fence test is weaker.**
  `test_shared_adapter_contains_the_os_selector` checks only `os.name` outside the
  fence. A `sys.platform` or `platform.system` added outside the fence in
  `fleet_platform.py` would pass. Reuse `_OS_BRANCH_NEEDLES`.
- **N4c — stale test message.** The lint failure message still says OS branching
  "belongs in bin/fleet.py's PLATFORM adapter".
- **N4d — two handles.** `fleet.PLATFORM` is bound at import, while
  `fleet_codex._platform()` reads `fleet_platform.PLATFORM` at call time.
  Monkeypatching one does not affect the other. This only matters in tests.

### 5. `adopted_lineages` handoff and rollback integration tests — genuine

- `test_handoff_complete_preserves_adopted_lineages` runs the real path: begin, a
  real successor `sup-boot`, then `cmd_sup_handoff_complete`. It asserts both the
  lineage and the adopted list on the successor claim. M4 kills it.
- `test_native_handoff_rollback_preserves_adopted_lineages` drives
  `cmd_sup_handoff_begin` with a fake client that rejects `turn/start`, which
  reaches `_rollback_codex_handoff_activation`. It asserts the restored `held`
  claim keeps the list and that the successor row is gone. M5 and M5b each kill it,
  so both the carry into the stashed predecessor and the carry back on rollback are
  exercised.

### 6. Docs — partly stale (YELLOW)

These documents match the code:

- **SPEC §9 command table:** new `WAKE` sentence.
- **SPEC §8 lane-done paragraph:** "only advances the delivered marker if that turn
  is still the newest".
- **SPEC invariant 8:** adapter location.
- **codex-native-integration:** temp, sync, rename, and the shared adapter.

These documents are stale:

- **D1 — `skills/fleet/SKILL.md:167`.** It still says "stale + no live PID →
  `DISPATCH`".
- **D2 — `docs/operator/keeper-wake.md:26-27`.** It still says "A stale idle body
  must have a live PID in its current body's SID union before a wake is allowed.
  Stale state without a live body pages the interface." Both now contradict the
  idle-holder-with-owned-lanes `WAKE`, and the keeper recipe is what the interface
  reads.
- **D3 — `docs/PLAN-PROGRESS.md:16`.** The w108 row says "implemented in worktree;
  commit and push blocked by read-only Git metadata" and cites the lane's filtered
  counts. The interface has since committed it, so update the status on merge.
- **D4 (wording nit) — SPEC §9.** It says "by lineage, adopted lineage, or retired
  sid". The code checks the holder's whole sid union: the current sid plus retired
  sids.

### 7. Process

The brief asked for five commits, one per fix; this landed as one commit made by
the interface. This does not block the merge, but the fixes cannot be reverted one
at a time.

## Blockers

**B1 — `fleet_platform.py` is not in the implementation-file population.**

- **Where:** `tests/fleet_sources.py:11` (with the import at `bin/fleet.py:558`).
- **Failing case:** `TestTheRetargetIsRealAndStillOpen._install` (in
  `tests/test_sid_collision.py`) hard-links only `IMPLEMENTATION_FILES` into a
  throwaway `install/bin/`. The child `fleet.py` then dies with
  `ModuleNotFoundError`, which fails all 3 tests.
- **Scope:** product installs ship the whole `bin/`, so this is a suite and
  source-census defect, not a runtime one. It still blocks, because the brief's
  target was 0 failures and wave-close verifies both interpreter floors.

The fix has three parts. I checked this in a scratch copy; nothing was changed on
the branch. Adding `"fleet_platform.py"` to `IMPLEMENTATION_FILES` turns the 3
sid-collision tests green, but on its own it breaks 2 pins:

1. **`tests/test_fleet_sources.py:13`:** add `fleet_platform.py` to the expected
   set.
2. **`tests/test_steering.py::TestPlatformAdapterBoundary::test_no_os_branches_outside_adapter_block`:**
   the concatenated source now has two fences, and the test strips only the first.
   Make the test strip every `START…END` fence.

All three changes are needed; re-run the full suite on 3.10 and 3.12 afterwards.
Including the adapter in the census is also right on the merits: the
dispatch/registry censuses should see every module that `fleet.py` imports eagerly.

## Suggested follow-up (one small lane)

- Fix B1 (blocking). Then run the full suite on 3.10 and 3.12, unfiltered.
- Fix D1 and D2, plus the D3 status on merge.
- Add the N1c negative tests.
- Address N4a and N4b: add the needles and reuse `_OS_BRANCH_NEEDLES`.
- Optionally fix N4c.
