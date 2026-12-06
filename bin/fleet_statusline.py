#!/usr/bin/env python3
"""claude-fleet statusline (docs/specs/terminal-surface.md §4.3).

Renders one line under the operator's input box in Claude Code -- or, for a
registered interface session on a multi-fleet machine, one compact row per
home it governs (w106; see "interface mode" below). Installed
into ~/.claude/settings.json by `fleet init --statusline` -- a plugin cannot
ship a statusLine (plugin settings.json accepts only `agent` and
`subagentStatusLine`).

Contract, all four points load-bearing:
  * imports fleet.status_snapshot() rather than shelling out, so registry
    schema knowledge lives in exactly one module (invariant 9);
  * no lock, no PID probe, no subprocess, no write (D1);
  * never asserts liveness it did not probe for -- a stale bucket carries a
    greyed age suffix (D2);
  * exits 0 on every path, printing nothing on error. This is the statusline
    analogue of invariant 2 (exit-0 hooks): a traceback here would render
    under the input box on every refresh.

WHICH home it reads is answered by `resolve_blob_home()` below (multi-fleet
slice d): the session id Claude Code puts in the stdin blob is run through
`fleet.resolve_home()`, so a machine with two fleets renders each session's OWN
fleet. A machine with one home short-circuits before the lookup and is
byte-identical to the pre-slice statusline. None of the four points above move:
the resolution takes no lock, probes nothing, writes nothing, and its failure
mode is the default home rather than a blank line.

WHICH home it read is answered by the NAMEPLATE (G-K5 item 1, operator ruling
2026-09-10): on a machine that runs more than one fleet the row opens
`[fleet:9c3a]` rather than `[fleet]`, where the tag is `fleet.home_tag()` of the
home `status_snapshot()` actually read. Resolution alone was not the whole of
the ruling -- two homes already produced two different COUNTS, and an operator
with two windows could see that the numbers differed and not which fleet either
row belonged to. The tag costs a single-home machine nothing: no homes list
means `HOME_SINGLE` means no tag means the row this file rendered before the
field existed, byte for byte. See `nameplate` and `rendered_home_tag`.
"""
import copy
import json
import os
import subprocess
import sys
from pathlib import Path

# THE IMPORT-TIME CONFLATION, SPLIT (multi-fleet slice 0, docs/specs/
# multi-fleet.md "Slice 0"). This used to read `$FLEET_HOME` and insert
# `$FLEET_HOME/bin` on sys.path -- using the DATA plane to locate the CODE
# plane. Point FLEET_HOME at a data-only home and that insert names a directory
# with no `fleet.py` in it; the import survived only because a script's own
# directory is already sys.path[0], i.e. by an accident this file did not state
# and an `import fleet_statusline` (not a run) does not get.
#
# The install is where THIS FILE is, always, and cannot be moved by an env var.
# The home is fleet.py's business: it re-reads $FLEET_HOME itself, so nothing
# here needs to know about it.
_INSTALL_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_INSTALL_ROOT / "bin"))

import fleet  # noqa: E402

PREFIX = "[fleet]"
STALE_AFTER_SECONDS = 300
#: An `idle` / `dead-suspected` row whose last activity is older than this is
#: not advertised on any statusline row: days-old husks are history, not state,
#: and `fleet status` still lists them.
HIDE_STALE_ROW_SECONDS = 24 * 3600
_HIDE_WHEN_OLD = ("idle", "dead-suspected")


def nameplate(tag=None) -> str:
    """The row's owner token: `[fleet]`, or `[fleet:9c3a]` on a machine that
    runs more than one fleet (G-K5 item 1, operator ruling 2026-09-10 --
    *"fleet statusbar must be different per fleet home"*).

    THE TAG GOES INSIDE THE NAMEPLATE, NOT BESIDE IT. The nameplate is the
    token that says *"the next words are fleet's"* -- `_safe` strips brackets
    out of every foreign string for exactly that reason -- and the operator's
    eye lands on it before it reads a word. A separate field would be one more
    thing to find on a line that is already dense, and would read as fleet
    reporting a fact ABOUT a home rather than as fleet-over-here reporting.

    `PREFIX` IS SLICED RATHER THAN RETYPED. `f"[fleet:{tag}]"` would be a
    second literal spelling of the nameplate, and this file already treats that
    as a defect class (`test_the_terminus_text_is_not_a_retyped_literal`): the
    two spellings drift and the surface ends up with two nameplates.
    `test_the_untagged_nameplate_is_the_prefix_itself` is the pin.

    NO TAG IS THE SINGLE-HOME ANSWER, AND IT IS ALSO EVERY ERROR'S ANSWER. A
    machine with one fleet renders the byte-identical row it rendered before
    this field existed; so does a resolution that failed. See
    `rendered_home_tag`."""
    if not tag:
        return PREFIX
    return f"{PREFIX[:-1]}:{tag}{PREFIX[-1]}"

# The rendered line is PURE ASCII by construction -- no glyphs, no box drawing.
# A Windows console defaults to cp1252 and cannot encode the block/geometric
# glyphs an earlier design used; print() then raised UnicodeEncodeError, the
# exit-0 guard swallowed it, and the operator got a permanently BLANK
# statusline with no way to tell why. A fallback renderer only papered over
# that: colour and word are already the whole signal, so the glyphs bought
# nothing but width and a failure mode. `test_the_rendered_line_is_pure_ascii`
# is the invariant.
_RESET = "\x1b[0m"
_BOLD = "\x1b[1m"
# Grey is RESERVED for inert words -- `no live workers` and an interface bar's
# `frozen` row (the `+N dead` tail that used to own it is gone, w106). Nothing
# live may use it: the moment a live field is grey, "greyed out" stops meaning
# "inert" and the operator has to read the words to find out what is going on.
_GREY = "\x1b[90m"
_NAME = "\x1b[1;94m"       # bold bright blue -- the fleet nameplate
_AGE = "\x1b[33m"          # yellow: a clock, distinct from every status hue
# The command tier (three-tier §3). Bold bright white: the line's first field
# after the nameplate, and the one whose absence is itself the news.
_SUP = "\x1b[1;97m"
# Reserved for the one condition three-tier exists to prevent: more than one
# live supervisor-shaped body. Bold red, distinct from `over_budget`'s plain
# bright red, because this is not a spend state -- it is a command state.
_ALARM = "\x1b[1;91m"
# Distinct hue per status, bright variants so they separate on a dark terminal.
_STATUS_COLOR = {
    "working": "\x1b[92m",       # bright green  -- burning tokens
    "idle+mail": "\x1b[95m",     # bright magenta -- waiting on its mail
    "idle": "\x1b[96m",          # bright cyan   -- alive, unengaged
    "attached": "\x1b[35m",      # magenta       -- an operator holds it
    "limited": "\x1b[93m",       # bright yellow -- parked on a plan limit
    # Spend exhausted, not merely parked -- red, which `dead` gave up for grey.
    "over_budget": "\x1b[91m",   # bright red
    "over_ceiling": "\x1b[31m",  # red
    "dead": _GREY,               # inert: never competes with a live bucket
}
_LABEL = {
    "working": "work", "idle+mail": "mail", "idle": "idle",
    "attached": "att", "limited": "lim", "over_budget": "budget",
    "over_ceiling": "ceiling", "dead": "dead",
}
# Fixed reading order, loudest first. Deliberately NOT sorted by count: a
# count-sorted line reshuffles between refreshes, so the operator has to re-read
# it every time, and a pile of dead workers outranks the one that is working.
_ORDER = ["working", "idle+mail", "attached", "limited",
          "over_budget", "over_ceiling", "idle"]


def _fmt_age(seconds) -> str:
    if seconds is None:
        return "?"
    minutes = seconds / 60.0
    if minutes < 60:
        return f"{minutes:.0f}m"
    return f"{minutes / 60:.0f}h"


