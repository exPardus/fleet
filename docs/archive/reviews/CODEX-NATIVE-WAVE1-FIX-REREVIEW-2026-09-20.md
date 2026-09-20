# Native Codex wave-one fix rereview — RED

Reviewed exact head `c95859206e902721876fc34119b6e8cb7c1dc74a` against RED
`a2775ea582bf1d2f3ba57d1025268854d5a9744e`. The original IPC-peer,
symlink, schema/metadata, effective-policy, repository-gate, lock/route, and
Windows-claim defects are addressed. Public 0.155.1 remains pinned; genuine
UUIDv7/cwd/turn binding and no-blind-retry semantics survive. Unsupported native
verbs refuse before mutation; mcx stays default; Claude routes remain green.

**Blockers:** `_rollback_codex_preclaim` removes the guarded row under
`fleet.lock`, then restores/deletes brief and task files after releasing it. A
same-name claimant can enter between those steps and have its inputs overwritten
or deleted. Host validation bounds `operation_timeout`, but passes independent
`payload.timeout` to the serial app-server client without a finite/envelope cap;
an authenticated frame can occupy the host past its advertised deadline. The
role-pressure “test” checks JSON IDs and prose substrings only; it does not grade
actions or prove the no-interface-edit/delegate behavior required by §13.

Python 3.10 and 3.12 each: focused native/mcx/skill **246 passed, 2 skipped**;
source/docs gate **186 passed**; Claude CLI/core **194 passed, 2 skipped**.
`git diff --check` and `compileall` passed. No live provider, bridge, enablement,
or external operation ran.

Next: make rollback atomic, cap nested timeouts, add action-graded pressure pins,
then rereview. This remains an opt-in partial worker spawn, not full native.
