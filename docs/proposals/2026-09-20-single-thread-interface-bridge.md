# Proposal: one Telegram thread bound to the Codex Interface thread

**Status:** DESIGN AND TEST PLAN — **UNBUILT, NOT APPROVED FOR PRODUCTION
CUTOVER.** Root has authorized independent source implementation and protocol
scratch work against fake Telegram transport, a disposable Codex home, and
disposable threads. That work does not depend on choosing a production topic.
This document changes no service, package, Telegram mapping, Codex process, or
credential. It was written from a read-only host audit on 2026-09-20 against
Codex CLI 0.155.1 and CCGram 4.10.3. Production binding and cutover still wait
for §2.4's attended destination selection and §5.1's ownership proof.

**Purpose:** let one existing Telegram topic be another client of the exact
long-lived Codex Interface conversation. The tmux/cmux window remains a local
presentation client. It is never the bridge identity or message source.

**Safety boundary:** only user-visible messages belonging to the selected
Interface thread may cross the bridge. Hidden reasoning, system/developer/hook
instructions, plans, raw tool calls or results, command output, patches, MCP
payloads, subagent/worker traffic, credentials, and unknown event types never
cross it. The filter fails closed.

## 1. Decision

Extend the **existing CCGram process** with a typed target whose durable
identity is `codex-thread-v1:<thread UUID>`. That process already owns Telegram
long polling, authentication, topic routing, rate limiting, splitting, and its
at-least-once delivery queue. A second Telegram poller would race the first one
and is rejected.

The new target talks to the supported Codex app-server protocol through the
installed `codex app-server proxy` command and the managed daemon's exact Unix
socket. The Interface TUI must also connect to that daemon and resume the same
thread UUID. CCGram must not read the TUI screen or the rollout JSONL for this
target, and it must not send tmux keystrokes.

The bridge consumes only typed app-server items. It resumes/subscribes to one
exact thread, pages persisted items through `thread/items/list`, sends new
operator input with `turn/start` or `turn/steer`, and records delivery state in
a separate 0600 bridge store. It does not make fleet's registry or tmux ids a
second source of conversation identity.

This requires a CCGram source change and an Ansible deployment change; editing
the installed site-package or the host-managed `.env`/unit in place is not an
acceptable implementation.

## 2. Read-only audit

No command in this audit contacted Telegram, sent terminal input, started or
stopped an app-server daemon, or read message bodies. Raw Telegram identifiers
and secrets are deliberately absent from this file.

### 2.1 Live presentation topology

- `codex --version` reports `codex-cli 0.155.1`.
- `ccgram --version` reports `ccgram, version 4.10.3`.
- `cmux` is not on `PATH`; its installed wrapper is
  `~/.cmux/bin/cmux`. The live Codex process carries
  `CMUX_REMOTE_TMUX_MIRROR`, `CMUX_WORKSPACE_ID`, and `CMUX_TAB_ID` environment
  keys. Their values were not recorded.
- The only live tmux session is `0`. Its Interface presentation is window
  `@1`, pane `%1`, named `fleet`.
- The host-managed CCGram environment says `TMUX_SESSION_NAME=work` and
  `CCGRAM_MULTIPLEXER=tmux`. There is no live `work` session. The persisted
  fleet topic bindings point to retired window `@3`.

Therefore the present CCGram mapping neither identifies nor reaches the live
Interface. Repointing it to `0:@1` would restore a window mirror, but would not
meet this proposal's identity or visibility contract.

Reproduction, with no content or credentials printed:

```sh
codex --version
ccgram --version
tmux list-windows -a -F 'session=#{session_name} window_id=#{window_id} name=#{window_name}'
tmux list-panes -a -F 'session=#{session_name} window_id=#{window_id} pane_id=#{pane_id} cmd=#{pane_current_command}'
sed -n 's/^\(TMUX_SESSION_NAME\|CCGRAM_MULTIPLEXER\)=/\1=/p' ~/.ccgram/.env
```

### 2.2 Current CCGram Codex path