# --- REGISTRY TEXT IS FOREIGN INPUT (multi-fleet slice d, gate w50-gd §1.2) --
#
# Before slice (d) every string this file rendered came out of the operator's
# OWN home. Slice (d) can resolve a home the operator does not control -- any
# directory listed in `~/.claude/fleet-homes.list` -- so two render paths that
# had always been safe became attacker-reachable:
#
#   * `_LABEL.get(bucket, bucket)` falls back to the raw `status` string;
#   * `_reset_clock` returned `str(iso)` for any shape it could not parse.
#
# Driven by the gate: `\x1b[1A\x1b[2K` erases the line ABOVE the statusline
# (Claude Code's own output), and `idle\r[fleet]  all clear` renders on a
# terminal as a FORGED fleet status in fleet's own nameplate. The pure-ASCII pin
# is blind to all of it -- `'\x1b[2K'.isascii()` is `True`, so ESC is a valid
# ASCII byte and the pin constrains the character set rather than the property.
#
# The property is: NO terminal control reaches the screen, and no foreign string
# is unbounded. `_safe` is the one sanitiser and every registry-derived field
# goes through it.
_FIELD_LIMIT = 24
#: Unknown statuses are the only bucket NAMES an attacker chooses, so they are
#: the only unbounded axis a per-field limit does not close: 500 distinct hostile
#: statuses are 500 buckets. Beyond this many, the rest become one counter.
_MAX_UNKNOWN_BUCKETS = 3


def _safe(text, limit: int = _FIELD_LIMIT) -> str:
    """Registry-derived text, made safe to print on the operator's terminal.

    Printable ASCII only -- everything else becomes `?`. That is deliberately
    one rule rather than a control-character blacklist: it closes ESC, CR, BEL,
    NUL, C1 and every future escape family at once, AND it keeps the line
    encodable on a cp1252 console, which is the invariant
    `test_the_rendered_line_is_pure_ascii` was written for.

    Bounded, with `~` marking the cut, so one 400-character status word cannot
    push the operator's own rows off the screen.

    AND THE BRACKETS GO. `[fleet]` is this surface's nameplate -- the token that
    says "the next words are fleet's". Stripping the CR stops a foreign status
    OVERWRITING fleet's row, but `idle\\r[fleet]  all clear` still renders a
    second nameplate mid-line, and an operator glancing at a statusline reads
    the nameplate, not the column. This is not a token blacklist: brackets are
    the nameplate's SYNTAX and no status word needs them, so foreign text simply
    does not get to speak in it. `test_a_forged_all_clear_cannot_be_rendered` is
    the pin.

    AND IT REFUSES A NON-STRING RATHER THAN STRINGIFYING ONE (gate `w50-gd2`
    MAJOR 1). This function used to open with `str(text)`, which quietly made it
    a coercer as well as a sanitiser -- and a sanitiser is not a validator. Its
    guarantees are all about CHARACTERS; it has none about structure, so
    `str(["idle"])` handed it a bracket-bearing string the attacker composed and
    it dutifully rendered `('idle')`, byte-identical to a registry that had
    written that string outright. Callers narrow the type first
    (`fleet.registry_status`); this is the backstop for the one that forgets,
    and it answers with fleet's own word instead of the attacker's."""
    if not isinstance(text, str):
        return fleet.TYPE_FAULT
    out = "".join(ch if 0x20 <= ord(ch) < 0x7f else "?" for ch in text)
    out = out.replace("[", "(").replace("]", ")")
    return out if len(out) <= limit else out[:limit - 1] + "~"


def _reset_clock(iso) -> str:
    """'2026-07-09T14:20:00Z' -> '14:20'. Any other shape -> the raw value,
    SANITISED: `limit_reset_at` is registry text and reaches the screen
    verbatim through this fallback.

    Any other TYPE -> `_safe`'s refusal word, because `limit_reset_at` is only
    text by convention: nothing validates the field and a foreign home may put
    an object there. Kept in `_safe` rather than repeated here so there is one
    place that decides what a wrong-typed field looks like."""
    if not iso:
        return ""
    try:
        return fleet._parse_iso(iso).strftime("%H:%M")
    except (ValueError, TypeError, AttributeError):
        return _safe(iso)


def _bucket(worker: dict) -> str:
    """The bucket key, ALWAYS A STRING (gate `w50-gd2` MAJOR 1).

    A bucket key is a dict key, so an unhashable `status` raised
    `TypeError: unhashable type` at the `setdefault` below and the exit-0 guard
    turned that into a silently missing fleet row. `fleet.registry_status` is
    the one narrowing, shared with `status_snapshot` so the two cannot disagree
    about what a wrong-typed field renders as. `.get` rather than `[...]` for
    the same reason one layer down: a row is a dict a caller built, and this
    render must be total over the rows it is handed, not only over the rows
    `status_snapshot` happens to build today."""
    status = fleet.registry_status(worker.get("status"))
    if status == "idle" and worker.get("mail"):
        return "idle+mail"
    return status


# --- the command tier ------------------------------------------------------
#
# three-tier §3 splits one flat roster into three tiers, and the flat render
# hid the split: a supervisor body is a registry row, so a fleet with one
# worker and fourteen retired supervisor husks rendered as fifteen workers.
# Worse, the field that actually decides whether anything can be dispatched --
# does someone hold the claim -- was not on the line at all.
#
# Two rules, both deliberate:
#   * LIVE supervisor-shaped bodies leave the worker buckets. They are the
#     command tier, counted separately, and never inflate `work`/`idle`.
#   * DEAD ones stay in the grey tail. A corpse is a corpse whatever tier it
#     died in, and splitting the tail would put a second grey field on the
#     line, which `test_grey_is_reserved_for_dead` forbids for good reason.

_SUP_STATE_LABEL = {"held": "sup held", "released": "sup released",
                    "none": "sup none", "unknown": "sup ?"}

# THE THREE REGISTRY-FAULT WORDS, IN ONE PLACE. P1-13 is the finding that two
# distinct registry states must not render identical bytes on this surface;
# slice (d) gave the words a SECOND consumer (`render_home_terminus`, which
# names the default home's fault at §5's terminus), and one state described in
# two vocabularies is P1-13 with extra steps. `test_the_fault_words_are_the_ones
# _the_roster_render_uses` drives both renders and requires them to agree.
_REGISTRY_FAULT_WORD = {"not_initialized": "not initialized",
                        "quarantined": "registry quarantined"}
#: Every other reason. `unreadable` is the named one; an unrecognised reason
#: lands here too, which is the safe direction -- a fault fleet cannot classify
#: is still a fault, never silence.
_REGISTRY_FAULT_DEFAULT = "registry unreadable"


def registry_fault_word(reason) -> str:
    return _REGISTRY_FAULT_WORD.get(reason, _REGISTRY_FAULT_DEFAULT)


def _supervisor_chunk(snap: dict, paint, stale_after: int):
    """The tier field, or None when there is nothing to say.

    Silent when GOALS.md is dormant/absent: a fleet with no supervisor doctrine
    running should not carry a permanent `sup none` scold on every refresh.
    """
    sup = snap.get("supervisor")
    if not isinstance(sup, dict) or not sup.get("goals_active"):
        return None
    # `_SUP_STATE_LABEL.get(state, ...)` is a dict lookup, so an unhashable
    # `state` raises here exactly as `_bucket` did -- the same defect on the
    # tier field. `_supervisor_tier_snapshot` cannot produce one (it answers
    # from a fixed four-word vocabulary and swallows everything else into
    # `unknown`), so this is not attacker-reachable today; it is the same
    # fail-closed default `_load_delegates` takes, for the same reason.
    state = sup.get("state")
    if not isinstance(state, str) or not state:
        state = "unknown"
    chunk = paint(_SUP_STATE_LABEL.get(state, "sup ?"), _SUP)
    # D2 applied to the claim: an aged heartbeat is exactly the evidence a
    # seizure would one day rest on, so the operator sees it before fleet does.
    # `released` carries no heartbeat BY DESIGN (claim-nonce §6.3) -- rendering
    # an age there would invent staleness out of a correct stand-down.
    age = sup.get("heartbeat_age_seconds")
    if state == "held" and isinstance(age, (int, float)) and age > stale_after:
        chunk += paint(f" {_fmt_age(age)}", _AGE)
    return chunk


def _row_too_old(w: dict) -> bool:
    """True for an idle / dead-suspected row older than the hide threshold."""
    if w.get("status") not in _HIDE_WHEN_OLD:
        return False
    age = w.get("stale_seconds")
    return isinstance(age, (int, float)) and age > HIDE_STALE_ROW_SECONDS


