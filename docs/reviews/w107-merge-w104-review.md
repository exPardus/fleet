# Review: w107 (w107/merge-w104 @ a950bab on 26ae33c)

Reviewer: w107-review (claude-opus-5-5), 2026-09-28. Scope: merge 647f1ef, Y1 649d379,
N2 517e6fe, N1 2441b35, N4 aa0c283, a950bab. w104 itself was already reviewed (cfe0157) and
is not re-reviewed here.

## Verdict: YELLOW (merge; two nits, neither blocking)

## 1. Merge 647f1ef

- SPEC §5 keeps both rows: w104's `sup-boot / ... / sup-guard` row (lane-done backstop under `--do`)
  and w105's `wave-close` row (`_wave_sync_merges` base-sync attribution) unchanged.
- No w105 behaviour lost. `git diff 26ae33c 647f1ef` touches only w104's 7 files; `pytest.ini`
  (testpaths), `bin/fleet_statusline.py`, `bin/fleet_index.py` are byte-identical to 26ae33c.
  The `bin/fleet.py` delta equals w104's own hunks plus self-citation re-points: diffing the
  `+/-` line sets leaves only `:NNNN` citation shifts. `cmd_result` and `_wave_sync_merges`
  are intact.

## 2. Y1 `adopted_lineages` (649d379)

- Writers: set only at `cmd_sup_boot` seize/limit-transfer (`bin/fleet.py:13238`). Carried
  unchanged by native handoff-complete (`:18321`), the Codex handoff (predecessor snapshot and
  activating claim, `:17886-17887`), and the Codex rollback restore (`:17648`). Every other
  `write_incarnation` site updates the claim in place: heartbeat, abort, bulk-retire, uncertain,
  Codex activating->held, releasing. So nothing silently drops the list. A fresh claim and a
  released claim start empty. The chain is capped at 16 (`ADOPTED_LINEAGES_MAX`).
- Readers: only `_lane_owned_by_claim` (`:19473`) and the Stop hook's `_lane_done_candidate`
  (`bin/hooks/stop_mailbox.py:332`). `_worker_is_foreign` and `_caller_proven_lineage` return and
  compare only `lineage_id`, so the kill, clean and respawn guards are unchanged.
- Adversarial probes all behave correctly. I ran them as a throwaway test file, not committed:
  - After a real `cmd_sup_boot` seize, the proven lineage is the new lineage, and a lane under
    the seized lineage stays `_worker_is_foreign`.
  - A legacy predecessor with no lineage adopts nothing.
  - A malformed adoption list (a string, or a nested list) does not match in the hook.
  - A released claim that still carries `adopted_lineages` delivers nothing, in both the bridge
    and the hook.
  - An unrelated lineage does not match (existing test). Neither does a foreign home, because the
    claim and registry are per home.

## 3. N2 marker after send (517e6fe)

- Loss: none found. If the process is killed mid-send, a `lane_done_pending` record stays behind
  and becomes retryable after 300 s through the Stop hook or the keeper sweep. A failed send
  clears it. If settling fails after a successful send, the only effect is a duplicate.
- Storm: none. A fresh pending record suppresses concurrent hook and sweep sends. Retries happen
  at most once per 300 s per lane finish, and only when an observer (Stop or keeper tick) runs.
  A send that hangs every time repeats at most once per keeper tick.
- **Nit N2a:** `_settle_lane_done(delivered=True)` writes `lane_done_notified = turn_key`
  even when a newer turn's pending claim or marker already exists (`bin/fleet.py:19619-19621`).
  If two finishes are in flight and the newer one settles first, the marker regresses to the
  older key, and the next sweep re-sends the newer finish once. Probe-confirmed. This is a
  duplicate, not a loss, and the SPEC already allows one. Optional fix: skip the marker write
  when the current pending key or marker differs from this turn's key.

## 4. N1, N4, a950bab

- N1: GOALS.md and INDEX.md reads now also catch `ValueError`, so a non-UTF-8 file renders a
  placeholder and `NONCE:` is still printed. Tests cover both files.
- N4: SPEC no longer calls `sup-guard --do` lock-free. The verdict is lock-free, and `--do` takes
  `fleet.lock`. Pinned by `test_spec_says_sup_guard_do_takes_the_lock`.
- a950bab: the `bin/fleet.py` AST at 517e6fe and at a950bab is identical once docstrings are
  blanked, so there is no code change.
- **Nit Y1a:** handoff carry is tested only at the unit level (`_carry_adopted_lineages`). No
  test runs `cmd_sup_handoff_complete` or the Codex rollback with a seeded `adopted_lineages`.
  I verified these paths by reading the code only.

## 5. Tests

Targeted set: wake_reliability, destructive_guard, handoff_seams, keeper_*, stillborn_handoff,
supervisor*, sup_*, view_quarantine, views_doctrine, wake_retirement, lane_done.

```
3.10: 1425 passed, 2 skipped
3.12: 1425 passed, 2 skipped
full 3.12 (nice -n 10 flock /tmp/fleet-tests.lock):
  1 failed, 5820 passed, 18 skipped, 3 xfailed
```

The one full-suite failure,
`test_steering.py::TestPlatformAdapterBoundary::test_no_os_branches_in_bin_or_tools_outside_the_one_exemption`,
flags `os.name` in `bin/fleet_codex.py`. It is **pre-existing**: that file and that test are
unchanged since the merge-base d2ce086 (last touched in 865e4bb), so it is not caused by w107.
It should be tracked separately.

Docs: n/a -- review record only.
