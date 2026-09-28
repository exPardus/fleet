# Independent review: w104 wake reliability

- Branch under review: `w104/wake-reliability` @ `41b1bf5` (base `d2ce086`)
- Reviewer: w104-review (claude-opus-5-5), 2026-09-28
- Scope: `bin/fleet.py`, `bin/fleet_keeper.py`, `bin/hooks/stop_mailbox.py`, `docs/SPEC.md`,
  `tests/test_wake_reliability.py`, and the two changed tests.

## Verdict: YELLOW. Merge, then fix the nits.

Nothing blocks the change itself. The ownership rule is no broader than the
registry's per-home sid union. The dedupe marker holds when the Stop hook and the
sweep both fire. Lock hold is bounded. No view path takes `fleet.lock`.
Replaying the rule read-only against the live PM, exPardus, tap and fleet homes
found no first-deploy storm.

The merge onto `server/persistent-fleet` is not clean. The merge commit must
resolve one SPEC.md conflict and re-point the self-citations that w104's inserted
lines shift (M1). Do that inside the merge. Do not land it as-is.

## Findings

### M1: merge onto server/persistent-fleet needs manual work (must do at merge time)

`git merge-tree server/persistent-fleet 41b1bf5` (tip `26ae33c`, which includes
w106 `0f714db` and w105):

- **CONFLICT** in `docs/SPEC.md` (§5 verb table). w104 edits the `sup-guard` row,
  and w105 edits the `wave-close` row next to it. Resolution: keep w104's
  `sup-boot / ... / sup-guard` row and w105's `wave-close` row. I checked that
  resolution in a scratch export.
- With SPEC resolved, the merged tree fails **6 tests**. All six pass on
  `server/persistent-fleet` alone (23/23):
  - `tests/test_self_citations.py` (4): for example, `fleet.py:12652 cites :8572,
    which is blank`, `fleet.py:829 cites :13583 as being in
    _identity_abstention_note, which spans 13602-13621`.
  - `tests/test_retired_sid_citations.py` (2): `bin/fleet.py:7169 is cited as a
    retired_sids writer and is not one`.

  Cause: w104 inserts about 175 lines into `fleet.py`, above and below the
  `@line` citations that w105 had just re-pointed. The merge commit has to
  re-point them and re-run these two files on 3.10 and 3.12. SPEC `@NNNN` refs
  for sup-boot, which `test_self_citations` enumerates, shift the same way.

### Y1: a seize or limit-transfer still orphans running lanes (the "every finish" claim is not met)