def _is_current_body(w: dict) -> bool:
    """A supervisor body counts only when it is the claim's incarnation.

    `current_body` is projected by `fleet.status_snapshot` from
    supervisor/INCARNATION; a row from a hand-built snapshot that lacks the key
    is trusted (True) so older callers render as they always did."""
    return w.get("current_body", True) is not False


def _live_supervisor_bodies(workers) -> int:
    return sum(1 for w in workers if isinstance(w, dict)
               and w.get("tier") == "supervisor" and w.get("status") != "dead"
               and _is_current_body(w))


def _bucket_order(buckets) -> tuple:
    """`(order, hidden)` -- fixed order for the buckets present, unknown
    statuses last, `dead` never among them (it is collapsed into the tail
    counter by the caller).

    UNKNOWN STATUSES ARE CAPPED, and the overflow is counted rather than
    dropped. Every bucket name in `_ORDER` is one fleet writes itself; an
    unknown one is a string chosen by whoever wrote the registry, and since
    slice (d) that may not be the operator. A registry with 500 distinct hostile
    statuses is 500 buckets, which `_safe`'s per-field limit does not bound --
    this is the axis that does. Known buckets are never capped: they are fleet's
    own vocabulary and there are eight of them.

    `fleet.TYPE_FAULT` IS NOT CAPPED EITHER, and it is not in `_ORDER`. It is
    the one bucket name in the unknown region that FLEET authors -- every other
    one is a string out of a foreign registry. Left in the capped set it could
    be pushed off the line by three hostile statuses that merely sort earlier,
    so a foreign home could suppress the very word that says its own record is
    malformed. Note what this also buys: after the exemption, every name the cap
    can hide is a name the ATTACKER chose, which is why gate `w50-gd2`'s
    equivalence argument for mutant X7 -- first three versus last three -- holds
    on this tree as well as on theirs. It would not have held without this."""
    known = [b for b in _ORDER if b in buckets]
    fault = [fleet.TYPE_FAULT] if fleet.TYPE_FAULT in buckets else []
    unknown = sorted(b for b in buckets
                     if b not in _ORDER and b not in ("dead", fleet.TYPE_FAULT))
    hidden = max(0, len(unknown) - _MAX_UNKNOWN_BUCKETS)
    return known + fault + unknown[:_MAX_UNKNOWN_BUCKETS], hidden


def render_statusline(snap: dict, color: bool = True,
                      stale_after: int = STALE_AFTER_SECONDS,
                      tag=None) -> str:
    """`tag` DEFAULTS TO NONE, which is the pre-G-K5 row byte for byte.

    Every existing caller and every existing test therefore renders exactly
    what it rendered before, and the single-home non-regression the ruling asks
    for is enforced by the suite that was already there rather than by a new
    test that could be deleted with the feature."""
    def paint(text, code):
        return f"{code}{text}{_RESET}" if color and code else text

    # A bracketed, brightly-coloured nameplate -- the operator's eye lands on
    # the row's owner before reading a single word of it. Foreground only: a
    # reverse-video block reads as a hard UI chrome element next to Claude
    # Code's own rows, which are all plain bracketed labels.
    #
    # THE TAG SHARES THE NAMEPLATE'S HUE and gets none of its own. Colour is
    # rationed on this line -- grey is reserved for `dead`, every other hue is
    # a documented status -- and a per-home hue derived from the tag would have
    # to be drawn from the same small palette the statuses use, so `[fleet]`
    # would eventually render in `working` green. One token, one colour.
    head = paint(nameplate(tag), _NAME)

    if not snap.get("ok"):
        # P1-13: the rename makes absence ambiguous, so `not initialized` was
        # what a just-quarantined fleet printed too -- byte-identical to a box
        # that never ran `fleet init`, on the one surface the operator reads
        # continuously. `status_snapshot` distinguishes the two now; this is a
        # render, and renders nothing new of its own.
        return _with_msg(f"{head}: {registry_fault_word(snap.get('reason'))}", snap, paint)

    # TOTAL OVER THE ROWS IT IS HANDED, not only over the rows
    # `status_snapshot` builds. `snap["workers"]` was a `KeyError` waiting for
    # any other caller, and a row that is not a dict has no `.get`; both degrade
    # to the answer the surface already has a word for rather than to silence.
    workers = snap.get("workers") or []
    if not isinstance(workers, list):
        workers = []
    if not workers:
        return _with_msg(f"{head}: no workers", snap, paint)

    buckets: dict = {}
    for w in workers:
        if not isinstance(w, dict):
            continue
        # A live supervisor body is the command tier, not a worker. A dead one
        # rejoins the flat roster for the grey tail -- see the block comment
        # above `_supervisor_chunk`.
        if w.get("tier") == "supervisor" and w.get("status") != "dead":
            continue
        if _row_too_old(w):
            continue
        buckets.setdefault(_bucket(w), []).append(w)

    # The tier fields lead, and they are kept OUT of `parts` until the worker
    # buckets have decided whether the fleet is all-dead: `sup held` is not a
    # live worker, and letting it satisfy the "did anything render" test would
    # silently retire the `no live workers` message the moment GOALS went live.
    lead = []
    sup_chunk = _supervisor_chunk(snap, paint, stale_after)
    if sup_chunk:
        lead.append(sup_chunk)
    bodies = _live_supervisor_bodies(workers)
    if bodies > 1:
        # Never two live supervisors over one GOALS.md. The line says so before
        # the operator has to go looking, and it says the COUNT because "2" and
        # "9" are different incidents.
        lead.append(paint(f"{bodies} bodies", _ALARM))

    parts = []
    order, hidden_buckets = _bucket_order(buckets)
    for bucket in order:
        group = buckets[bucket]
        # `_LABEL` holds fleet's own vocabulary; anything else is a string out
        # of a registry that, since slice (d), may not be the operator's.
        label = _LABEL[bucket] if bucket in _LABEL else _safe(bucket)
        count = f"{_BOLD}{len(group)}" if color else str(len(group))
        chunk = paint(f"{label} {count}", _STATUS_COLOR.get(bucket, ""))

        # D2: a bucket where every worker is stale carries the freshest age, so
        # the line never presents an unverified status as freshly observed. The
        # age gets its own hue -- dimming it (the old behaviour dimmed the whole
        # chunk) put grey-on-dark text on the operator's screen, and grey now
        # means dead.
        # A NUMBER OR NOTHING. `min()` compares, and a comparison against a
        # string or a list is a `TypeError` -- the same erasure as the bucket
        # key, one field over. `is not None` tested the wrong property: it
        # admitted every non-null type there is.
        stalest = [s for s in (w.get("stale_seconds") for w in group)
                   if isinstance(s, (int, float))]
        if stalest and min(stalest) > stale_after:
            chunk += paint(f" {_fmt_age(min(stalest))}", _AGE)

        if bucket == "limited":
            resets = {_reset_clock(w.get("limit_reset_at")) for w in group}
            clock = f"resets {sorted(resets)[0]}" if all(resets) else "reset?"
            if any(w.get("resume_eligible") for w in group):
                # invariant 1: a view flags resume-eligibility, it never launches.
                clock = "resume-eligible"
            chunk += paint(f" {clock}", _STATUS_COLOR["limited"])
        parts.append(chunk)

    # `dead` is inert -- it cannot be steered, only respawned or cleaned -- and
    # it is NOT RENDERED AT ALL (w106, operator 2026-09-28: "less noise"). The
    # grey `+N dead` tail it used to carry was a count of corpses the operator
    # could not act on from this line and that `fleet clean` exists to empty;
    # on a live interface bar it was the longest field. `fleet status` still
    # lists every dead row.
    if not parts:
        parts = [paint("no live workers", _STATUS_COLOR["dead"])]
    if hidden_buckets:
        # Uncoloured on purpose: grey is reserved for inert words
        # (`test_grey_is_reserved_for_inert_words`), and a fourth hue for a
        # counter that only appears on a malformed registry buys nothing.
        parts.append(paint(f"+{hidden_buckets} unknown", ""))

    # NO COST FIELD (removed 2026-07-27, operator's call). It was a running
    # total the operator cannot act on: under the Max-20x cap doctrine the plan
    # limits spend, fleet enforces no dollar ceiling, and native dispatch
    # carries no cost field at all -- so the number was increasingly a sum over
    # rows that report nothing. `fleet status` still totals it for anyone who
    # wants it; the statusline is for what you would act on.
    #
    # Two spaces between fields: wide enough to group `label count age` as one
    # unit without a separator glyph, which would cost width and ASCII purity.
    msg = _msg_chunk(snap, paint)
    if msg:
        parts.append(msg)
    return "  ".join([head] + lead + parts)


