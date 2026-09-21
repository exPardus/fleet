# RED — Codex 0.155.1 zero-inference acceptance

**Source:** `9285dfe575335152d89d87a1404f3fcb88aa3308`

**Verdict:** RED.

**Blockers:**

1. Public initialize is not bound to the configured disposable `CODEX_HOME`. `_reviewed_initialize` accepts any absolute `codexHome`; its fake test deliberately supplies unrelated `/tmp/fake-codex-home`. The real harness never reads that initialize value. Exact disposable storage/home isolation therefore remains unproved.
2. The checked-in receipt is prose, not the bounded JSON report or its hash. Cleanup records no host/app-server process identities and declares removal from one immediate `root.exists()` check. Two `/tmp/fleet-codex-public-*` trees containing Codex coordination locks, timestamped during the pre-commit receipt window, still exist. Thus the claimed removed tree/no process leak is not independently established.

The recorded thread ID is canonical UUIDv7; host generations are distinct UUIDv4s. The one-start, same-ID read/resume, exact thread cwd, committed journal, forbidden-turn sequence, and foreign-home refusal logic are coherent. `thread/list` zero rows is truthfully BLOCKED; lifecycle recovery uses read/resume, not list.

Checks: focused six on Python 3.10 and 3.12 each yielded 5 passed, 1 gated skip. Diff-check passed; review launched no Codex/provider process.
