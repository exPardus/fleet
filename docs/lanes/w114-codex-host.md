# w114-codex-host — host + IPC acceptance

DONE means: Host IPC hardening and response-loss recovery are accepted on both
supported floor interpreters without replaying an accepted provider turn.

Verdict: GREEN for this track. Native Codex remains opt-in; the broader native
default decision is outside this lane.

Head: `6ff0adb` (`fix(w114-codex-host): harden host recovery acceptance`).

## Items

- **Symlink state confinement — DONE.** `test_symlinked_state_directory_is_not_followed_or_chmodded`
  records the target mode before the call and verifies it is unchanged, so the
  assertion is independent of the process umask. The existing descriptor-
  relative `O_NOFOLLOW` checks remain unchanged.
- **Hostile-path/auth/transport matrix — DONE.** Named coverage remains green:
  `test_unsafe_fixed_state_refuses_without_starting_a_replacement` (hostile
  JSON/type/mode/symlink/oversized state),
  `test_transport_rejects_wrong_authentication_key` (wrong HMAC),
  `test_silent_and_disconnected_clients_cannot_wedge_or_crash_host` (silent
  peer/EOF), `test_host_rejects_oversized_and_non_json_ipc_frames` (bounded
  frames), `test_existing_host_metadata_must_match_the_exact_reviewed_contract`
  (stale/incorrect metadata), `test_live_stale_lock_is_never_stolen_and_dead_lock_is_recoverable`
  (stale lock ownership), and `test_two_concurrent_starters_share_one_host_and_one_app_server`
  (single winner). All are in `tests/test_codex_host_ipc.py`.
- **Lost provider response — DONE.** The fake app server accepts/logs a
  `turn/start` then exits before responding. The operation is journaled
  `uncertain`; replacement-host reconciliation preserves that state, returns an
  explicit reconcile-before-retry error across host generations, and emits no
  second provider request: `test_provider_acceptance_with_lost_response_is_uncertain_and_never_replayed`.
- **Docs — DONE.** Updated the owning integration spec and `PLAN-PROGRESS.md`
  with the generation-rollover/no-replay contract and measured result.

## Checks

All commands were run in this clone with temporary homes and the existing fake
app server; no real Codex host or Fleet home was started.

- `uv run --no-project --python 3.10 --with pytest python -m pytest -q tests/test_codex_*.py`
  — **244 passed, 2 skipped**.
- `uv run --no-project --python 3.12 --with pytest python -m pytest -q tests/test_codex_*.py`
  — **244 passed, 2 skipped**.
- Host/recovery targeted files: **97 passed** on each interpreter.

## Follow-ups

The interface log's native-supervisor send/release failures remain a
supervisor-layer issue (the host/client path now journals uncertainty and blocks
replay). Native worker verbs, Interface pairing, and default enablement remain
open per the status audit and are not expanded here.

Blockers: none for this lane.