def _with_msg(line: str, snap: dict, paint) -> str:
    msg = _msg_chunk(snap, paint)
    return f"{line}  {msg}" if msg else line


def _msg_chunk(snap: dict, paint) -> str:
    msg = snap.get("msg")
    if not isinstance(msg, dict):
        return ""
    unread, depth = msg.get("unread"), msg.get("outbox_depth")
    unread = unread if isinstance(unread, int) and not isinstance(unread, bool) else 0
    depth = depth if isinstance(depth, int) and not isinstance(depth, bool) else 0
    if not unread and not depth:
        return ""
    plus = "+" if msg.get("capped") is True else ""
    return paint(f"msg {unread}{plus} unread" + (f" {depth}{plus} out" if depth else ""), "")


def _want_color() -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    return True


# --- §5 resolution, on a view (multi-fleet slice d) ------------------------
#
# `docs/specs/multi-fleet.md`, the paragraph above §6:
#
#   **Statusline**: blob sid -> same lookup; single-home short-circuit; words,
#   exit 0; resolver pure-function; capture experiment gates the slice.
#
# WHAT MOVED, IN ONE SENTENCE: the home this file reads used to be whatever
# `fleet.FLEET_HOME` computed at import (env, else the install root), and is now
# the home whose registry CLAIMS the session Claude Code is rendering for.
#
# THE GATE, RE-DRIVEN BEFORE ANY OF THIS WAS WRITTEN (docs/lanes/w50-d.md §1):
# 13 statusline invocations of a real `--bg` session, captured to a file and
# read back from the file. `session_id` is a top-level `str` on 13/13, is
# byte-identical to the `CLAUDE_CODE_SESSION_ID` the statusline child itself
# carries on 13/13, and is in the FIRST render's smaller key set as well as
# every later one. Slice (d) stands on that measurement and on nothing else.
#
# THE ORDER IS NOT RE-SPELLED HERE. `fleet.resolve_home()` is §5's five steps as
# a pure function and its own header names this file as one of its four callers;
# a fifth spelling of the order is *"the exact defect the four standalone
# `_fleet_home()` copies already demonstrate"*. What this module owns is the
# three things §5 does not: where the sid comes from on THIS surface, when not
# to ask at all, and what a VIEW renders where a verb would refuse.

#: `resolve_blob_home()`'s verdicts.
#:
#: `HOME_SINGLE` is the short-circuit: one home on this machine, so nothing was
#: looked up and nothing moved. It is deliberately also the ERROR value -- a
#: resolution that dies degrades to "render the default home exactly as the
#: shipped statusline always did", never to a blank line and never to a word the
#: operator cannot act on.
HOME_SINGLE = "single_home"
HOME_LOOKUP = "lookup"        # a member home claims this session -- home moved
HOME_DEFAULT = "default"      # steps 3/4 answered; the global already IS that
HOME_NONE = "no_home"         # §5 step 5's terminus
HOME_AMBIGUOUS = "ambiguous"  # two+ member homes claim this session


def blob_session_id(payload) -> str:
    """The blob's session id, or `""`. A PURE FUNCTION, AND IT NEVER RAISES.

    This is the slice's one genuinely new pure function and the only place the
    statusline knows anything about the payload's shape. Four degenerate inputs
    are real and all four answer `""`: unparseable JSON, a non-dict top level, a
    missing `session_id`, and a non-string one. `""` is not `None` on purpose --
    it is what `lookup_home_for_sid` already treats as *"nobody asked"*, so the
    empty case needs no second spelling downstream.

    IT DOES NOT FALL BACK TO `CLAUDE_CODE_SESSION_ID`, and that is a decision
    rather than an omission. The env var carries the same bytes today -- MEASURED
    13/13 -- but §5 step 2's input on this surface is *"blob sid"*, and a second
    evidence source that agrees today is a second thing to disagree tomorrow, on
    a surface whose failures are swallowed by an exit-0 guard."""
    try:
        blob = json.loads(payload)
    # THE TWO ON THE END ARE THE POINT, and they are not defensive padding:
    # `json.loads` RECURSES, so a deeply nested blob raises `RecursionError`,
    # which is not a `ValueError` and escapes a three-tuple. `fleet.
    # read_registry_at` catches exactly these five for exactly this reason and
    # its comment calls copying the three-tuple *"the specific mistake this
    # function exists to avoid"* -- which is the mistake this function shipped
    # with, one file over, in the same wave. Found by gate `w50-gd` §4.4.
    except (TypeError, ValueError, UnicodeDecodeError,
            RecursionError, MemoryError):
        return ""
    if not isinstance(blob, dict):
        return ""
    sid = blob.get("session_id")
    if not isinstance(sid, str):
        return ""
    return sid.strip()


def population_is_multi_home(pop) -> bool:
    """Is this machine in multi-fleet territory? THE SHORT-CIRCUIT'S PREDICATE.

    Delegates to `fleet._multi_fleet_population_is_live`, which is the shipped
    answer `apply_resolved_home` already gates the terminus on. The two callers
    hold different records -- that one has a `lookup_home_for_sid` result, this
    one has only a `resolution_population`, because HAVING RUN THE LOOKUP IS
    EXACTLY WHAT THE SHORT-CIRCUIT AVOIDS -- so this adapts the keys rather than
    re-deriving the rule. `test_the_short_circuit_agrees_with_fleets_own_
    predicate` drives both shapes through the predicate and requires them to
    agree, so the adapter cannot drift into a second opinion.

    NOT A PERFORMANCE FEATURE. The lookup costs 1.35 ms inside a ~560 ms
    statusline process (measured, w49-dcap §4.1 and re-measured by w50-d §3), so
    skipping it saves 0.2 % of nothing. It exists because §5's arming paragraph
    binds the whole feature to *"with a determinate population of <2:
    byte-identical to today"*, and a single-home machine that rendered `[fleet]:
    no home` -- or an ambiguity, or a home resolved from a sid rather than from
    `$FLEET_HOME` -- would not be byte-identical to today."""
    return bool(fleet._multi_fleet_population_is_live({
        "list_ok": pop["list_ok"],
        "population": pop["homes"],
        "legacy": pop["legacy"],
    }))


def resolve_blob_home(payload, population=None, install=None) -> dict:
    """§5's order, driven from the blob. NEVER RAISES; NEVER WRITES.

    Returns `{"state", "home", "sid", "hits"}` where `home` is a `Path` ONLY for
    `HOME_LOOKUP` -- steps 3 and 4 ARE `fleet.FLEET_HOME`'s own import-time
    computation, so handing them back would be a no-op in production and would
    overwrite the suite's monkeypatch in every test. `apply_resolved_home` makes
    the same split for the same reason: this moves the home only when something
    NAMED one.

    THE AMBIGUITY BRANCH COSTS A SECOND LOOKUP, DELIBERATELY. `resolve_home`
    raises §5 step 2's two-plus refusal rather than returning it, because for a
    verb it is not a verb-class decision. A view cannot re-raise it -- `main`'s
    exit-0 guard would swallow it into a permanently blank line -- so it is
    caught, and the hit COUNT the word needs is re-read from step 2 directly.
    One extra ~1.4 ms read, on the branch that cannot happen on a single-home
    machine at all.

    EVERY FAILURE DEGRADES TO `HOME_SINGLE`. See that constant."""
    unresolved = {"state": HOME_SINGLE, "home": None, "sid": "", "hits": 0,
                  "fault": None}
    try:
        pop = (fleet.resolution_population(install) if population is None
               else population)
        if not population_is_multi_home(pop):
            return dict(unresolved)

        out = dict(unresolved)
        out["sid"] = sid = blob_session_id(payload)
        try:
            res = fleet.resolve_home(flag=None, sid=sid, population=pop,
                                     install=install)
        except fleet.FleetCliError:
            look = fleet.lookup_home_for_sid(sid, population=pop, install=install)
            out["state"], out["hits"] = HOME_AMBIGUOUS, len(look["hits"])
            return out

        # `hits` is filled on EVERY verdict, not only the ambiguous one. A
        # record whose `hits` reads 0 on a hit is a trap for the next consumer
        # (gate w50-gd §4.7): the only reader today is `render_home_terminus`,
        # and today is not what a shared record shape has to survive.
        out["hits"] = len(res["lookup"]["hits"])

        if res["step"] == "lookup":
            out["state"], out["home"] = HOME_LOOKUP, Path(res["home"])
        elif res["step"] is None:
            # §5's terminus, PLUS the default home's own fault. P1-13 forbids
            # two distinct registry states rendering identical bytes here, and
            # all three faults reach step 5 -- `home_is_initialized` is False
            # for absent, corrupt and quarantined alike -- so a bare terminus
            # would tell an operator with a shredded registry that they have a
            # configuration problem. `read_registry_at` never raises and never
            # writes; this is one more lock-free read, on the terminus branch
            # only.
            out["state"] = HOME_NONE
            out["fault"] = fleet.read_registry_at(res["default_home"])[1]
        else:
            out["state"] = HOME_DEFAULT
        return out
    except BaseException:  # noqa: BLE001 -- a statusline never surfaces a traceback
        return dict(unresolved)


