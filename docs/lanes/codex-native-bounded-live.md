# Native Codex bounded live acceptance

DONE means: current-home public authentication is exercised once against a
new tagged disposable-worktree thread, with exact cleanup and no retry.

Date: 2026-09-21

## Current-home lifecycle: BLOCKED after one bounded start

The harness verified the sealed genuine Interface process proof, created a
fresh process-bound claim in a disposable Fleet home, and used the installed
app-server with the already-authenticated current `CODEX_HOME`. It did not read
or copy authentication files, log in, or call `thread/list`, `thread/resume`,
or any method on the Interface or another existing thread. Public rate-limit
preflight passed.

The single execution created tagged provider thread
`01a0c263-701d-76d1-a4be-1fee5f8e266a` in a fresh disposable git worktree and
submitted the fixed low-effort `BOOT` request. Its first public observation,
`thread/read(includeTurns=true)`, failed with Codex 0.155.1 error `-32601`:
`list_turns is not supported yet`. The harness did not retry. Because the error
path did not retain the returned turn ID in the report, terminal result and
usage are unmeasured; no lifecycle acceptance claim is made.

Cleanup remained exact: journaled `thread/archive` and `thread/delete` each
committed once for that new thread ID. The host and app-server exited, no tree
readers remained, and the disposable Fleet home/worktree was removed. The
sealed receipt is `docs/lanes/codex-native-bounded-live.json`, payload SHA-256
`18b7be13c05d968cdd3873c9f3f53842bed6fb27537ebce5b2800ff62fb3a8c7`.

The reviewed future path now avoids unsupported turn-history loading: it polls
Fleet's durable public notification evidence, restarts with
`thread/read(includeTurns=false)`, and proves one thread/two turns from committed
operation journals. Per the one-execution/no-retry rule, it was not run again.

## Evidence

- Deterministic acceptance: `PASS`, `22 passed`, no provider process.
- Pre-execution schema/host/live checks: `54 passed, 3 deselected`.
- Cleanup: archive and delete committed; no host/app-server process or
  disposable tree remains.
- Full-native acceptance remains blocked pending a separately authorized run
  of the corrected public-evidence path.
