# Proposal: one Telegram thread bound to the Codex Interface thread

**Status:** DESIGN AND TEST PLAN ONLY — **UNBUILT, NOT APPROVED FOR CUTOVER.**
This document changes no service, package, Telegram mapping, Codex process, or
credential. It was written from a read-only host audit on 2026-09-20 against
Codex CLI 0.155.1 and CCGram 4.10.3. Production work waits for supervisor
review, the destination choice in §2.4, and the ownership proof in §5.1.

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
non-content metadata provides no further safe discriminator.

**Required operator choice:** select exactly one fingerprint as the canonical
Interface destination, or identify which stale binding is to be retired. No
implementation may infer this from recency, topic title, chat id, or user id.
The unselected binding remains unchanged unless the operator separately asks
to retire it.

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

Desktop-origin user messages may be mirrored later only through a separately
reviewed `userMessage` rule. V1 does not mirror them; the existing Telegram
message already displays Telegram-origin input, and suppressing all
`userMessage` items prevents accidental instruction-classification errors.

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

The cutover is checkpoint-then-act at an idle turn boundary: flush CCGram
delivery state, checkpoint the Interface, stop only the embedded TUI cleanly,
start the pinned daemon, resume the same UUID through the remote TUI, prove the
one-writer invariant, then enable the selected topic binding. Rollback disables
the new binding first, drains no new input, stops the managed daemon
gracefully, restores config preimages, and resumes the same UUID in the
standalone TUI. It never rolls history back to the preimage timestamp.

## 6. Component boundaries

The implementation should keep these units independently testable:

| Unit | Responsibility |
|---|---|
| `CodexAppServerClient` | JSON-RPC framing, initialize, proxy lifecycle, request ids, reconnect, typed event decode |
| `InterfaceBinding` | exact full thread id + one selected Telegram destination; validation and private persistence |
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

After both gates are cleared and implementation is reviewed:

1. verify private preimages and a clean rollback rehearsal;
2. cut over the idle Interface and assert its full UUID and history hash are
   unchanged, with exactly one writer;
3. bind only the chosen fingerprinted destination;
4. send unique canaries from desktop and Telegram, including mid-turn steer,
   and prove one ordered user-visible result on both clients;
5. produce reasoning/tool/worker canaries and prove none reaches Telegram;
6. disconnect/reconnect CCGram, remote TUI, and the bridge one at a time;
7. prove delivery shows delivered while consumption stays unknown, then press
   acknowledgement and prove only consumption advances;
8. revoke the binding and prove the Interface continues locally with the same
   UUID and history.

No acceptance step uses the production topic until the scratch topology,
visibility, replay, secret, and preimage tests are green.

## 8. Review gates

Implementation may begin only after supervisor review resolves both:

1. **Destination:** `78f82ca14670` or `015bfb228aa1`.
2. **Ownership:** a measured pass of §5.1 proving that the current embedded
   Interface can be moved to the managed app-server with the same thread id,
   one writer, preserved history, and multi-client event delivery.

The implementation plan should then be written against the reviewed CCGram
source and the Ansible role that owns this host. This fleet proposal alone is
not a production patch.