def session_is_unregistered(payload, population, pane="") -> bool:
    """True when the blob names a session that is a member of NO fleet home.

    Member = its sid is in some home's registry (worker or supervisor body) or
    it is the registered interface of a home. A blob without a session id gives
    no evidence either way and is NOT unregistered (the shipped rendering). A
    home whose registry is unreadable might hold the sid, so it is not called
    unregistered. Pure file reads; never raises, and a failure answers False."""
    try:
        sid = blob_session_id(payload)
        if not sid or population is None:
            return False
        look = fleet.lookup_home_for_sid(sid, population=population)
        if look["state"] in ("hit", "ambiguous") or look["unreadable"]:
            return False
        return not interface_homes(population, sid=sid, pane=pane)
    except BaseException:  # noqa: BLE001
        return False


def _paint_terminus(line: str, color: bool) -> str:
    """Paint the nameplate and nothing else, so the WORDS are exactly the
    constant they came from and `plain(line)` round-trips to it."""
    if not color:
        return line
    head, sep, tail = line.partition(":")
    return f"{_NAME}{head}{_RESET}{sep}{tail}"


def render_home_terminus(decision, color: bool = True):
    """The word a VIEW renders where a verb refuses, or `None` for "render the
    fleet row normally".

    §5 step 5 splits the surface exactly once -- *"mutating verbs refuse with the
    named remedy, and views render `[fleet]: no home` and exit 0"* -- and the
    statusline is on the view side of that split, so it has NO refusal path and
    prints no remedy. The terminus text is `fleet.NO_HOME_LINE`, the constant §5
    is quoted into, never retyped here (`test_the_terminus_text_is_not_a_retyped_
    literal`).

    THE AMBIGUITY WORD NAMES NO HOME, AND THAT IS THE REFUSAL CONTRACT TAKEN
    SERIOUSLY RATHER THAN DROPPED. §5's rule is *"Refusals print facts + the
    `fleet homes` view, never a paste-ready command with a chosen home"*. The
    `fleet homes` view is multi-line and this surface is one line under the
    operator's input box, refired after every assistant message -- so embedding
    it is not available, and the honest one-line form of *"facts, and no chosen
    home"* is the COUNT: it says how many homes claim this session and leaves
    every one of them unnamed. Naming one would be choosing; naming all of them
    would be a paragraph. The full view is one `fleet homes` away and every
    verb-tier surface already embeds it.

    TOLERANT OF A HAND-BUILT RECORD, like `fleet.resolution_provenance` and for
    the same reason: unit tests hand it dicts, and a renderer that raised on a
    missing key would be a view that fails."""
    state = (decision or {}).get("state")
    if state == HOME_NONE:
        # THE TERMINUS NAMES ITS FAULT. `fleet.NO_HOME_LINE` stays the verbatim
        # head -- §5 step 5 names that line for views -- and the reason follows
        # it in the `NO_HOME_LINE -- <why>` shape `fleet.resolution_provenance`
        # already uses, so this is the repo's existing idiom rather than a new
        # one. Three faults, three distinct byte sequences: P1-13's property.
        fault = (decision or {}).get("fault")
        line = fleet.NO_HOME_LINE
        if fault is not None:
            line = f"{line} -- {registry_fault_word(fault)}"
        return _paint_terminus(line, color)
    if state == HOME_AMBIGUOUS:
        hits = (decision or {}).get("hits")
        # `> 1` rather than `is not None`: an ambiguity is two-or-more by
        # definition, so anything else is a record that did not come from
        # `resolve_blob_home` and must degrade to a WORD, never to a rendered
        # Python value. `(None)` on the operator's statusline is the mutant
        # this guard exists for (gate w50-gd G2).
        count = hits if isinstance(hits, int) and hits > 1 else "?"
        return _paint_terminus(f"{PREFIX}: home ambiguous ({count})", color)
    return None


def rendered_home_tag(decision, home) -> str:
    """The nameplate tag for the home the row is ABOUT, or `""` for no tag.

    THE ARGUMENT IS THE HOME THAT WAS READ, NOT THE ONE THAT WAS DECIDED.
    `main` passes `fleet.FLEET_HOME` as it stands at the moment
    `status_snapshot()` is called -- after `resolve_blob_home`'s verdict has
    been applied -- so the tag cannot name one home while the counts come from
    another. Reading the decision's own `home` would be right on the `lookup`
    branch and `None` on every other one, and would have to re-derive the
    default; this way there is one source for both halves of the row.

    TAGGED ON EXACTLY THE TWO STATES THAT RENDER A ROSTER. `HOME_LOOKUP` (a
    member home claims this session) and `HOME_DEFAULT` (nothing claimed it, so
    the default home's row is what an operator on a multi-fleet machine is
    looking at -- and an untagged row among tagged ones would be the one row
    they could not place). `HOME_NONE` and `HOME_AMBIGUOUS` never reach here:
    `render_home_terminus` has already taken the line, and both mean *"there is
    no home to name"*.

    `HOME_SINGLE` IS THE UNTAGGED ANSWER, AND IT CARRIES TWO CASES ON PURPOSE
    -- see the constant. One is the machine every operator has today: one
    fleet, so the short-circuit fired, nothing was looked up, and §5's arming
    paragraph requires this row to be *"byte-identical to today"*. The other is
    a resolution that DIED, which degrades to the same row for the same reason
    it degrades to the default home: a view's failure mode is the surface it
    always had, never a new word the operator cannot act on.

    NO NEW READ, WHICH IS THE DOCTRINE THAT BINDS THIS SURFACE (root
    `CLAUDE.md`, terminal-surface D4: views take no lock, probe nothing, write
    nothing, quarantine nothing). `fleet.home_tag` is a pure string function
    over a path this process already holds. The homes list that decided
    `HOME_SINGLE` was read once by `resolve_blob_home`, before this field
    existed and whether or not it does.

    TOTAL. `home_tag` cannot raise on a `str`-able input, and the guard is here
    anyway because the alternative on this surface is not a missing tag -- it
    is `main`'s exit-0 handler eating the whole line."""
    if (decision or {}).get("state") not in (HOME_LOOKUP, HOME_DEFAULT):
        return ""
    try:
        return fleet.home_tag(home)
    except BaseException:  # noqa: BLE001 -- a tag never costs the row
        return ""