CCGram 4.10.3 describes its Codex provider as tmux based. It discovers
`~/.codex/sessions/**/rollout-*.jsonl`, tails byte offsets, and parses both
visible messages and function-call/function-call-output records. Its formatter
has explicit tool-use and tool-result paths. Its tmux backend captures panes
and sends keys.

CCGram's delivery queue is useful and should be retained: it settles explicit
delivery receipts, commits only the settled prefix below the first failed or
pending receipt, and replays after a crash. Its persisted state uses atomic
replace. Those transport semantics do not make rollout scraping or tmux
capture a safe message source.

Relevant installed sources:

- `ccgram/providers/codex.py`
- `ccgram/providers/_jsonl.py`
- `ccgram/multiplexer/tmux.py`
- `ccgram/delivery_contract.py`
- `ccgram/handlers/messaging_pipeline/message_queue.py`

### 2.3 Supported Codex surface

The installed CLI proves these public transports and commands:

- `codex app-server --listen` accepts `stdio://`, `unix://`,
  `unix://PATH`, and WebSocket addresses.
- `codex app-server proxy --sock <path>` proxies stdio to a running daemon.
- `codex --remote <addr>` and `codex resume --remote <addr> <session-id>`
  connect a TUI to an app-server endpoint.
- `codex app-server daemon start` is the installed daemon lifecycle command.
- No daemon is running now: `codex app-server daemon version` fails because
  the control socket does not exist.

`codex app-server generate-ts --out <temporary-dir>` and
`generate-json-schema` on 0.155.1 expose, without the experimental-schema flag:

- `initialize` followed by `initialized`;
- `thread/list`, `thread/read`, `thread/resume`,
  `thread/items/list`, and `thread/unsubscribe`;
- `turn/start`, `turn/steer`, and `turn/interrupt`;
- `thread/started`, `thread/status/changed`, `turn/started`,
  `item/started`, `item/completed`, and `turn/completed` notifications.

`Thread.id` is the durable thread UUID; `sessionId` groups a thread tree;
`parentThreadId` identifies subagents. `ThreadItem` is a closed tagged union.
Its `agentMessage` carries `text` and a `phase` of `commentary`,
`final_answer`, or null. The same union also names reasoning, plans, hook
prompts, commands, file changes, MCP/dynamic/function results, and
collaboration/subagent activity, which makes an explicit allowlist possible.

The current Interface rollout was inspected for **metadata only**. It contains
57 assistant message records tagged `commentary` and one tagged
`final_answer`; it has no assistant message with a null phase. It also contains
43 separate `agent_message` records and hundreds of reasoning/tool records.
That is direct evidence that filtering by “text-looking record” would leak
non-Interface traffic, while `message + assistant + phase` is viable on this
installed build.

Primary protocol references:

- <https://github.com/openai/codex/blob/main/codex-rs/app-server-protocol/src/protocol/v2/thread.rs>
- <https://github.com/openai/codex/blob/main/codex-rs/app-server-daemon/README.md>

The daemon README calls its lifecycle experimental. The implementation must
pin and re-run the contract suite on every Codex upgrade.

### 2.4 Destination and source identity

The likely Interface source is the active top-level Codex thread whose local
audit fingerprint is `d2519d26573a`. A runtime binding must contain the full
UUID in a 0600 file, but the UUID is intentionally not committed here.

There is no unambiguous Telegram destination. Two distinct private-chat topics
are persisted against retired fleet window `@3`. Their salted audit
fingerprints are:

- `78f82ca14670`
- `015bfb228aa1`

Both are private topics whose users are in the current allowlist. The local
non-content metadata provides no further safe discriminator: persisted state
has raw chat/topic keys, the shared retired window label, per-window offsets,
and window activity; it has no trustworthy account label, topic title, or
topic-specific last-bound event. The fingerprints are useful for audit
comparison but are not recognizable enough to ask a human to choose between
them.

Production destination selection therefore uses an **attended, user-triggered
binding code**, not either fingerprint:

1. A local `interface-bind-code` action generates a random, single-use,
   128-bit-or-stronger code. Only its keyed digest, expiry, intended Interface
   thread, and unused state are stored in the 0600 bridge store. The plaintext
   is shown once in the local Interface and is never logged.
2. Within ten minutes, the operator sends `/bind-interface <code>` from the
   intended existing topic. CCGram intercepts this before legacy window
   routing. It accepts only a new text message from an allowlisted human in a
   private topic; forwards, edits, channel posts, bots, and replays fail closed.
3. Successful redemption atomically records the raw chat/topic ids in the
   private binding store, marks the code spent, and shows a confirmation using
   Telegram's current nonsecret chat/topic labels where available. Those
   labels are display data only and never decide identity.

This operator action is the destination choice. No implementation may infer a
destination from recency, title, numeric id, the audit fingerprints, or the
retired window mapping. Generating and redeeming a binding code is a production
binding step; source work and the scratch topology proof do not require it and
must use a fake destination. No code has been generated or sent during this
design pass.

## 3. Options considered

### A. Add a direct Codex-thread target to CCGram — recommended

CCGram remains the sole Telegram polling owner and keeps its authorization and
delivery machinery. A new target adapter replaces the existing target's
window id with an exact Codex thread id and consumes app-server events. This is
the smallest design that preserves the current bot and other topics while
meeting direct identity and message filtering.

Cost: CCGram has no installed plugin seam for this target. The change belongs
in a reviewed CCGram source tree, then in the Ansible package pin/config that
owns this host.

### B. A separate single-topic Telegram bridge — rejected

A second process using the same bot would compete for Bot API updates. Giving
it a second bot would violate the standing single-notification-path decision
and split operator history/config. Replacing CCGram wholesale would disturb
unrelated topics and duplicate mature queue/rate-limit behavior.

### C. tmux screen or Codex rollout scraping — rejected

Screen capture has presentation identity (`session/window/pane`), not
conversation identity. ANSI redraws, truncation, spinners, and window reuse
provide no durable item ids or safe replay boundary. The TUI visibly renders
tool activity, so a screen allowlist cannot guarantee that hidden/raw material
stays out.

Raw rollout JSONL has better ids but is still a private storage format. The
installed CCGram parser deliberately formats tool calls and results, and raw
files do not supply a supported live subscription/ownership contract. Reading
them also couples the bridge to on-disk paths that app-server marks unstable.

## 4. Message contract

### 4.1 Exact identity checks

Every inbound RPC response and notification must match the configured full
`threadId`. A matching cwd, title, session tree, parent id, tmux pane, process,
or rollout path is insufficient. Events for child/subagent threads are dropped
even when their `sessionId` matches.

At connection time the bridge performs `initialize`, sends `initialized`,
reads the configured thread metadata, and resumes/subscribes with no model,
cwd, instruction, approval, sandbox, or personality overrides. It requests
`excludeTurns: true` and hydrates through paginated item APIs. Any server
version/schema mismatch, changed full thread id, fork, or second candidate is a
hard stop with a local alert.

### 4.2 Egress allowlist

Only `item/completed` is a live-delivery source. Deltas and `item/started` are
ignored, so Telegram never receives a partial message that later changes.

An item is eligible only when all of these checks pass:

1. envelope `threadId` equals the configured Interface thread;
2. item type is `agentMessage`;
3. phase is exactly `commentary` or `final_answer`;
4. text is nonempty valid Unicode within configured size bounds;
5. `(threadId, turnId, item.id)` is new or is a byte-identical replay;
6. the secret scanner accepts the final rendered text.

Null/unknown phases fail closed. Every other `ThreadItem` type fails closed,
including `userMessage`, `hookPrompt`, `plan`, `reasoning`,
`functionCallOutput`, `commandExecution`, `fileChange`, `mcpToolCall`,
`dynamicToolCall`, `collabAgentToolCall`, and `subAgentActivity`.
`rawResponseItem/completed`, `rawResponse/completed`, all tool-output deltas,
reasoning deltas, and all server requests are never rendered.