`_lane_owned_by_claim` (`bin/fleet.py:19373`) matches the claim lineage or the
**holder row's** sid union. Seize and limit-transfer mint a new lineage
(`bin/fleet.py:13193`) and a new holder row. Lanes spawned by the predecessor
therefore match neither: their Stop hook skips them, and the sweep skips them.
This is pre-existing and was done on purpose ("a parked predecessor ... has not
vouched for transfer of worker ownership"). But the PM home is in this state
right now. The claim `inc-20260928T102146Z-25bc` was seized at 10:21Z. The
running lanes `pm-w12-scalp` (lineage `…924d`) and `pm-w12-nores-6c` (lineage
`…d346`) are owned by no current claim. When they finish, **nobody receives
LANE-DONE**. Probe `test_seized_predecessor_lane_not_owned` confirms the silence.
Handoff does carry lineage (`fleet.py:18228`), so handoff successors are
covered. This is not a regression from w104. It should be the next wake item,
for example "a seize adopts non-archived lanes whose owner row is archived or
dead". It may also be worth a SPEC sentence saying seize does not inherit
LANE-DONE.

### Y2: first-deploy re-delivers already-announced finishes, once per lane (bounded)

Existing markers are 2-element `[sid, last_dispatch_at]`. New keys are
3-element when a transcript is readable (`_lane_done_turn_key`,
`bin/fleet.py:19427`). So `lane_done_notified == turn_key` (`:19478`) is false
for every lane that was already announced. The first keeper sweep sends **one
duplicate LANE-DONE per owned, non-archived, roster-idle lane**, and after that
the marker is 3-element and stable. Probe `test_legacy_two_element_marker_redelivers_once`
confirms exactly one duplicate.

Live impact, replayed read-only on 2026-09-28:

| Home | Holder row | Owned lanes | Eligible |
|---|---|---|---|
| PM | idle | 0 | 0 |
| exPardus | `dead-suspected` | 3 idle | 0 (early return) |
| tap | idle | 34 dead | 0 (sweep is idle-only) |
| fleet | claim released | – | 0 |

Nothing would fire today. Optional hardening: treat a stored 2-element marker
equal to `key[:2]` as delivered.

### Y3: removing the heartbeat gate makes abandoned-but-unreleased claims wakeable

This is the intended fix (an idle holder does not beat). The side effect is that
a home the operator stopped using without `sup-release` can be woken again by a
stray lane finish. tap is such a home: its claim heartbeat is from 2026-09-26,
and the holder row is `idle` in the registry. Today it is safe. Every tap lane is
dead, and `_cmd_send_native` recomputes a roster-gone holder as dead, refuses,
and persists `dead`, so later notifies return early. So there is no loop, and
the keeper already pages that home as `supervisor-stalled`. Recommend frozen
homes use `sup-release`. Record that under OPERATOR-GATES if the operator agrees.

### N1: sup-boot nonce fix covers only `FleetCliError`

`bin/fleet.py:13216` catches `FleetCliError` from `_render_boot_bundle`. GOALS
and INDEX are read with `except OSError` (`:13015`, and the INDEX read below
it). A non-UTF-8 `GOALS.md` raises `UnicodeDecodeError`, a `ValueError`, *after*
the claim and nonce hash are committed, and the plaintext is never printed. Probe
`test_non_utf8_goals_after_commit_loses_nonce` confirms this: `NONCE:` is absent
from stdout while `nonce_hash` is written. The fix is to catch
`(OSError, ValueError)` on those two reads, or to widen the except at `:13216` to
`Exception`, since it re-raises anyway. The refusal and render paths reached
through `FleetCliError` are fixed. `_supervisor_reap` swallows its own errors.
So the brief's "no committed-but-unprinted generation on any path" holds except
for this decode edge.

### N2: keeper kill mid-send can leave a marker set without delivery

The keeper runs `sup-guard --do` with `timeout=180` (`bin/fleet_keeper.py:352`).
The sweep is serial: one roster fetch, then per lane a notify. That notify can
include a 5 s retry, a `git rev-parse` capped at 5 s, and a native send, and the
first send to an idle supervisor is a fresh supervisor body start. After that,
the WAKE send may run. With at most 3 live lanes this fits comfortably. But if
the timeout does kill the process after `rec["lane_done_notified"] = turn_key`
is saved and before the send completes, the `except` that clears the marker
never runs, and that finish is lost silently, which is the failure this lane
exists to remove. Low probability. Consider capping sweep deliveries per tick,
or setting the marker only after a successful send, with the lock re-check
guarding against duplicates.

### N3: Codex supervisors can get LANE-DONE and the wake brief in one tick

For a Codex claim, the sweep runs before `_cmd_codex_sup_guard` observes. If the
sweep's LANE-DONE lands on a stale idle Codex holder and the Codex observation
does not yet reflect it, WAKE also sends `wake.md`. Both messages are harmless.
Native avoids this because `_wake_supervisor_native` pre-claims `working` under
the lock before observe re-reads. No action needed beyond awareness.

### N4: SPEC wording

The §5 row still calls `sup-guard` "the lock-free one-line interface verdict".
The verdict is still lock-free, but `--do` now takes `fleet.lock` per lane
inside `notify_lane_done`, as it already did through `cmd_send` on WAKE.
Suggested wording: "the verdict is lock-free; `--do` actions take `fleet.lock`".

## The hardest questions, answered

1. **Can another supervisor, another home, or a foreign session wake this
   supervisor?**
   - **Foreign session:** no. The hook first finds the lane's row by its
     *current* `session_id` (`stop_mailbox.py:296`), and an unregistered session
     returns False.
   - **Interface-spawned lanes:** no. `spawned_by_lineage` is stamped only when
     the spawner sid equals the claim holder (`_spawning_claim_lineage`,
     `fleet.py:13422`), and the interface's sid is not in the holder row's union.
   - **Another home:** no. Registries and INCARNATION are per home.
   - **Other supervisor rows:** no. Every incarnation gets a new `sup|inc-…`
     row. The PM registry has 20 such rows, and `retired_sids` never crosses
     incarnations, so the union cannot reach a predecessor's lanes. See Y1 for
     the opposite problem.
   - **Test coverage:** `test_foreign_lineage_and_foreign_sid_are_not_delivered`
     and `test_stop_precheck_still_skips_a_foreign_lane`.
   - **Consistency between hook and fleet:** both return the first row whose
     sid union contains the holder sid, so the hook's re-implementation of the
     union matches `supervisor_claim_sids`.
   - **Dead or archived supervisor:** cannot be woken.
     `_claim_holder_row_name` excludes archived rows. `notify_lane_done`
     refuses dead, interrupted, dead-suspected, limited and over_ceiling holder
     rows. A roster-gone holder still marked `idle` is caught by
     `_cmd_send_native`'s recompute, which refuses and persists `dead`. See Y3
     for claims that were abandoned but never released.
2. **Duplicate storms:** none. Marker check-and-set happens under `fleet.lock`,
   so a hook and a concurrent sweep deliver once. Probe
   `test_hook_then_sweep_same_finish_single_delivery` ran one hook call, then
   three sweeps: one send. The uuid key is stable while no new assistant entry
   is appended. A failed send clears only its own marker, and each keeper tick
   retries it once. First deploy: see Y2 (at most one duplicate per lane, zero
   live today).
3. **Lock discipline:** bounded. Under `fleet.lock`, `notify_lane_done` does a
   registry read, `read_outcomes(name, sid)`, and at most one
   `~/.claude/projects/*/<sid>.jsonl` glob. That is one level deep over 291
   project directories on this host, plus one 64 KB tail read. No subprocess
   runs under the lock: `git rev-parse`, the roster fetch and the send all run
   outside it. The sweep itself reads with `read_registry_no_repair` and no
   lock, and never quarantines. It runs only under `--do`, and
   `test_sup_guard_preview_never_sweeps` pins that. `tests/test_views_doctrine.py`
   passes. No view reaches `sweep_lane_done`.
4. **sup-boot nonce ordering:** fixed for bundle refusal
   (`test_boot_bundle_refusal_still_delivers_the_nonce`). The residual decode
   path is in N1.
5. **The two intentionally changed tests are justified.**
   - `test_lane_done.py`: the `stale` case is dropped. SPEC §8 now says "Claim
     heartbeat age is not a condition (an idle holder does not beat)", and that
     removal is the intended fix. The `dead` holder and `released` claim cases
     are kept.
   - `test_boot_bundle_cost.py::test_an_oversized_bundle_is_refused`: now
     monkeypatches the cap to 500. GOALS alone can no longer exceed 20,000 after
     the 8,000 cap, so the old fixture could not reach the refusal. The new
     `test_oversized_goals_are_capped_with_a_pointer` pins the cap. SPEC §12
     documents both the cap and the refusal-still-prints-NONCE rule.
6. **Tests:** see Verification.

## Verification

```
# at 41b1bf5
# targeted, both interpreters
uv run --no-project --python 3.10 --with pytest python -m pytest -q \
  tests/test_wake_reliability.py tests/test_lane_done.py tests/test_boot_bundle_cost.py \
  tests/test_views_doctrine.py tests/*keeper* tests/*sup_boot* tests/*sup_guard* tests/*stop*
  -> 292 passed, 2 skipped (3.10); 292 passed, 2 skipped (3.12)
```

```
# at 41b1bf5
# full suite, 3.12, nice -n 10 flock /tmp/fleet-tests.lock
  -> 22 failed, 5750 passed, 18 skipped, 3 xfailed (678 s)
# the 22 failures re-run at base d2ce086 (same interpreter): 21 fail there too
# (self_citations x7, retired_sid_citations x2, fleet_index x3, load_registry_callers x2,
#  terminal_surface x2, docs_currency, fleet_q, index_split, liveness_readers, steering).
# The 22nd, test_w103_registry_hygiene::TestNativeCodexKill::
#  test_kill_in_the_bound_window_is_refused_as_launch_in_flight, passes 3/3 in isolation
#  at 41b1bf5. It is the import-time clock flake that w105 f022bd3 fixes on server/persistent-fleet.
# No new failure is attributable to w104. The lane reported 27F; this host saw 22F.
```

```
# volatile: merge simulation against server/persistent-fleet tip 26ae33c
git merge-tree --write-tree --name-only server/persistent-fleet 41b1bf5
  -> CONFLICT (content): docs/SPEC.md
# after resolving SPEC (w104 sup-guard row + w105 wave-close row):
pytest tests/test_self_citations.py tests/test_retired_sid_citations.py
  -> 6 failed (merged) vs 23 passed (server tip alone)
```

```
# live: read-only replay of _lane_owned_by_claim / _claim_holder_row_name
# on the PM, exPardus, tap and fleet homes' state/fleet.json + supervisor/INCARNATION (2026-09-28)
PM: holder sup|inc-20260928T102131Z-4558|boot, owned lanes 0 (running pm-w12-scalp, pm-w12-nores-6c unowned after the 10:21Z seize)
exPardus: holder dead-suspected; tap: holder idle, 34 owned lanes all dead; fleet: claim released
```

The probe tests are ad hoc and not committed. They were run from a scratch copy
against the fixtures in `tests/test_wake_reliability.py`:
`test_hook_then_sweep_same_finish_single_delivery`,
`test_legacy_two_element_marker_redelivers_once`,
`test_seized_predecessor_lane_not_owned` and
`test_non_utf8_goals_after_commit_loses_nonce`. All 4 passed, which confirms the
behaviour described above.

## Recommended merge recipe

1. Merge `w104/wake-reliability` onto `server/persistent-fleet`. Resolve the
   SPEC §5 conflict by keeping w104's sup-guard row and w105's wave-close row.
2. Re-point the shifted `fleet.py` self-citations until
   `tests/test_self_citations.py` and `tests/test_retired_sid_citations.py` pass
   on 3.10 and 3.12.
3. Optional in the same merge: N1 (`except (OSError, ValueError)` on the GOALS
   and INDEX reads) and N4 (SPEC wording).
4. Queue Y1 (a seize adopts orphaned lanes) as the next wake item.