# --- interface mode: one compact row per home (w106, operator 2026-09-28) ----
#
# The ask, verbatim: "get the fleet statusbar fixed up -- SHOW ALL MY HOMES,
# LESS NOISE". The interface is a ROLE (skills/fleet), held by one session over
# several homes: it registers per home with `fleet interface-register
# --fleet-home <home>`, which records `state/interface-pane` (the tmux pane id)
# or, outside tmux, `state/interface-session` (the Claude session id). The
# single-home row above renders only the home the session RESOLVED to -- for an
# interface launched in the fleet repo that was a frozen fleet home, while the
# home the operator was actually running (PX) had no row at all.
#
# THE SIGNAL IS EXISTING STATE, NOT A PROBE. This session is the interface of
# home H when `$TMUX_PANE` (inherited from the Claude Code process that runs
# this script) equals H's `state/interface-pane`, or the blob's session id
# equals H's `state/interface-session`. Two small file reads per listed home,
# no tmux call, no PID check, no lock, no write -- D4 unchanged. A registration
# written under an earlier tmux server can name a pane id that is later reused;
# the statusline cannot tell without probing, so a reused id shows that home's
# row until the interface re-registers. That is a view showing a home's state
# to the wrong pane, never an action; recorded rather than probed around.
#
# ONLY ON A MULTI-FLEET MACHINE. `population_is_multi_home` gates it, so a
# single-home machine keeps its byte-identical row whatever files exist.

INTERFACE_MAX_ROWS = 4
#: Past this, a supervisor's freshest evidence (its body's last activity, else
#: its claim's heartbeat) renders `stale` instead of `idle`. The keeper pages an
#: idle supervisor hourly, so two missed pages is the line.
SUP_STALE_AFTER_SECONDS = 2 * 3600
#: The home's directory name inside the nameplate. Short: the tag disambiguates.
_HOME_NAME_LIMIT = 12
#: Worker statuses that are NOT a finished lane. Everything else a worker row
#: can say (idle, dead, limited, a foreign word) means it stopped.
_LANE_RUNNING = ("working", "attached")
#: Supervisor-body statuses that count as a live body in a compact row.
_SUP_BODY_LIVE = ("working", "idle")


def _pane_id(value) -> str:
    """`$TMUX_PANE` in the shape `interface-register` accepts, else `""`."""
    if (isinstance(value, str) and value.startswith("%")
            and value[1:].isascii() and value[1:].isdecimal()):
        return value
    return ""


def _read_marker(path) -> str:
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError, ValueError):
        return ""


def interface_homes(population, sid="", pane="") -> list:
    """Homes in `population` whose interface registration names this session.

    Pure file reads, never raises, `[]` when there is nothing to match on."""
    pane, sid = _pane_id(pane), sid if isinstance(sid, str) else ""
    if not pane and not sid:
        return []
    out = []
    try:
        for home in population["homes"]:
            state = Path(home) / "state"
            if ((pane and _read_marker(state / "interface-pane") == pane)
                    or (sid and _read_marker(state / "interface-session") == sid)):
                out.append(home)
    except BaseException:  # noqa: BLE001 -- a view never surfaces a traceback
        return []
    return out


def home_nameplate(home) -> str:
    """`[projectx:ce5f]` -- the home's directory name, sanitised and cut, plus
    its `fleet.home_tag`. The name is for the operator's eye; the tag is what
    tells two `fleet` clones apart (terminal-surface §4.3, "a digest, not an
    abbreviated name")."""
    name = _safe(Path(str(home)).name or str(home), _HOME_NAME_LIMIT)
    return f"{PREFIX[0]}{name}:{fleet.home_tag(home)}{PREFIX[-1]}"


def _sup_state(snap, bodies, stale_after=SUP_STALE_AFTER_SECONDS):
    """`(word, age_seconds, reference_seconds)` for a compact row.

    `word` is working / idle / stale / none / ? / None (no supervisor doctrine
    in this home). `reference_seconds` is how long ago the supervisor last took
    a turn, the cut for `done N unread`; None when there is no evidence."""
    sup = snap.get("supervisor")
    if not isinstance(sup, dict) or not sup.get("goals_active"):
        return None, None, None
    if any(b.get("status") == "working" for b in bodies):
        return "working", None, 0.0
    ages = [b.get("stale_seconds") for b in bodies]
    ages = [a for a in ages if isinstance(a, (int, float))]
    state = sup.get("state")
    if state == "unknown":
        return "?", None, None
    if ages:
        age = min(ages)
        return ("idle" if age <= stale_after else "stale"), age, age
    if state == "held":
        hb = sup.get("heartbeat_age_seconds")
        hb = hb if isinstance(hb, (int, float)) else None
        if hb is not None and hb <= stale_after:
            return "idle", hb, hb
        return "stale", hb, hb
    return "none", None, None


def render_home_row(snap, home, color=True):
    """One compact interface row, or None when the home has nothing to say.

    `[projectx:ce5f]  sup idle 12m  work 3  done 2 unread`

    SUPPRESSED when there is no supervisor (claim none or released, no live
    body) and no working lane: that home is frozen, and a frozen home on a
    multi-home bar is the noise the operator asked to lose. A registry FAULT is
    never suppressed -- it renders its word, because silence would read as
    frozen."""
    def paint(text, code):
        return f"{code}{text}{_RESET}" if color and code else text

    head = paint(home_nameplate(home), _NAME)
    if not snap.get("ok"):
        return f"{head}  {registry_fault_word(snap.get('reason'))}"
    workers = snap.get("workers") or []
    if not isinstance(workers, list):
        workers = []
    rows = [w for w in workers if isinstance(w, dict)]
    bodies = [w for w in rows if w.get("tier") == "supervisor"
              and w.get("status") in _SUP_BODY_LIVE and _is_current_body(w)]
    lanes = [w for w in rows if w.get("tier") != "supervisor"
             and not _row_too_old(w)]
    working = sum(1 for w in lanes if w.get("status") == "working")

    word, age, ref = _sup_state(snap, bodies)
    if word in (None, "none") and not working:
        return None

    parts = [head]
    if word is not None:
        chunk = paint(f"sup {word}", _SUP)
        if age is not None and word in ("idle", "stale"):
            chunk += paint(f" {_fmt_age(age)}", _AGE)
        parts.append(chunk)
    if len(bodies) > 1:
        parts.append(paint(f"{len(bodies)} bodies", _ALARM))
    if working:
        count = f"{_BOLD}{working}" if color else str(working)
        parts.append(paint(f"work {count}", _STATUS_COLOR["working"]))
    if ref is not None:
        # A lane that stopped AFTER the supervisor's last turn is news the
        # supervisor has not read. Both clocks are `stale_seconds` from the
        # same snapshot, so "after" is simply "more recently active".
        done = sum(1 for w in lanes
                   if w.get("status") not in _LANE_RUNNING
                   and isinstance(w.get("stale_seconds"), (int, float))
                   and w["stale_seconds"] < ref)
        if done:
            parts.append(paint(f"done {done} unread",
                               _STATUS_COLOR["idle+mail"]))
    return "  ".join(parts)


def render_frozen_row(home, color=True) -> str:
    plate = home_nameplate(home)
    line = f"{plate} frozen"
    return f"{_GREY}{line}{_RESET}" if color else line


def render_interface_rows(homes, color=True, lead=None,
                          snapshot=None) -> list:
    """The interface bar: at most `INTERFACE_MAX_ROWS` rows, never empty.

    `homes` is ordered and deduplicated by the caller; `lead` is a row that
    must come first (the §5 terminus word, when this session resolved to no
    home). Each home is read by pointing `fleet.FLEET_HOME` at it and calling
    `status_snapshot()` -- the one derivation, lock-free -- and the global is
    restored before returning. A home whose read raises is skipped, never the
    whole bar."""
    snapshot = snapshot or fleet.status_snapshot
    rows = [lead] if lead else []
    saved = fleet.FLEET_HOME
    try:
        for home in homes:
            try:
                fleet.FLEET_HOME = Path(home)
                row = render_home_row(snapshot(), home, color=color)
            except BaseException:  # noqa: BLE001 -- one home never costs the bar
                continue
            if row:
                rows.append(row)
    finally:
        fleet.FLEET_HOME = saved
    if not rows and homes:
        rows = [render_frozen_row(homes[0], color=color)]
    if len(rows) > INTERFACE_MAX_ROWS:
        hidden = len(rows) - INTERFACE_MAX_ROWS + 1
        rows = rows[:INTERFACE_MAX_ROWS - 1] + [f"+{hidden} homes"]
    return rows