V1 does not mirror any `userMessage` item. On the installed 0.155.1 schema that
item has only `id`, nullable `clientId`, and `content`; it has no typed,
authenticated origin distinguishing a human at the desktop TUI from an
injected, hook, system/developer, tool-generated, or replayed input. The
persisted user-response metadata inspected without content likewise exposes
no origin field. A `clientId` string, timing, pane focus, content prefix, or
rollout role is not authentication and must not be used as a heuristic.

A later native desktop-user projection is allowed only after a supported
app-server contract proves all of the following in schema and integration
tests:

- the item carries a typed origin for an interactive human submission;
- that origin is bound by app-server to the authenticated TUI connection and
  is not caller-spoofable message metadata;
- hook/injected/system/developer/tool inputs carry a different origin or item
  type and negative canaries prove they cannot enter the allowed arm;
- only text `UserInput` is rendered; skill, mention, image, audio, local-path,
  and unknown content variants remain excluded;
- Telegram-origin client ids are recognized from the bridge ledger and are
  suppressed rather than echoed.

Until those conditions are measured, Telegram shows Telegram-origin prompts
in its own history and shows only Interface `agentMessage` output from Codex.
Desktop-origin prompts remain visible only in the desktop Interface. This is a
deliberate visibility limitation, not a reason to weaken the input filter.

The secret scanner runs after Markdown escaping and before queue insertion. It
denies known credential formats, PEM/private-key blocks, bearer headers,
configured secret values available to the service, and high-confidence
entropy patterns. On a match it sends one fixed redaction notice containing no
captured bytes and records only a keyed content hash and rule id. Logs and
state never store message plaintext.

### 4.3 Ingress allowlist

Only a new text message from the already authorized operator in the selected
chat/topic is accepted. Edited messages, forwards from another author,
channel posts, media, bot messages, callbacks other than bridge-owned controls,
and every other topic are ignored and audit-counted without content.

The bridge computes a stable HMAC over `(chat, topic, Telegram update,
Telegram message)` using a 0600 local bridge key. That opaque value becomes
`clientUserMessageId` and the ingress dedupe key; raw Telegram ids are not
written into the Codex conversation.

- If the Interface is idle, submit `turn/start` with text input and no runtime
  setting overrides.
- If it has an active ordinary turn, submit `turn/steer` with the observed
  `expectedTurnId`.
- If steering is refused or the active turn changes, retain the input in the
  durable ingress queue and ask the operator whether to retry as the next
  turn. Never silently convert a refused steer into a new turn.

The Telegram delivery acknowledgement for the inbound message means only
“durably accepted by the bridge.” An app-server response proves submission;
the matching completed `userMessage` item proves Codex accepted it. Those are
distinct state transitions.

### 4.4 Ordering, dedupe, and reconnect

The durable unit is a completed source item, not a chunk or terminal line.
Source order comes from ascending `thread/items/list` pages and live event
arrival after the subscription boundary. The bridge stores:

- selected full thread id and destination;
- last contiguous source anchor `(turnId, itemId)`;
- a bounded recent item-id → keyed-content-hash ledger;
- per-item Telegram part count and delivery state;
- ingress HMAC id and accepted/submitted/observed state;
- connection epoch, Codex/app-server version, and schema hash.

On reconnect it first subscribes/resumes, then pages backward until it finds
the durable anchor, reverses the suffix, and feeds it through the same
projector and queue as live events. A repeated id with the same hash is a
dedupe hit. The same id with a different hash, a missing anchor, pagination
loop, or gap stops delivery and requires operator reconciliation. It never
jumps to “latest.” Events received during backfill are buffered and deduped
after the history suffix, closing the read/subscribe race.

Telegram messages larger than its limit are split deterministically. The
dedupe key is `(source item id, renderer version, part ordinal)`. Telegram has
no idempotency key, so a crash after Telegram accepted a part but before local
commit can duplicate that part. The contract is **at least once**, with an
explicit duplicate marker on replay; it never claims exactly once.

