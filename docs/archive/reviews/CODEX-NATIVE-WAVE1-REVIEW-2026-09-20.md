# Native Codex Option A wave 1 adversarial review (2026-09-20)

**Verdict: RED.** Reviewed `01d03d36b3730df8ba20e3d8fada4410810256c7`
against `6895b4ad4029f1dde16095ffd4fe560a8b421d71`, covering commits
`0f03e74`, `784f210`, `0de6539`, `52637d7`, and `01d03d3`. This is a
partial worker-spawn wave, not a full native lifecycle. It must not be merged or
enabled until the HIGH findings and changed-tree gate regressions are fixed and
independently re-reviewed.

No live Codex thread, external Interface thread, production home, private Codex
state, or real `mcx` process was touched. Protocol checks used generated public
schema and local fake app-server processes only.

## HIGH findings

### H1. One authenticated but incomplete IPC connection can wedge or crash the host

`CodexHostClient.call()` applies its timeout only after
`multiprocessing.connection.Client()` completes connect plus HMAC authentication
(`bin/fleet_codex.py:563-570`). The host accepts and serves one connection at a
time, then immediately blocks in `recv_bytes()` with no poll/deadline
(`bin/fleet_codex_host.py:114-123,183-187`). `EOFError` from that receive is not
caught by the handler at `:256-258`, so a peer that closes after authenticating
can terminate the host. An unauthenticated/same-user peer can also occupy the
blocking authentication path before `_serve_connection` is reached.

Measured with a fake app-server: after an authenticated client connected and
sent no frame, a second `ensure(..., ready_timeout=0.7)` remained blocked after
2 seconds; it was still blocked after the first peer closed. The repro used only
`CodexHostClient.ensure`, read `host.json`/`host.key`, opened the advertised
`multiprocessing.connection.Client`, and withheld `send_bytes`. The lingering
fake host was killed after measurement.

Required fix: bound connect, authentication, receive, send, and response by one
operation deadline; isolate malformed/disconnected clients so they cannot end
the host; make ping/ready timeout real; add crash/wedge tests. A host must never
be replaced merely because it is busy, and a replacement must not create a
second app-server owner.

### H2. Fixed-path validation follows a symlinked home component

`_validate_fixed_paths()` validates only the final `state/codex` directory and
fixed children (`bin/fleet_codex.py:193-205`). It does not reject a symlinked
`<home>/state` ancestor. Repro:

```text
home/state -> outside
_validate_fixed_paths(home/state/codex)
=> ACCEPTED True 0o700
```

The call created `outside/codex`, violating exact-home confinement and H5's
no-symlink-path requirement. Validate every existing component without following
symlinks and create descendants relative to verified directory handles.

### H3. Runtime schema and host metadata are asserted, not verified

The checked 0.155.1 fixture is correct today: regenerating the public schema with
`codex app-server generate-json-schema` produced SHA-256
`f0402dc8ce8d278108f1e68e9d46ec7e59ddd9d153f5e70668d84d56f258dda3`, exactly
the manifest value. The runtime host only compares `initialize.serverInfo.version`
to `0.155.1` (`bin/fleet_codex_host.py:87-100`); it never generates or hashes the
installed schema. It then publishes the manifest digest as if measured. A
same-version schema drift therefore passes the runtime gate.

`CodexHostClient._existing()` also accepts any owner-writable endpoint,
transport, and generation strings once `home` and five field names match
(`bin/fleet_codex.py:505-520`). A local probe accepted generation
`not-a-uuid`, endpoint `/tmp/arbitrary.sock`, and transport `AF_UNIX` for a home
whose deterministic endpoint was elsewhere. Validate the exact derived endpoint,
transport, UUID generation, IPC protocol, Codex version, and schema digest before
connecting; ping must return and correlate the same contract values.

### H4. The body starts before effective model and permissions are checked

Native spawn validates UUIDv7 IDs and both returned cwd fields, but it does not
compare `thread_result.model`, `approvalPolicy`, `approvalsReviewer`, or the
effective sandbox policy with the requested model/mode. It records those values
at `bin/fleet.py:5125-5136` and immediately issues `turn/start` at `:5152-5172`.
A provider/config-requirements drift can therefore run the body under another
model or broader permissions. This violates the model tier and permission
contract even though the request fields themselves are spelled correctly.

Validate effective model/provider/approval/sandbox against the requested profile
before binding or starting a turn. Unknown or narrowed managed requirements may
refuse safely; any broadening must refuse.

### H5. Required repository gates regress on both supported interpreters