def interface_view_homes(decision, population, payload, pane) -> list:
    """The ordered homes for the interface bar, or `[]` for "not interface
    mode". The session's own resolved home leads (it is where the operator is
    typing), then every home this session is the registered interface of, in
    homes-list order. Never raises."""
    try:
        if not population_is_multi_home(population):
            return []
        mine = interface_homes(population, sid=blob_session_id(payload),
                               pane=pane)
        if not mine:
            return []
        ordered = []
        if (decision or {}).get("state") in (HOME_LOOKUP, HOME_DEFAULT):
            ordered.append(str(fleet.FLEET_HOME))
        ordered.extend(mine)
        out, seen = [], set()
        for home in ordered:
            ident = fleet.home_identity(home)
            if ident not in seen:
                seen.add(ident)
                out.append(ident)
        return out
    except BaseException:  # noqa: BLE001
        return []


# --- statusline chaining ---------------------------------------------------
#
# Claude Code allows exactly ONE `statusLine` command. An operator who already
# runs another statusline (ccusage, caveman, ...) would otherwise have to
# choose. `fleet init --statusline --chain` captures the incumbent command
# into state/statusline-chain.json; this script runs it, prints its rows, then
# prints fleet's row beneath.
#
# This is the ONE place fleet's statusline spawns a subprocess, and it is a
# deliberate, opt-in exception to the D1 no-subprocess-on-the-hot-path rule:
# the delegate is a command the operator was already paying for on every
# refresh. Fleet's own row still costs zero subprocesses. A delegate that
# fails, hangs, or writes garbage is DROPPED -- fleet's row always prints.

DELEGATE_TIMEOUT_SECONDS = 4


def _legacy_chain_path(home) -> Path:
    """Where the chain file lived before it moved to the machine plane.

    `home` is the PRE-RESOLUTION home -- `$FLEET_HOME` or the install root, the
    value `fleet.FLEET_HOME` carried before `resolve_blob_home` was allowed to
    move it. That anchoring is the whole of the fix for gate `w50-gd`'s BLOCKING
    1: it is exactly what the pre-slice script read, it is operator-controlled
    by construction, and a home resolved from an unauthenticated session-id
    claim can never appear here."""
    return Path(home) / "state" / "statusline-chain.json"


def _read_delegates(path) -> list:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError,
            RecursionError, MemoryError):
        return []
    delegates = data.get("delegates") if isinstance(data, dict) else None
    if not isinstance(delegates, list):
        return []
    return [d["command"] for d in delegates
            if isinstance(d, dict) and isinstance(d.get("command"), str) and d["command"].strip()]


def _load_delegates(legacy_home=None) -> list:
    """The machine-plane chain file, falling back to the legacy home-scoped one.

    FALLBACK, NOT UNION: the legacy file is a MIGRATION path for installs that
    ran `init --statusline --chain` before the move, so once the machine-plane
    file says something it is the whole answer. Unioning them would print the
    operator's row twice the first time they re-chain."""
    delegates = _read_delegates(fleet.statusline_chain_path())
    if delegates or legacy_home is None:
        return delegates
    return _read_delegates(_legacy_chain_path(legacy_home))