### 4.5 Provenance, delivery, and consumption

Every Telegram rendering has transport chrome identifying `Interface`, the
phase (`commentary` or `final`), and a bridge sequence number. Full thread,
turn, item, chat, topic, and Telegram message ids remain in the 0600 audit
store and do not appear in message text.

The state machine separates:

1. **accepted** — item passed identity/visibility/secret checks;
2. **queued** — all deterministic Telegram parts are accepted by CCGram's
   in-memory delivery queue; the source item and durable ledger are sufficient
   to reconstruct them after restart without persisting plaintext;
3. **delivered** — Telegram returned success and message id for every part;
4. **consumed** — the operator explicitly acknowledged a bridge sequence.

Telegram Bot API send success is delivery, not proof that a human read it.
V1 therefore records consumption as `unknown` unless the authorized operator
presses a bridge-owned `Acknowledge through #N` button. That callback advances
a cumulative consumption watermark and is never inserted into the Codex
thread. A later user message, online status, typing, or time elapsed does not
prove consumption.

## 5. Ownership and cutover

### 5.1 Hard acceptance gap: the current Interface is embedded

The live TUI was started as standalone `codex --yolo`. No managed app-server
daemon/control socket exists. Although installed help proves `--remote`,
daemon, proxy, Unix transport, and resume commands, it does **not** prove that
a second app-server process can subscribe to this already-running embedded
TUI's events. Starting another server and resuming the same UUID might contend
for the rollout writer, create a second owner, or merely load persisted
history without joining the live event stream.

That gap blocks production. A scratch-thread test must prove the complete
topology before touching the Interface:

1. create a disposable thread under an embedded TUI;
2. end it cleanly at idle and record its full UUID/history hash;
3. start the pinned managed daemon and resume that exact UUID from a TUI using
   the installed `--remote` Unix path;
4. connect a second read/client connection through `app-server proxy`;
5. prove one thread id, one writer lock, no fork, both clients receive the same
   completed visible item, and an input from each client lands once in order;
6. disconnect/reconnect each client during idle and active turns and prove no
   replacement thread or duplicate turn;
7. stop the daemon gracefully and prove the original history remains resumable.

Only after that passes may an attended, idle Interface cutover be proposed.
If same-id rehosting is unsupported, this design stops. It does not substitute
rollout scraping or silently create a new Interface conversation.

### 5.2 Preimages and rollback

Before any implementation mutates runtime state, create a timestamped 0700
backup directory outside git. Copy each file preserving bytes, mode, owner,
and mtime, then write a manifest of path, mode, size, and SHA-256:

- `~/.ccgram/.env`, `state.json`, `session_map.json`, and monitor state;
- the deployed CCGram systemd unit and every drop-in;
- `~/.codex/config.toml` and any daemon settings that already exist;
- the Ansible source files that own CCGram package version, environment, and
  unit rendering.

Credential-bearing preimages remain 0600. No command, test log, commit, or
message prints their values. Record the selected Interface thread's full UUID,
rollout path, size/hash, thread metadata, and writer-lock owner in the private
manifest. Do not copy or rewrite the rollout itself; Codex remains its owner.

The cutover is checkpoint-then-act at an idle turn boundary. First settle the
selected topic's existing CCGram delivery queue. In one locked binding
transaction, preserve every legacy entry as a dormant preimage, disable every
topic route whose source is the retired Interface mirror `@3`, and assert that
the selected destination has zero active producers. This includes both
currently duplicated `@3` topic bindings: the code-redemption destination will
become the one direct stream; the other historical binding becomes disabled,
not deleted. Window reconciliation, transcript polling, pane capture, and
tmux-key ingress must all treat these disabled routes as ineligible so a later
tmux/session refresh cannot resurrect them.

Then checkpoint the Interface, stop only the embedded TUI cleanly, start the
pinned daemon, resume the same UUID through the remote TUI, and prove the
one-writer invariant. Enable the direct subscription only after a second
assertion that the destination has exactly one producer and that producer is
the configured full Codex thread id. cmux/tmux may continue presenting the
remote TUI locally, but CCGram never reads or writes that presentation for the
bound topic. No worker, subagent, other Codex thread, or window event can share
the destination.

