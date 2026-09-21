# RED — authenticated native lifecycle rereview

**Head:** `d7bd2fb4db5ffb70a5d9cb19596fcc7b15af4016`.

**Verdict:** RED for another run; the checked failed-run receipt is truthful. It seals one new tagged current-home thread after rate-limit preflight. `turn/start` returned, then the first `thread/read(includeTurns=true)` failed exactly `-32601 list_turns is not supported yet`; no result was retained, no body retried, and no existing thread was named. One journaled archive and one delete committed for that returned ID. PID/tree cleanup and both receipt hashes verify.

The corrected happy path properly polls durable events, restarts with `includeTurns=false`, counts committed body journals, and reads no private provider state. However, after stopping the first host it sets `client=None` before stale-wait/restart. If either step fails, `finally` skips archive/delete and can still remove the disposable Fleet journal/worktree. A cleanup RPC failure or uncertain response similarly loses its durable recovery record when the tree is removed. One corrected run is therefore unsafe until cleanup reconnects or preserves state on every unconfirmed path.

**Checks:** Py3.10/3.12 focused offline suites: `20 passed, 2 skipped` each; fake gate `22 passed`, provider=false; hashes, py_compile, diff-check pass.
