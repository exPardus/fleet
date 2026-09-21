# Native Codex evidence review — e5d1610

DONE means: exact-head evidence, focused tests, blocker, and next action are recorded.

**Verdict: RED.** Reviewed `e5d161014377d94d7cc1754672b5f63f7a4ae66b` atop `6a07e84fef56de3176a82619e8c0acf54c17f6a5`.

The owner-only, canonical-home evidence store rejects unsafe UUID/path/type/mode/owner/symlink state and survives store/host restart. Claim-bound persistence rechecks incarnation, thread, turn, and host generation under lock. Existing restart tests show no duplicate resume/turn; launch guards and fake host tests show no real provider process. Interface registration refuses all three explicit homes, and implicit-home fallback, before provider access or state mutation because the public protocol supplies no caller credential.

**Blocker:** a completed `thread/read` result plus durable turn status and usage, but no durable `item/completed` result, still returns success and persists the live-read text. `_codex_result_evidence` compares item fields only when both exist; `_cmd_result_codex` also accepts absent `result_truncated`. Repro expected refusal but got rc 0 and `live-only result`. Require durable result text, item ID, and explicit false truncation before persistence/output.

Tests: Python 3.10 **29 passed**; Python 3.12 **29 passed**; adversarial probe **1 failed as expected**; `git diff --check` clean.