No cutover step deletes a Telegram topic, CCGram history, offsets, a tmux
window/session, a Codex rollout, or the legacy binding record. The private
binding store records why and when each old route was disabled and points to
its preimage manifest. This preserves history/configuration without leaving a
second producer that can continue worker/window spam.

Rollback disables direct ingress first, unsubscribes the direct event source,
and settles or marks indeterminate every in-flight delivery before stopping the
managed daemon gracefully. It restores Codex and service configuration
preimages and resumes the same UUID in the standalone TUI. Legacy `@3` routes
remain muted by default: restoring bytes is not permission to restart a stale
mirror. Re-enabling one requires a separate attended check that its target is
live, is the intended Interface, and is the only producer for that destination.
Rollback never deletes history, enables both legacy duplicates, or rolls
conversation history back to the preimage timestamp.

## 6. Component boundaries

The implementation should keep these units independently testable:

| Unit | Responsibility |
|---|---|
| `CodexAppServerClient` | JSON-RPC framing, initialize, proxy lifecycle, request ids, reconnect, typed event decode |
| `InterfaceBinding` | exact full thread id + one selected Telegram destination; validation and private persistence |
| `BindingCode` | single-use attended destination selection; digest/expiry/replay checks and atomic redemption |
| `LegacyRouteQuiescer` | preserve and disable retired mirror routes; enforce one active producer per destination |
| `VisibleItemProjector` | closed allowlist, phase check, secret filter, deterministic Telegram rendering |
| `BridgeLedger` | atomic ingress/source/delivery/consumption state and replay anchors |
| `InterfaceIngress` | Telegram auth/topic check, HMAC dedupe, start/steer state machine |
| existing CCGram queue | rate limit, deterministic split tasks, Telegram send retries and delivery receipts |

The app-server client treats malformed JSON-RPC, unknown union tags, unknown
phases, duplicate response ids, unsolicited server requests, and version/schema
drift as protocol failures. A protocol failure pauses this one binding; it does
not stop other CCGram topics or answer a server request with guessed data.

## 7. Test plan

### 7.1 Pure contract tests

- Generate fixtures from the installed 0.155.1 schema and pin its hash.
- Accept only exact-thread completed `agentMessage` items with the two allowed
  phases. Table-test every other current `ThreadItem` variant, null phase,
  unknown phase/type, wrong thread, and child thread as a drop.
- Feed realistic reasoning, developer/hook prompts, commands, patches, tool
  outputs, MCP payloads, and worker messages containing canary strings; assert
  no canary reaches renderer, queue, log, or state.
- Feed `userMessage` fixtures representing desktop text, Telegram text,
  developer/system injection, hook injection, tool-produced input, skills,
  mentions, media, and local paths; under the 0.155.1 schema all must remain
  excluded. A future typed-origin arm must turn green only for authenticated
  desktop-human text while every negative canary stays red.
- Test known secret formats, exact configured-secret rejection, high-entropy
  rejection, Unicode, Markdown escaping, empty text, and size limits.
- Prove logs/state contain only hashes and ids, never fixture plaintext.

### 7.2 Ordering and recovery tests

- Duplicate live notification; history/live overlap; out-of-order live buffer;
  same id/same hash; same id/different hash; missing anchor; pagination loop;
  daemon restart; bridge restart at every ledger transition.
- Split a multi-part message, fail each Telegram part in turn, restart before
  and after remote success, and verify settled-prefix behavior plus honest
  duplicate marking.
- Deliver commentary followed by final, then reconnect between them; preserve
  source order and phase provenance.
- Start with a large history and prove backfill is bounded by the stored
  anchor, not a full `thread/resume` payload.

### 7.3 Ingress tests