def _run_delegate(command: str, payload: str) -> list:
    """Run one delegate statusline, return its output rows. Never raises."""
    try:
        proc = subprocess.run(
            command,
            shell=True,  # the command is a shell string straight out of settings.json
            input=payload,
            capture_output=True,
            text=True,
            timeout=DELEGATE_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    if proc.returncode != 0:
        return []
    return [line for line in proc.stdout.splitlines() if line.strip()]


def _delegate_rows(payload: str, legacy_home=None) -> list:
    rows = []
    for command in _load_delegates(legacy_home):
        rows.extend(_run_delegate(command, payload))
    return rows


def _stdout_can_encode(text: str) -> bool:
    """Whether sys.stdout's encoding can carry `text`. A cp1252 console cannot
    encode the fleet glyphs; printing them there raises UnicodeEncodeError,
    which the exit-0 guard would swallow into a permanently blank statusline."""
    encoding = getattr(sys.stdout, "encoding", None) or "ascii"
    try:
        text.encode(encoding)
    except (UnicodeEncodeError, LookupError):
        return False
    return True


def memoize_registry_reads() -> None:
    """Parse each home's registry at most once per statusline process.

    One refresh resolves the home with a sid lookup over every listed home,
    checks the default home is initialized, and asks again whether the
    session is registered: the same registries were parsed two or three
    times, which dominated the statusline's CPU on a host with large
    registries. The registry memo lives only in this process and is keyed by
    the file's identity, size and mtime, so a registry rewritten mid-refresh
    is read again; the sid lookup over the same population is computed once
    and handed out as a copy. It takes no lock and writes nothing (D1); it is safe only
    because a view never mutates what it reads.
    """
    original = getattr(fleet.read_registry_at, "__wrapped__", fleet.read_registry_at)
    memo = {}

    def read_registry_at(home):
        try:
            path = fleet.registry_path_at(home)
            info = os.stat(path)
            key = (str(path), info.st_ino, info.st_size, info.st_mtime_ns)
        except (OSError, ValueError, TypeError):
            return original(home)
        if key not in memo:
            memo[key] = original(home)
        return memo[key]

    read_registry_at.__wrapped__ = original
    fleet.read_registry_at = read_registry_at

    original_lookup = getattr(fleet.lookup_home_for_sid, "__wrapped__",
                              fleet.lookup_home_for_sid)
    lookups = {}

    def lookup_home_for_sid(sid, population=None, install=None):
        homes = (None if population is None
                 else tuple(str(home) for home in population.get("homes", ())))
        key = (sid, homes, str(install))
        if key not in lookups:
            lookups[key] = original_lookup(sid, population=population,
                                           install=install)
        return copy.deepcopy(lookups[key])

    lookup_home_for_sid.__wrapped__ = original_lookup
    fleet.lookup_home_for_sid = lookup_home_for_sid


def render_rows(payload: str, population, pane: str = "",
                color: bool = True) -> list:
    """Fleet's own rows for one stdin blob: no delegates, no output.

    The whole render path of `main` minus the operator's delegates, so the
    live command and the cache writer (`cache_outputs`) render the same bytes.
    `fleet.FLEET_HOME` is pointed at the resolved home for the render and
    restored afterwards, so a writer process keeps its own home."""
    saved_home = fleet.FLEET_HOME
    try:
        decision = resolve_blob_home(payload, population=population)
        if decision["home"] is not None:
            fleet.FLEET_HOME = decision["home"]
        # Interface mode (w106): `[]` on a single-home machine, on any failure,
        # and for every session that is not a registered interface.
        view_homes = (interface_view_homes(decision, population, payload, pane)
                      if population is not None else [])
        # A session that belongs to no fleet home gets no fleet row at all.
        unregistered = session_is_unregistered(payload, population, pane)
        # At the terminus and at an ambiguity there is no home to read a
        # roster from, so the word takes the row's place.
        line = render_home_terminus(decision, color=color)
        if unregistered and line is None:
            return []
        if view_homes:
            return list(render_interface_rows(view_homes, color=color, lead=line))
        if line is None:
            # `fleet.FLEET_HOME` is read TWICE here and both reads must see the
            # same value: `status_snapshot()` counts that home's workers and
            # `rendered_home_tag` names it.
            line = render_statusline(
                fleet.status_snapshot(), color=color,
                tag=rendered_home_tag(decision, fleet.FLEET_HOME))
        return [line]
    finally:
        fleet.FLEET_HOME = saved_home


def main() -> int:
    """The LIVE statusline: resolve, read and render on every call.

    Kept for `fleet statusline --live` style diagnosis and for the tests that
    pin the render path; the INSTALLED statusline is `fleet_statusline.sh`,
    which only prints what `cache_outputs` rendered (terminal-surface §4.3)."""
    saved_reads = (fleet.read_registry_at, fleet.lookup_home_for_sid)
    try:
        memoize_registry_reads()
        # Claude Code passes a session JSON blob on stdin. Read it in full so
        # the writer never blocks on a full pipe.
        try:
            payload = sys.stdin.read()
        except (OSError, ValueError):
            payload = ""

        # Prefer real UTF-8 output; fall back to ASCII glyphs when the console
        # cannot carry them rather than dying silently.
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except (AttributeError, OSError, ValueError):
            pass

        # THE HOME THE STATUSLINE STARTED IN, captured BEFORE §5 is allowed to
        # move it. See `_legacy_chain_path`.
        launch_home = fleet.FLEET_HOME
        try:
            population = fleet.resolution_population()
        except BaseException:  # noqa: BLE001 -- degrade to the shipped path
            population = None

        # Delegates print above fleet's row, on every path including the
        # terminus; a failing delegate is dropped and never costs fleet's row.
        try:
            for row in _delegate_rows(payload, legacy_home=launch_home):
                if _stdout_can_encode(row):
                    print(row)
        except BaseException:  # noqa: BLE001
            pass

        rows = render_rows(payload, population, os.environ.get("TMUX_PANE"),
                           color=_want_color())
        if rows:
            # render_rows moved and restored the home; the main() contract
            # has always left the resolved home in place for its caller.
            decision = resolve_blob_home(payload, population=population)
            if decision["home"] is not None:
                fleet.FLEET_HOME = decision["home"]
        for row in rows:
            print(row)
    except BaseException:  # noqa: BLE001 -- a statusline never surfaces a traceback
        return 0
    finally:
        # The memo is for this call only: an embedding process (the tests, a
        # diagnosis shell) must not keep the caching wrappers in `fleet`.
        fleet.read_registry_at, fleet.lookup_home_for_sid = saved_reads
    return 0


# --- the cache (terminal-surface §4.3, "one writer, a fork-free reader") ----
#
# Fifteen sessions each running this module every 10 s cost 20-55 % of a CPU
# per run: the interpreter start, `import fleet` and the registry reads, for a
# row that changes only when fleet state changes. So the state changes render
# it. `cache_outputs` renders every row a session on this machine can be shown
# -- one per session id fleet knows, one per registered interface pane, the
# no-sid and the unregistered rows -- and `fleet.refresh_statusline_cache`
# (called when a fleet verb wrote the registry, by every keeper tick, and by
# `fleet init --statusline`) writes them to `fleet.statusline_cache_dir()`. The
# installed statusline is `bin/fleet_statusline.sh`: it picks one file by the
# blob's session id and `$TMUX_PANE` and prints it with shell builtins only.

def cache_key(value) -> str:
    """`value` when it is usable as a cache file name (ASCII letters, digits,
    `-`, `_`), else `""`. The reader applies the same rule to the blob."""
    if not isinstance(value, str):
        return ""
    value = value.strip()
    if (not value or len(value) > 128 or not value.isascii()
            or not all(c.isalnum() or c in "-_" for c in value)):
        return ""
    return value


#: The sid the cache renders the "unregistered" row for: a well-formed id no
#: home holds (the nil UUID is never issued).
UNREGISTERED_PROBE_SID = "00000000-0000-0000-0000-000000000000"


def _home_session_ids(home) -> list:
    """Session ids that can be showing a statusline for this home: every live
    (unarchived) row's current sid, the supervisor claim's sid and the
    registered interface session. Pure reads."""
    sids = []
    ok, _reason, data = fleet.read_registry_at(home)
    if ok:
        for rec in (data.get("workers") or {}).values():
            if (isinstance(rec, dict) and not rec.get("archived_at")
                    and isinstance(rec.get("session_id"), str)):
                sids.append(rec["session_id"])
    saved = fleet.FLEET_HOME
    try:
        fleet.FLEET_HOME = Path(home)
        claim = fleet.read_incarnation()
        if isinstance(claim, dict) and isinstance(claim.get("session_id"), str):
            sids.append(claim["session_id"])
    except BaseException:  # noqa: BLE001
        pass
    finally:
        fleet.FLEET_HOME = saved
    marker = _read_marker(Path(home) / "state" / "interface-session")
    if marker:
        sids.append(marker)
    return sids


def _sid_membership(population) -> dict:
    """{sid: frozenset of listed homes whose registry holds it}, one pass.

    The same membership `fleet.lookup_home_for_sid` tests per sid
    (`fleet._record_sids`, every listed home), computed once for all sids."""
    out = {}
    if population is None:
        return out
    for ident in population.get("homes", ()):
        try:
            ok, _reason, data = fleet.read_registry_at(ident)
        except BaseException:  # noqa: BLE001
            continue
        if not ok:
            continue
        for rec in data["workers"].values():
            try:
                for sid in fleet._record_sids(rec):
                    out.setdefault(sid, set()).add(str(ident))
            except BaseException:  # noqa: BLE001
                continue
    return {sid: frozenset(homes) for sid, homes in out.items()}


def _memoized_snapshots():
    """Patch `fleet.status_snapshot` to compute once per home; returns undo."""
    original = fleet.status_snapshot
    memo = {}

    def status_snapshot(*args, **kwargs):
        key = (str(fleet.FLEET_HOME), args, tuple(sorted(kwargs.items())))
        if key not in memo:
            memo[key] = original(*args, **kwargs)
        return copy.deepcopy(memo[key])

    fleet.status_snapshot = status_snapshot

    def undo():
        fleet.status_snapshot = original
    return undo


def cache_outputs() -> dict:
    """{file name: text} for every row the cached statusline can print.

    Each output exists twice, coloured and `<name>.nocolor` (the reader picks
    by `$NO_COLOR`). `delegates` lists the chained statusline commands, one
    per line. Pure reads: no lock, no probe, no write; never raises out of a
    single session's render (that session's file is simply absent)."""
    saved = (fleet.read_registry_at, fleet.lookup_home_for_sid)
    memoize_registry_reads()
    undo = _memoized_snapshots()
    try:
        try:
            population = fleet.resolution_population()
        except BaseException:  # noqa: BLE001
            population = None
        homes = [fleet.FLEET_HOME]
        if population is not None:
            homes.extend(Path(h) for h in population.get("homes", ()))
        payloads = {"nosid": ("", ""),
                    "unregistered": (json.dumps(
                        {"session_id": UNREGISTERED_PROBE_SID}), "")}
        sids, interface_sids, seen_homes = [], set(), set()
        for home in homes:
            ident = str(home)
            if ident in seen_homes:
                continue
            seen_homes.add(ident)
            try:
                sids.extend(_home_session_ids(home))
                marker = _read_marker(Path(home) / "state" / "interface-session")
                if marker:
                    interface_sids.add(marker)
                pane = _pane_id(_read_marker(Path(home) / "state" / "interface-pane"))
                if pane:
                    payloads["pane-" + pane[1:]] = (
                        json.dumps({"session_id": marker}) if marker else "", pane)
            except BaseException:  # noqa: BLE001 -- one home never costs the rest
                continue
        # A sid's row depends on it only through which listed homes hold it
        # (§5's lookup) and whether it is a registered interface. Sids that
        # agree on both render identically, so each group renders ONCE, through
        # the real path, from one representative: the lookup is a scan of every
        # record per sid, and hundreds of sids made that quadratic.
        members = _sid_membership(population)
        groups = {}
        for sid in sids:
            key = cache_key(sid)
            if not key:
                continue
            signature = (sid if sid in interface_sids
                         else members.get(sid, frozenset()))
            groups.setdefault(signature, []).append(key)
        for signature, keys in groups.items():
            payloads["sid-" + keys[0]] = (
                json.dumps({"session_id": keys[0]}), "")
        out = {}
        for name, (payload, pane) in payloads.items():
            for suffix, color in (("", True), (".nocolor", False)):
                try:
                    rows = render_rows(payload, population, pane, color=color)
                except BaseException:  # noqa: BLE001
                    continue
                out[name + suffix] = "".join(row + "\n" for row in rows)
        for keys in groups.values():
            for key in keys[1:]:
                for suffix in ("", ".nocolor"):
                    if "sid-" + keys[0] + suffix in out:
                        out["sid-" + key + suffix] = out["sid-" + keys[0] + suffix]
        try:
            commands = [c for c in _load_delegates(fleet.FLEET_HOME)
                        if "\n" not in c and "\r" not in c]
        except BaseException:  # noqa: BLE001
            commands = []
        out["delegates"] = "".join(c + "\n" for c in commands)
        return out
    finally:
        undo()
        fleet.read_registry_at, fleet.lookup_home_for_sid = saved


if __name__ == "__main__":
    sys.exit(main())
