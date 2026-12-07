Goal: finish and locally land the w101 Codex notification repair after all gates resolve.

Done:
- Added a bounded 0.5s settle between successful literal tmux send and the single Enter.
- Added injectable `sleep_fn`/`settle_seconds`; preserved failure and sanitisation contracts.
- Added fake quiet-period regression, literal failure, and Enter failure coverage.
- Updated SPEC, PLAN-PROGRESS, and lane result files.
- Reproduced the six citation failures reported by the independent review.
- Re-anchored shifted `bin/fleet.py` self-citations to their actual source lines, including
  removing the two stale retired-sid writer coordinates instead of retaining both old and new.

Verified:
- `python -m pytest -q tests/test_sup_notify.py tests/test_interface_state.py`: 42 passed.
- Before the final two corrections, `python3 -m pytest -q tests/test_self_citations.py
  tests/test_retired_sid_citations.py --tb=short`: 6 failed, 17 passed; all six failures
  named stale `:6527`/`:9828` retired-sid writer citations.
- Corrected citation run: 23 passed.
- Prescribed `uv` Python 3.10 and 3.12 runs over notification, interface-state,
  and citation suites: 65 passed on each interpreter.
- Corrected full suite: 9 failed, 5492 passed, 16 skipped, 3 xfailed in 485.25s.
  Its nine failure node IDs exactly match the stored base worktree's nine IDs.
- Live Codex 0.155.1 proof: the changed helper returned true after 0.521s through
  an injected `tmux -L fleet-notify-verify` runner; `/status` preceded status-only
  Account/Weekly-limit markers and a fresh composer. No account values recorded.
- Scratch cleanup: Ctrl-C exited Codex; the isolated tmux server ended itself.

Blocked:
- None.

Next: none; hand the exact commits and verification evidence back to the interface. No push
was requested or performed.

Commit:
- `d42fe1c` records the citation re-anchor and closure evidence on top of sender commit
  `59ba916`.
- Merge `6fa06c9` landed both commits locally on `server/persistent-fleet` with the
  required `merge(w101/codex-notify): ...` subject.
- Post-merge code gates passed 65 tests on each required interpreter and the merge tree
  equals the lane tree. The install-home docs gate then exposed malformed metadata in the
  ignored runtime brief `state/tasks/w101-codex-notify.md`; moved its title/DONE pair to
  the first two nonblank lines and added its exact product `Serves` citation.