- Generate two binding codes and exercise expiry, wrong code, reuse,
  concurrent redemption, edited/forwarded/bot/wrong-user/wrong-chat update,
  and crash between destination write and spent marking. Exactly one
  authorized private topic can win; no plaintext code or numeric Telegram id
  enters logs, Codex history, or test output.
- Seed two legacy bindings for one retired mirror, redeem the code in one, and
  assert both legacy producers become dormant while exactly one direct
  producer becomes eligible. Restart reconciliation must not revive a dormant
  pane/transcript route. Rollback mutes direct and legacy routes until an
  attended explicit restore; it never deletes binding history.
- Duplicate update/message ids map to one HMAC client id and one Codex item.
- Wrong chat, wrong topic, wrong user, edited/forwarded/channel/bot/media updates
  cause no RPC and no reply.
- Idle starts a turn; active matching turn steers; stale `expectedTurnId`
  retains the prompt and reports indeterminate/refused without reclassifying
  it as a new turn.
- Crash after durable acceptance, after RPC write, before response, and after
  matching `userMessage`; reconcile without sending a second prompt unless
  the operator explicitly chooses retry.
- Acknowledge callbacks advance consumption cumulatively only for the selected
  authorized destination; send success alone leaves it unknown.

### 7.4 App-server integration tests

Use a temporary Codex home and a fake Telegram transport first. Verify
initialize ordering, proxy EOF/restart, response correlation, notification
buffering, `thread/items/list` pagination, and no config overrides on resume or
turn start. Then run the scratch topology proof in §5.1 with the installed
binary and no production thread.

Pin tests must run again whenever `codex --version` or the generated schema
hash changes. A changed union or phase contract disables the binding until its
allowlist is reviewed.

### 7.5 Attended acceptance

After the production gates are cleared and implementation is reviewed:

1. verify private preimages and a clean rollback rehearsal;
2. generate a local one-time binding code and redeem it from the intended
   topic; prove the selected destination is recognizable there without
   exposing numeric ids;
3. prove both retired `@3` bindings are preserved but dormant and the selected
   destination has zero active producers before rehosting;
4. cut over the idle Interface and assert its full UUID and history hash are
   unchanged, with exactly one writer; then enable the direct route and prove
   the selected destination has exactly one producer;
5. send unique canaries from desktop and Telegram, including mid-turn steer,
   and prove one ordered user-visible result on both clients;
6. produce reasoning/tool/worker/injected-user canaries and prove none reaches
   Telegram; verify desktop prompts remain desktop-only unless the typed-origin
   gate has separately passed;
7. disconnect/reconnect CCGram, remote TUI, and the bridge one at a time;
8. prove delivery shows delivered while consumption stays unknown, then press
   acknowledgement and prove only consumption advances;
9. revoke the binding and prove the Interface continues locally with the same
   UUID and history.

No acceptance step uses the production topic until the scratch topology,
visibility, replay, secret, and preimage tests are green.

## 8. Review gates

Root has authorized source implementation and protocol scratch work now. That
work uses fake Telegram transport, a temporary Codex home, disposable threads,
and no production destination. The two audit fingerprints are test evidence,
not a gate and not a human choice surface.

Production has two later gates, in this order:

1. **Ownership:** a measured pass of §5.1 proving that an embedded disposable
   thread can move to the managed app-server with the same thread id, one
   writer, preserved history, and multi-client event delivery. Passing the
   disposable proof permits an attended Interface cutover proposal; it does
   not itself rehost the active root Interface.
2. **Destination binding:** after reviewed code is deployed but disabled, the
   operator generates and redeems §2.4's one-time code from the intended
   existing topic. Redemption is the exact destination choice and atomically
   quiesces both retired mirror routes. No fingerprint selection is requested.

The current schema's lack of trustworthy `userMessage` origin is a feature
limit, not a blocker for assistant output or Telegram ingress. Desktop-user
projection remains disabled until §4.2's independent typed-origin gate passes.

No active root rehost, production cutover, Telegram message, binding code, or
external action is authorized by this document. Source work should be planned
against the reviewed CCGram source and the Ansible role that owns this host;
the production gates remain attended and separately reviewable.
