# GREEN — native live cleanup rereview

**Head:** `fa9d07cd0857a1b8df0f69aba771d0c1c54c2d27` against RED `016d7b579e230d26b6b5d9a445e10feabd9a5d92`.

**Verdict:** GREEN. The exact thread and stable archive/delete operation IDs are atomically persisted in an owner-only plan immediately after `thread/start`. That plan predates the stale-host wait and second-host startup. A missing host reconnects only for cleanup; reconnect failure, accepted/uncertain/prepared operations, response loss, or process references retain the journal, worktree, plan, and exact recovery command. Observed responses commit without replay; archive and delete must both be committed before removal. Recovery accepts one confined plan and issues only its exact-thread archive/delete operations; it cannot create, resume, enumerate, or turn a thread.

One corrected bounded run is safe under its existing explicit live gate. An ambiguous accepted operation deliberately remains BLOCKED for manual reconciliation.

**Checks:** Focused Py3.10 and Py3.12: `20 passed, 2 skipped` each. Independent owner-mode, uncertain-no-replay, and recovery-method-scope probes passed; py_compile and diff-check passed. No provider process or RPC ran.