The changed tree reports **11 failed, 175 passed** on Python 3.10 and the same on
3.12 for the source/docs gate set below. Base `6895b4a` reports **186 passed** on
Python 3.10. Ten failures are stale self/retired-SID citations after the
302-addition/3-deletion `bin/fleet.py` change. The eleventh is docs currency:
commits `52637d7` and `01d03d3` modify `bin/*.py` without `docs/` or a
`Docs: n/a -- ...` trailer.

```bash
uv run --no-project --python 3.10 --with pytest python -m pytest -q \
  tests/test_fleet_sources.py tests/test_sid_collision.py \
  tests/test_self_citations.py tests/test_retired_sid_citations.py \
  tests/test_docs_currency.py tests/test_round7_defect_pins.py \
  tests/test_verb_effect_guard.py
```

The same command with `--python 3.12` gives the same changed-tree result.

## MEDIUM findings

### M1. Known pre-provider failures do not roll back their preclaim

`write_brief`, task-file creation, host startup/version rejection, the provider
request, and response validation share one broad exception handler
(`bin/fleet.py:5091-5114`). Every failure freezes the row as
`dead-suspected/uncertain`, including a local file write failure before an RPC is
prepared or sent. Roll back only the matching preclaim and local artifacts when
provider acceptance is provably impossible; keep the existing freeze for send/
response ambiguity.

### M2. Host-lock takeover is based only on wall-clock age

`_host_lock()` embeds a PID in its token, never verifies it, and unlinks every
lock older than 30 seconds (`bin/fleet_codex.py:208-230`). Default startup waits
10 seconds, which limits the normal exposure, but a slow filesystem, custom
timeout, paused starter, or clock jump can remove a live holder's lock and start
a second contender. Use holder/process proof plus generation/endpoint recheck;
wall-clock age alone cannot authorize takeover.

### M3. The direct no-fallthrough guard does not cover every mutation path

The Task 5 regression is good for `peek`, `result`, `send`, `interrupt`,
`respawn`, and `kill`: each calls `_require_mcx_codex_record` before any `mcx`
operation, and its test preserves the native row byte-for-byte. Status/wait also
avoid `_mcx_probe` for valid native rows. Legacy mcx defaults and targeted tests
remain green.

The route census is incomplete. `_wave_stop_landed_sessions()` branches only on
`_is_codex_record` and calls `_mcx_run` when an invalid mixed native row carries
an `mcx_id` (`bin/fleet.py:13355-13381`). Repro returned route `invalid` and then
one `_mcx_run` call. `resume-limited` similarly has no Codex route guard before
changing status and entering the Claude resume path. Route every substrate-aware
mutation through one exhaustive dispatcher; invalid or not-yet-supported native
states must refuse before writes or external calls.

### M4. Owner-only IPC is proven only on POSIX

POSIX state, key, metadata, lock, and socket checks correctly require current
UID, regular/socket type, and 0700/0600 modes. On Windows the ownership/mode
branches are skipped, while the named pipe and key file rely on inherited default
ACLs. The review found no code or test establishing that another local user
cannot read the key or connect. Add explicit Windows ACL creation/verification
and a negative cross-user test before claiming all-platform owner-only IPC.

## What survived review

- The generated public 0.155.1 schema digest and selected method/enum fixture
  match the installed CLI today.
- JSON-lines frames, stderr, and queued events have explicit bounds; response IDs
  and payload correlations fail closed.
- Operation intent is fsynced before accepted state, observed results replay
  within a generation, accepted/uncertain mutations never retry blindly, and a
  predecessor blocks a new mutation.
- Provider thread and turn IDs are accepted only from responses and validated as
  canonical UUIDv7. `session_id` remains null. Both public cwd fields must equal
  the canonical lane cwd, and conditional registry commits prevent a changed
  preclaim from receiving a turn.
- `fleet.lock` is not held over host creation, IPC, RPC, journal commit, or wait
  in the native spawn tests.
- Direct native verb stubs prevent the Task 5 incident's live mcx fallthrough;
  the legacy mcx adapter remains the default.

## Verification

The main focused command on Python 3.10 and 3.12:

```bash
uv run --no-project --python 3.10 --with pytest python -m pytest -q \
  tests/test_codex_schema_fixture.py tests/test_codex_protocol.py \
  tests/test_codex_host_ipc.py tests/test_codex_host_recovery.py \
  tests/test_codex_native_worker.py tests/test_codex_substrate.py \
  tests/test_index_compose.py tests/test_views_doctrine.py
```

Result on each interpreter: **224 passed, 2 skipped**. The 3.12 command substitutes
`--python 3.12`. `git diff --check 6895b4a..01d03d3` and `compileall` for all five
new/modified Python modules passed. The additional source/docs gate command and
base comparison are recorded under H5.

Builder disposition: continue on a fix branch, then request a fresh independent
review. Do not merge this review artifact as a claim that native Codex is ready;
it records why wave 1 is held.
