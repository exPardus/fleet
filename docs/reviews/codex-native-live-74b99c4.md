# RED — native bounded one-run review

**Head:** `74b99c4f124b4ee9b24e0a5c9430df0a705b0713`.

**Verdict:** RED. The JSON canonical seal matches `7d654f…a6100`. Its distinct archive/delete operation IDs target the reported provider thread, are committed, and report no residual process/tree. Source control flow makes a failed BOOT stop before WAKE, retry, success result, or usage.

**Blockers:** The receipt retains no acceptance tag, thread-start operation ID, BOOT operation/turn ID, durable event record/hash, public error code, or submitted-method ledger. After tree deletion, `reason="…BOOT turn ended as failed"` is the only failed-turn evidence, so exactly one tagged run and its durable event cannot be independently checked. The companion Markdown still names the prior thread, `list_turns` failure, and old `18b7…` hash, and says the corrected path was not rerun. The observed cause therefore remains provider/app-server opaque; no fixable public cause is exposed.

**Checks:** Py3.10 and Py3.12 focused suites: `20 passed, 2 skipped` each; independent seal/citation probe and diff-check passed. No provider process ran.
