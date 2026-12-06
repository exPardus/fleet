"""The two round-7 defect pins the operator made CONDITIONS of the multi-fleet
ratification (`docs/OPERATOR-GATES.md`, 2026-07-30):

    "build slices 0/a-e with the round-7 defect pins (the silently-dropped
     `['--fleet-home','H','autoclean']` flag; `doctor --repair` absent from
     every destructive enumeration) as slice conditions"

BOTH CLAIMS WERE RE-MEASURED BEFORE BEING PINNED, AND BOTH NEEDED CORRECTING.
The corrections are the reason this file exists in the shape it does; read them
before trusting either name.

--- B1: the flag is NOT silently dropped today. It is a usage error. ----------

`docs/specs/multi-fleet.md` §5 calls this a "Shipped-defect slice condition
(rb7 C-2, measured both interpreters)" and says `['--fleet-home','H',
'autoclean'] -> None` **today**. Driven against `build_parser()` at `09995f9`:

    py -3.13 / py -3.10, both identical:
      ['--fleet-home', 'H', 'autoclean'] -> SystemExit(2)
          "fleet: error: argument command: invalid choice: 'H'"
      ['autoclean', '--fleet-home', 'H'] -> fleet_home='H'

There is no global `--fleet-home`: `autoclean` is the ONLY one of the 32
subparsers that defines it (census in `test_autoclean_is_the_only_verb_
defining_the_flag`), and the top-level parser defines no options at all beyond
`-h/--help`. A flag argparse never heard of cannot be clobbered by a namespace
copy -- argparse refuses the whole invocation instead.

So the defect is **LATENT, not shipped**: it is created by the act of promoting
`--fleet-home` to a global **argparse option** (Sequencing slice (a)) while
`autoclean` keeps its own. The clobber itself is real and is measured here on a
synthetic parser rather than asserted, because that measurement is the entire
justification for the lint below.

NOT EVERY PROMOTION TAKES THAT ROUTE, and the sentence above said "global flag"
until 2026-08-06, which read as though every one did. MEASURED at slice a2's tip
`39f84d0` (built, and NOT an ancestor of `main` at the time of writing): a2 made
`--fleet-home` global by consuming the token in `main()` BEFORE the parser runs.
Its top-level parser still declares only `-h/--help` and `autoclean` is still the
only verb defining the flag, so a2 creates no second dest and no clobber. The
latent defect is specific to the argparse route; a future slice can still take
it, which is why the lint stays.

WHY A LINT AND NOT A FIX. There is nothing to fix in slice 0 -- manufacturing
the defect in order to fix it would be worse than the defect. What slice 0 owes
the ratification is that slice (a) **cannot land the clobbering shape silently**,
which is what `test_no_subparser_redefines_a_top_level_dest` does. The spec's own
remedy sentence ("share one parser object or reconcile the two dests explicitly")
is exactly what that lint enforces, one slice early.

AND THE CHOICE THE BRIEF ASKED FOR, MADE DELIBERATELY: given a global flag and a
verb-local one, the fix is to **reconcile the dests, never to let the global
value survive by luck of position**. §5's resolution order makes `--fleet-home`
step 1, "applied in `main()` before dispatch" -- a value that depends on which
side of the verb the operator typed it cannot be step 1 of a resolution order.
The lint therefore bans the collision outright rather than pinning one winning
position, because a silently-ignored home selector is how a destructive verb
runs in the wrong fleet, and "worse than one that errors" is a floor, not the
target.

--- B2: `doctor --repair` is absent from ONE enumeration, not from every one ---

Census taken 2026-07-31 over the whole repo (`grep -rn 'doctor --repair'`, then
every list-shaped verb enumeration). It is ALREADY PRESENT in:

  * `docs/specs/multi-fleet.md` §5 verb-effect table -- destructive row, cited
    to rb7 C-3. The ratified spec is not missing it.
  * `tests/test_view_quarantine.py::test_no_read_only_grant_pre_approves_the_
    repair_flag` (+ its seed) -- enumerates the flag against all five read-only
    commands via the measured `allowed-tools` matcher.
  * `tests/test_view_quarantine.py::test_no_read_only_command_inline_execs_
    repair` (+ its seed) -- the inline-exec mechanism.

It is genuinely ABSENT from `tests/test_terminal_surface.py::TestCommandFiles.
DESTRUCTIVE_VERBS`, which `docs/reviews/ULTRAREVIEW-2026-07-30.md` P1-3 named
and which was not closed when the two `test_view_quarantine` guards landed. That
one gap is real and is closed in the same commit as this file.

AND THE MISS-THE-NEXT-SITE CHECK, run because this project's named recurring
defect is an inherited enumeration smaller than reality: `DESTRUCTIVE_VERBS` was
missing FOUR of the ratified destructive class, not one -- `archive`,
`autoclean`, `doctor --repair` and `sup-handoff-abort`. Fixing only the reported
site would have reproduced the miss three times over. That is what
`test_every_ratified_destructive_verb_reaches_the_read_only_grant_lint` measures,
and it is the assertion that went RED before the fix.

TWO ENUMERATIONS ARE DELIBERATELY NOT EDITED, and this is a finding, not an
oversight:

  * `tests/test_supervisor_gate.py::GATED_VERBS` / `fleet.GATE_VERBS_ACCEPTING_
    NONCE` are the claim-nonce §7 mutating-lifecycle taxonomy. Adding `doctor`
    there would arm the supervisor gate on a diagnostic verb and require it to
    declare `--nonce` -- a live behaviour change to a RATIFIED section that the
    2026-07-30 ruling does not mention. A builder does not ratify that.
  * `tests/test_terminal_surface.py::MUTATING_COMMANDS` enumerates `commands/
    *.md` FILES, and `doctor.md` is a read-only slash command that cannot reach
    `--repair` (pinned above). Moving it would break
    `test_every_expected_command_exists` and would be false besides.
"""
import argparse
import importlib.util
import re
from pathlib import Path

import pytest

import fleet

REPO = Path(__file__).resolve().parents[1]


def _sibling(name):
    """Import a sibling test module by path, so this pin does not depend on
    pytest's sys.path insertion order or on collection order."""
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parent / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _subparsers_action(parser):
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return action
    raise AssertionError("build_parser() has no subparsers action")


def _verbs():
    return dict(_subparsers_action(fleet.build_parser()).choices)


def _option_strings(parser):
    out = set()
    for action in parser._actions:
        out.update(action.option_strings)
        if isinstance(action, argparse._SubParsersAction):
            for child in action.choices.values():
                out.update(_option_strings(child))
    return out


def _dests(parser):
    out = set()
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for child in action.choices.values():
                out |= _dests(child)
        out.add(action.dest)
    out.discard("help")
    return out


# ---------------------------------------------------------------------------
# B1 -- the global-position flag
# ---------------------------------------------------------------------------

class TestGlobalPositionFleetHome:
    def test_autoclean_and_watch_are_the_only_verbs_defining_the_flag(self):
        """The census the brief asked for, DERIVED rather than listed: fixing
        only the site that was reported is how this project reproduces a miss at
        the next site, so the population is measured every run."""
        defining = sorted(verb for verb, sp in _verbs().items()
                          if "--fleet-home" in _option_strings(sp))
        assert defining == ["autoclean", "watch"], (
            f"verbs defining --fleet-home: {defining}. If this grew, a second "
            f"verb-local copy landed, or slice (a) promoted the flag BY ADDING "
            f"A TOP-LEVEL ARGPARSE OPTION; either way re-read the collision "
            f"lint below before proceeding. Do NOT read the converse: this "
            f"census staying at ['autoclean', 'watch'] is not evidence the flag is "
            f"unpromoted. MEASURED at slice a2's tip 39f84d0 -- a2 made the "
            f"flag global by consuming the token in `main()` BEFORE the parser "
            f"runs, and this census is unchanged there.")

    def test_the_top_level_parser_defines_no_fleet_home_flag_today(self):
        """The load-bearing half of the correction. `--fleet-home` is verb-local
        IN ARGPARSE, so there is no global value for a subparser namespace to
        clobber -- the clobber needs two dests and there is only one.

        "Verb-local" is a claim about the PARSER and must not be read as a claim
        about the operator-visible CLI, because the two can already come apart.
        MEASURED at slice a2's tip `39f84d0`: `--fleet-home` is global in every
        operator-visible way there (accepted in both positions, and
        `build_parser()`'s own epilog opens *"global: --fleet-home <PATH>"*)
        while this assertion still holds, because a2 consumes the token in
        `main()` instead of adding a top-level option. At `bc1ad91` -- where a2
        has NOT landed -- both readings agree and both are true."""
        top = fleet.build_parser()
        top_opts = {o for a in top._actions
                    if not isinstance(a, argparse._SubParsersAction)
                    for o in a.option_strings}
        assert "--fleet-home" not in top_opts

    @pytest.mark.parametrize("argv,expected", [
        (["--fleet-home", "H", "autoclean"], "usage-error"),
        (["autoclean", "--fleet-home", "H"], "H"),
    ])
    def test_the_PARSER_refuses_the_global_position_and_accepts_the_verb_local(
            self, argv, expected, capsys):
        """WHAT LAYER THIS BINDS: `build_parser().parse_args()`, and only that.
        The name says PARSER because the two layers can disagree, and a name is
        read more often than a docstring.

        What the parser does, on this interpreter, both floors: the global
        position is refused with exit 2, not silently dropped -- which is the
        correction to the spec's `['--fleet-home','H','autoclean'] -> None
        today`.

        WHAT THE CLI DOES, which is a different question with a different
        answer depending on the tree, all three MEASURED on 2026-08-06:

          * at `bc1ad91` (this branch) and at `main` `b431a46` -- whose
            `bin/fleet.py` blobs are IDENTICAL, `e642864` -- the CLI agrees with
            the parser: `fleet --fleet-home <H> home` exits 2, because nothing
            consumes the token before `parse_args`.
          * at slice a2's tip `39f84d0`, which is NOT an ancestor of `main`, it
            does not: both positions return rc 0 and resolve the home, because
            a2's `main()` consumes `--fleet-home` BEFORE the parser runs. The
            assertions below are untouched by that -- the layer they drive
            never sees the token -- so this test stays green while the CLI
            sentence above flips.

        That gap is the point, and it is why the sentences are separated. Gate
        `w45-ga2` §3 read the pre-2026-08-06 docstring -- *"what shipped code
        ACTUALLY does ... the global position is refused"* -- against a2's tree
        and correctly called it false THERE. It was still true here, which is
        why this is a prose repair and not an assertion repair: a claim about
        "shipped code" backed by parser-only evidence is one landing away from
        being false, and the next reader is the one who pays.

        This is also the pin that flips if slice (a) ever promotes the flag the
        OTHER way -- a real top-level argparse option alongside `autoclean`'s.
        Then `--fleet-home H autoclean` starts PARSING and yields None, which is
        the clobber. a2 did not take that route; a future slice still can."""
        parser = fleet.build_parser()
        if expected == "usage-error":
            with pytest.raises(SystemExit) as exc:
                parser.parse_args(argv)
            assert exc.value.code == 2
            assert "invalid choice: 'H'" in capsys.readouterr().err
        else:
            assert parser.parse_args(argv).fleet_home == expected

    def test_the_clobber_is_real_on_this_interpreter(self):
        """MEASURED, not inherited. rb7 C-2's mechanism, reproduced on a
        synthetic parser: once a global and a subparser share a dest, argparse's
        namespace copy writes the subparser's default over the already-parsed
        global value -- and only for the verb that re-defines it.

        Both floors agree; this test is what proves that, since it runs on both.
        Without this, the lint below is a rule with no measured reason."""
        p = argparse.ArgumentParser(prog="fleet")
        p.add_argument("--fleet-home", dest="fleet_home", default=None)
        sub = p.add_subparsers(dest="command", required=True)
        redefines = sub.add_parser("autoclean")
        redefines.add_argument("--fleet-home", dest="fleet_home", default=None)
        sub.add_parser("clean")

        assert p.parse_args(["--fleet-home", "H", "autoclean"]).fleet_home is None, (
            "argparse no longer clobbers a global dest from a subparser default "
            "-- the lint below may be obsolete; re-derive it before deleting it")
        assert p.parse_args(["--fleet-home", "H", "clean"]).fleet_home == "H"
        assert p.parse_args(["autoclean", "--fleet-home", "H"]).fleet_home == "H"

    def test_no_subparser_redefines_a_top_level_dest(self):
        """THE PIN. A dest owned by the top-level parser and re-defined by any
        verb is silently position-dependent, and §5 step 1 requires
        `--fleet-home` to be resolved in `main()` before dispatch -- a value that
        depends on which side of the verb it was typed cannot be step 1.

        IT USED TO BE A NEGATIVE OVER AN EMPTY SET, and slice a1 fixed that
        without shipping a2's flag. The top-level parser declares no OPTIONS, so
        the set this iterated was literally empty and the assertion could not
        fail for any parser whatsoever. But the top level does own one dest --
        `command`, the subparsers action's own -- and it was being excluded by
        the very `isinstance` filter that skips the subparsers ACTION. The
        collision it hides is real and measured on both floors
        (`test_the_command_dest_clobber_is_real_on_this_interpreter`): a verb
        that defines `dest="command"` overwrites the verb NAME with its own
        default, `main()`'s dispatch chain sees `args.command is None`, and the
        verb becomes unreachable through its own flag.

        So the set is non-empty TODAY, over all shipped verbs, and it grows
        again the moment a2 promotes `--fleet-home`. Both readings of the
        round-7 condition are served by one assertion."""
        top = fleet.build_parser()
        top_dests = {a.dest for a in top._actions
                     if not isinstance(a, argparse._SubParsersAction)} - {"help"}
        top_dests |= {a.dest for a in top._actions
                      if isinstance(a, argparse._SubParsersAction)} - {"help"}
        assert top_dests, (
            "the top-level parser owns no dests at all, so this assertion is "
            "vacuous -- the subparsers action's own dest should be in here")
        offenders = {verb: sorted(_dests(sp) & top_dests)
                     for verb, sp in _verbs().items() if _dests(sp) & top_dests}
        assert not offenders, (
            f"these verbs re-define a global dest and will silently clobber it "
            f"in global position: {offenders}. Share one parser object or "
            f"reconcile the dests explicitly (multi-fleet.md §5); do NOT pin a "
            f"winning position -- a home selector that depends on argv order is "
            f"how a destructive verb runs in the wrong fleet.")

    def test_the_command_dest_clobber_is_real_on_this_interpreter(self):
        """MEASURED, not asserted -- the reason `command` belongs in the set
        above. The subparsers action sets the verb name on the namespace FIRST
        and the subparser's namespace copy runs SECOND, so a verb that owns the
        same dest overwrites the verb name with its own default.

        Both floors agree; this test is what proves that, since it runs on both.
        The consequence in this CLI specifically: `main()` dispatches on
        `args.command`, so the verb would fall through every arm and exit 2 with
        *"unknown command None"* -- a subcommand made unreachable by one of its
        own flags."""
        p = argparse.ArgumentParser(prog="fleet")
        sub = p.add_subparsers(dest="command", required=True)
        collides = sub.add_parser("go")
        collides.add_argument("--command", dest="command", default=None)
        sub.add_parser("clean")

        assert p.parse_args(["go"]).command is None, (
            "argparse no longer lets a subparser clobber the subparsers "
            "action's own dest -- re-derive the lint above before trusting it")
        assert p.parse_args(["clean"]).command == "clean"

    def test_the_seed_the_detector_can_see_a_command_dest_collision(self, monkeypatch):
        """THE SECOND SEED, for the half of the detector that is live TODAY.
        `test_the_seed_the_collision_detector_can_see_a_collision` plants a
        top-level argparse `--fleet-home` -- the shape a promotion COULD take,
        and the one a2 measurably did not (see that seed's own note). This one
        plants the shape a1 can already reach: a shipped verb growing a
        `--command` flag.

        Both seeds matter, because they exercise different halves of the derived
        set and either half can rot to empty on its own."""
        real = fleet.build_parser

        def planted():
            p = real()
            _subparsers_action(p).choices["status"].add_argument(
                "--command", dest="command", default=None)
            return p

        monkeypatch.setattr(fleet, "build_parser", planted)
        with pytest.raises(AssertionError, match="status"):
            TestGlobalPositionFleetHome().test_no_subparser_redefines_a_top_level_dest()

    def test_the_seed_the_collision_detector_can_see_a_collision(self, monkeypatch):
        """The lint above is a negative over a derived set -- the shape that
        passes vacuously when the derivation rots. Plant the collision shape and
        prove the detector still says yes.

        TENSE REPAIRED 2026-08-06: this said *"the exact shape slice (a) is
        about to build"*. Slice a2 has since been built and DECLINED it --
        MEASURED at `39f84d0`, the top-level parser's option strings are
        `['--help','-h']` and `autoclean` is still the only verb defining
        `--fleet-home`, because a2 made the flag global in `main()` rather than
        in the parser. So this is no longer a prediction about a pending slice;
        it is the shape any FUTURE promotion through argparse would take, and
        the seed is unchanged and still load-bearing either way."""
        real = fleet.build_parser

        def planted():
            p = real()
            p.add_argument("--fleet-home", dest="fleet_home", default=None)
            return p

        monkeypatch.setattr(fleet, "build_parser", planted)
        with pytest.raises(AssertionError, match="autoclean"):
            TestGlobalPositionFleetHome().test_no_subparser_redefines_a_top_level_dest()


# ---------------------------------------------------------------------------
# B2 -- the destructive enumerations
# ---------------------------------------------------------------------------

SPEC = REPO / "docs" / "specs" / "multi-fleet.md"

# Transcribed from the RATIFIED §5 verb-effect table. Keys are the table's own
# tokens, flag included where the table carries one -- `doctor` is ordinary and
# `doctor --repair` is destructive, and a verb-only key cannot say that.
#
# THE 2026-08-05 §5-CRITERION RULING IS LANDED HERE, IN THE SAME COMMIT AS THE
# SPEC EDIT IT TRANSCRIBES. `TestRatifiedTableIsTranscribedFaithfully` re-reads
# ALL THREE of the spec's rows, so moving any of these tuples without the spec --
# or the spec without the tuple -- goes RED in one direction or the other. That
# coupling is the reason `w42/mf5-verbs` was RED at its own tip: it edited the
# row and not this file, and disclosed that rather than routing around it.
#
# "ALL THREE" IS TRUE AS OF 2026-08-06 AND WAS NOT BEFORE. Until then the class
# read `| **destructive** |` and only that row, while this comment sat above all
# three tuples -- so a reader carried its promise onto two tuples it did not
# cover. `w44-gs5`'s mutant M5 measured the cost: `wait` moved between the
# spec's ORDINARY and DISRUPTIVE rows with the tuples untouched, and 245 tests
# across both pin files plus 232 across the other five files that read
# `multi-fleet.md` stayed green.
#
# Where the seventeen names went (all four sub-rulings AS RECOMMENDED,
# `docs/OPERATOR-GATES.md` first settled entry):
#   * eleven by `w42/mf5`'s own derivations, landing under its gate;
#   * `wait` -> ORDINARY by B3, which also wrote the ground that separates it
#     from `release` into §5 (their effect-site sets are byte-identical, so
#     set-equality selected ordinary AND disruptive at once and could not pick);
#   * `sup-spawn` -> DESTRUCTIVE by E1 (the dispatch is the act). ITS
#     CLASSIFICATION IS THE HAND-MAINTAINED THING -- no static walk over
#     `bin/fleet.py` can derive `sup-spawn = destructive` from its effect sites,
#     so a ruling had to supply it, and that is the accepted cost the operator
#     ruled. Its ENTRIES are backstopped like every other name here: an earlier
#     version of this comment said the lint entry was the unbacked thing, and
#     that was a level off. Dropping `sup-spawn` from either this tuple or from
#     `DESTRUCTIVE_VERBS` goes RED naming it. What no test can check is whether
#     the ruling itself is right.
#   * `sup-checkpoint`, `sup-release` -> DESTRUCTIVE by E2 (an irreversible
#     append is an irreversible effect), E3 collapsing into it.
#
# THE 2026-08-08 E2/homes RULING IS LANDED HERE TOO, same coupling, same commit
# as its spec edit: *"Split the verb. Reading `fleet homes` stays ORDINARY;
# `--add`/`--retire` become DESTRUCTIVE."* `homes` therefore LEAVES
# `RATIFIED_ORDINARY` and arrives in the destructive tuple as its two FLAGGED
# tokens -- the `doctor --repair` shape, not a second row. The bare read is
# ordinary via `fleet.VERB_EFFECT_RESIDUAL`, because a verb named by two rows is
# what `test_no_verb_IS_NAMED_BY_TWO_spec_rows` exists to stop.
#
# THE 2026-08-10 E2/init RULING LANDS THE SAME WAY, in the same commit as its own
# spec edit and as slice (b)'s verb: *"split `init` the same way. `init --home`
# is a second writer of the same machine-global `fleet-homes.list` whose append
# E2 already ruled irreversible."* So `init` LEAVES `RATIFIED_ORDINARY` and
# arrives here as ONE flagged token. The operator ruled the SHAPE as well as the
# tier, and named the failure direction that decides it: the flagged-token form
# *"fails SAFE (drop the flagged tokens and the verb is unclassified, hence
# destructive) where the naive two-row form fails OPEN"*.
RATIFIED_DESTRUCTIVE = ("clean", "archive", "autoclean",
                        "doctor --repair", "sup-handoff-abort",
                        # [w42/mf5], landed under the same ruling
                        "sup-boot", "sup-handoff-begin", "sup-handoff-complete",
                        "sup-decision --clear",
                        # [w43/s5] E1, then E2/E3
                        "sup-spawn", "sup-checkpoint", "sup-release",
                        # [w176] releases a claim and tombstones its old holder
                        "sup-retire-legacy",
                        # [w47/homes] E2/homes split, operator 2026-08-08
                        "homes --add", "homes --retire",
                        # [w59/inithome] E2/init split, operator 2026-08-10
                        "init --home", "journal-roll", "relay-ack")
RATIFIED_DISRUPTIVE = ("kill", "interrupt", "send", "respawn", "release",
                       "resume-limited", "sup-heartbeat", "interface-register",
                       # [w402/abandon-verb] registry-only lane_state write
                       "abandon")
RATIFIED_ORDINARY = ("spawn", "status", "peek", "result", "pr-poll",
                     "home", "knowledge", "attach", "wait", "sup-status",
                     "sup-context", "sup-guard", "q", "index",
                     # [w110/peer-messaging] read-only, like `result`
                     "address", "watch",
                     # [w130/mail-verify] file-only authenticated-mail view
                     "mail")

# Named by the ratified table but NOT YET BUILT. Kept separate so the "the table
# cites no dead verb" pin cannot be satisfied by an unbuilt name.
#
# `homes` LIVED HERE UNTIL SLICE a1 BUILT IT (2026-08-05) and moved, in the same
# commit as the verb, to `RATIFIED_ORDINARY`, because §5's table then classified
# `homes --add/--retire` as *"ordinary (list-reversible)"*. THAT ROW WAS
# OVERTURNED on 2026-08-08 (the E2/homes ruling) and `homes` has moved again, to
# the destructive tuple as two flagged tokens. The point the original note was
# making survives the move and is the reason it is kept: the SPEC ROW is the
# authority for where a verb goes, not this file.
#
# WHAT ACTUALLY CAUGHT THE STALENESS, measured before the move rather than
# assumed: with `homes` shipped and this tuple untouched,
# `test_every_shipped_verb_is_classified_or_declared_unclassified` went RED --
# *"these verbs have no effect disposition: ['homes']"*. The pin that reads like
# it should have caught it, `test_the_ratified_table_cites_no_verb_that_does_not_
# exist`, did NOT and structurally cannot: it computes
# `cited - set(_verbs()) - set(RATIFIED_BUT_UNBUILT)`, so every entry in this
# tuple is subtracted straight back out and the tuple is invisible to it in both
# directions. That is worth knowing before anyone leans on it for the next
# unbuilt verb -- `TestRatifiedButUnbuiltIsWatchedBySomething` below pins which
# assertion is actually load-bearing here.
RATIFIED_BUT_UNBUILT = ()

# Verbs `build_parser()` ships that the RATIFIED table classifies nowhere.
#
# THIS IS A FINDING, DELIBERATELY NOT A CLASSIFICATION. It held seventeen names
# because the spec's own closing paragraph says the table "rows are drafted
# against wave-26-era shipped verbs", and assigning a tier is a spec edit on a
# ratified section -- the operator's, not a builder's. So they were recorded here
# rather than guessed at, and that is exactly how they came to be ruled: the
# 2026-08-05 §5-criterion gate is the escalation this tuple existed to force.
#
# IT IS EMPTY NOW, AND EMPTY IS A REAL STATE, NOT A ROTTED ONE. All seventeen
# were classified by `w42/mf5` plus the four sub-rulings; the census closes
# exactly (re-measured at the w47/homes landing tree: 33 shipped verbs, and 13
# destructive + 7 disruptive + 13 ordinary FIRST-tokens = 33, no verb in two
# rows. The destructive tuple holds 14 TOKENS but 13 first-tokens, because
# `homes --add` and `homes --retire` are two tokens for one verb; before the
# E2/homes ruling moved `homes` across it read 12 + 7 + 14).
#
# The pin's value is the SHAPE, not the contents: a verb added tomorrow is in
# neither the table nor this list, so it goes RED until someone dispositions it.
# That is the "cannot pass silently" the ratification asked for, and with this
# tuple empty `test_every_shipped_verb_is_classified_or_declared_unclassified`
# is now the ONLY thing standing between a new verb and a silent landing --
# there is no longer a second place a name could be parked. Its seed
# (`test_the_seed_a_new_verb_with_no_disposition_is_caught`) is what proves it
# still fires; do not delete that seed to save a test.
#
# IT IS NON-EMPTY AGAIN AS OF 2026-09-09 (w58/notify), AND THIS IS THE SHAPE
# WORKING, NOT ROT. `fleet sup-notify` shipped in that branch. Its tier is a
# ratified-section edit to `docs/specs/multi-fleet.md` §5 that only the
# operator may make, and this file's own refusal message names exactly this
# tuple as the alternative: *"or record them in
# UNCLASSIFIED_BY_THE_RATIFIED_TABLE with the reason. Do not guess a tier."*
# So the tier is NOT guessed here.
#
# WHAT IT COSTS UNTIL THE OPERATOR RULES, MEASURED RATHER THAN ASSUMED: a verb
# in no row is `"destructive"` by `fleet.verb_effect_tier`'s own unknown-verb
# default, so in an ARMED multi-fleet population resolved via env/legacy,
# `sup-notify` requires the explicit `--fleet-home` flag. That is the fail-safe
# direction §5 names and it is strictly the SAFE error for this verb; the cost
# is one extra flag on a machine that has more than one fleet home, which this
# one does not (a single home, so the guard is not even armed).
#
# THE CANDIDATE TIER, PRICED SO THE RULING IS CHEAP AND NOT SO THE RULING IS
# PRE-EMPTED. Its irreversible effects in the WRONG home are (a) one
# `write_incarnation` on that home's supervisor claim -- the §6.6 restamp and
# a possible pending acknowledgment, the same write `sup-heartbeat` makes, and
# `sup-heartbeat` is DISRUPTIVE -- and (b) one line typed into a tmux window,
# which is not a home-scoped effect at all (the target is a `--tmux-session` /
# `--window` pair, not a path under the home). It dispatches nothing, steers
# no worker, and appends to no journal, which is what put `sup-checkpoint` and
# `sup-spawn` in DESTRUCTIVE. So DISRUPTIVE is the shape the derivation
# suggests. It is written here as a recommendation for the operator, in the
# tuple that exists to force that escalation -- not as a classification.
# `fleet land` joined this tuple on 2026-09-11 (w78/fleet-land) for the same
# reason and by the same route: its tier is a ratified-section edit only the
# operator may make, so it is escalated here rather than guessed.
#
# WHAT IT COSTS UNTIL THE OPERATOR RULES: nothing. An unclassified verb is
# `"destructive"` by `fleet.verb_effect_tier`'s unknown-verb default, and that
# is very likely where this verb belongs anyway, so the fail-safe default and
# the candidate tier point the same way.
#
# THE CANDIDATE TIER, PRICED. `land` holds no claim, writes nothing under any
# fleet home, dispatches nothing and steers no worker -- it touches no
# home-scoped path at all, which is what would ordinarily argue for ORDINARY.
# But it commits on a lane branch and REBASES it, and a rebase rewrites branch
# history: the one effect it has is irreversible and is the kind §5 calls
# destructive. It is written here as a recommendation, not a classification.
# `brief` is a repository-only renderer: it reads a task and product.md but
# neither dispatches nor mutates fleet state. Its tier remains operator-owned;
# this explicit entry prevents the new leaf from guessing a §5 classification.
# `lane-done` is an internal Stop bridge with a mailbox append and possible
# supervisor wake. The ratified table predates it; keep the fail-safe unknown
# tier until the operator assigns its cross-home effect class.
# `stream-recover` (w489) is the StopFailure bridge, the same family as
# `lane-done`: it may fork-steer the dead lane, append mail and wake the
# supervisor. It waits here under the same fail-safe unknown tier.
# `sup-reconcile` (w103) resumes a native Codex supervisor thread after a host
# restart. Its effects are not one obvious class: it writes the home's
# supervisor claim (the `sup-heartbeat` shape, DISRUPTIVE), may start the
# home's Codex host through `CodexHostClient.ensure`, and may finalize a
# releasing claim to `released`, which is terminal. The tier is operator-owned,
# so it waits here under the fail-safe unknown-verb default (`destructive`).
# `codex-respond` is provider-specific direction; keep the fail-safe unknown
# tier until the operator adds it to the ratified §5 table.
# `codex-decline-fixed`, `codex-reobserve-active` and `codex-settle-preaccept`
# (w300 Codex recovery verbs) are the same family as `codex-respond` and wait
# here for the same reason: the ratified §5 table is operator-owned. Their real
# effects, read from the code rather than guessed: `codex-decline-fixed` sends
# one pinned decline of a supervisor callback to the old host (a provider
# mutation); `codex-reobserve-active` writes the worker row and one event after
# an exact read-only provider observation (no turn started); and
# `codex-settle-preaccept` settles a worker row and its operation journal
# without dispatch or replay. All three write home-scoped state and all three
# refuse without an explicit `--fleet-home`, so the unknown-verb default
# (`destructive`) is the safe tier and, for a wrong-home write, the right one.
# `codex-settle-rejected` (w334) is the same family: it settles a frozen worker
# row proved rejected before acceptance (restores claimed mail, clears the
# reservation) without a provider mutation, and refuses without an explicit
# `--fleet-home`; it waits here under the same fail-safe default.
# `codex-recover-failed-client` (PR #44) stages exact host recovery: it can
# shut down and reboot the home's Codex host and rebind a worker thread, so it
# waits here under the fail-safe default. `mailman` (PR #48) appends sorted
# mail digests and a cursor in the home and refuses without an explicit
# `--fleet-home`; its tier is operator-owned and waits here too.
# `spec` (SDD gate, SPEC §17a) writes a campaign spec under `state/specs/`
# (new, accept) or a verify stamp under `state/spec-verify/`; it dispatches
# nothing and steers no worker. Its tier is operator-owned and waits here
# under the fail-safe `destructive` default.
# `msg` (docs/specs/messaging.md, plan PR 2) writes envelopes into the home's
# message spool and moves them between spool states (`ack`); it dispatches and
# steers nothing and wakes nothing yet. Its tier is ruled per subcommand
# (messaging §13) and carried by `fleet.VERB_EFFECT_SUBCOMMANDS`, so the verb
# stays out of the flat tuples and is listed here only as unclassified by the
# ratified table.
# `exclusive` serialises one box-wide heavy command behind a machine lock and
# runs the command it is given; it writes nothing in a fleet home. Its tier is
# operator-owned and waits here under the fail-safe `destructive` default.
UNCLASSIFIED_BY_THE_RATIFIED_TABLE = ("sup-notify", "wave-close", "land", "brief",
                                     "lane-done", "stream-recover",
                                     "sup-reconcile", "codex-respond",
                                     "codex-decline-fixed",
                                     "codex-reobserve-active",
                                     "codex-settle-preaccept",
                                     "codex-settle-rejected",
                                     "codex-recover-failed-client", "mailman",
                                     "spec", "msg", "exclusive")


def _classified_verbs():
    tokens = RATIFIED_DESTRUCTIVE + RATIFIED_DISRUPTIVE + RATIFIED_ORDINARY
    return {t.split()[0] for t in tokens}


# The three tuples keyed by the effect class §5's own row label spells.
RATIFIED_ROWS = {
    "destructive": RATIFIED_DESTRUCTIVE,
    "disruptive": RATIFIED_DISRUPTIVE,
    "ordinary": RATIFIED_ORDINARY,
}

# Where a tuple entry and the spec's token for the same verb legitimately
# differ, DECLARED rather than normalised away.
#
# Normalising (comparing first tokens only) would have made all three rows
# compare cleanly in one line, and would have thrown away the flag distinction
# that is the whole reason `doctor --repair` is a destructive entry while bare
# `doctor` is not -- `test_the_repair_flag_is_carried_as_the_flagged_spelling`
# below depends on that distinction being real. So the comparison stays on FULL
# tokens and every divergence is written down; `test_every_declared_divergence_
# is_LIVE` is what stops one appearing here silently or outliving the spec text
# it points at.
#
# IT IS EMPTY AS OF THE 2026-08-08 E2/homes RULING, and empty is a real state
# here for a readable reason. The single entry (measured at 238a4778 as the only
# one) was `"homes": "homes --add/--retire"`, and its stated ground was that
# *"`homes` has no destructive form to distinguish it from -- unlike `doctor`"*.
# The ruling gave it exactly that destructive form. `homes` now carries its
# flags in the tuple the way `doctor --repair` always has, so the tuple token
# and the spec token are the same string and there is nothing left to declare.
#
# An empty dict makes `test_every_declared_divergence_is_LIVE` VACUOUS -- it
# loops over the entries -- so `test_the_seed_a_dead_divergence_is_caught` is
# what proves the loop still fires. Do not delete that seed to save a test:
# this file says the same thing about the same shape three tuples above.
SPEC_TOKEN_FOR = {}


def _spec_row(effect):
    """§5's row for one effect class, as raw text. Exactly one must match."""
    rows = [ln for ln in SPEC.read_text(encoding="utf-8").splitlines()
            if ln.startswith(f"| **{effect}**")]
    assert len(rows) == 1, (
        f"§5's {effect} row is not where this pin looks -- found {len(rows)}")
    return rows[0]


def _spec_row_tokens(effect):
    """Backticked tokens in that row that name a shipped fleet verb.

    Prose spans in the same row (`claude rm`, `state/`, `_confirm_destructive`,
    `supervisor/JOURNAL.md`) do not resolve to a subcommand and drop out.
    """
    verbs = set(_verbs())
    return {t for t in re.findall(r"`([^`]+)`", _spec_row(effect))
            if t.split()[0] in verbs}


def _expected_spec_tokens(effect):
    return {SPEC_TOKEN_FOR.get(t, t) for t in RATIFIED_ROWS[effect]}


class TestRatifiedTableIsTranscribedFaithfully:
    """The constants above are a hand copy of a ratified table, which is the
    shape that rots when the table is edited. These re-read the spec -- ALL
    THREE ROWS since 2026-08-06, because two of them were unread until then and
    `w44-gs5`'s M5 moved a verb between the two nobody was reading.

    Two directions per row, and they are different failures:

      * a verb DROPPED from the spec row while the tuple keeps it -- the
        parametrised membership test, which names the one verb;
      * a verb ADDED to the row, or MOVED into it from another row, while the
        tuples stand -- the set-equality test, which names both sides.

    A move fires both: it is a drop from the row that lost the verb and an
    addition to the row that gained it, so M5 turns three assertions red across
    two rows rather than one.
    """

    @pytest.mark.parametrize(
        "effect,token",
        [(e, t) for e in sorted(RATIFIED_ROWS) for t in RATIFIED_ROWS[e]])
    def test_the_spec_still_lists_each_token_in_its_own_row(self, effect, token):
        wanted = SPEC_TOKEN_FOR.get(token, token)
        assert f"`{wanted}`" in _spec_row(effect), (
            f"`{wanted}` is no longer in §5's {effect} row -- re-transcribe "
            f"RATIFIED_{effect.upper()} from the spec rather than editing this "
            f"list. If it moved to another row, the ruling moved with it.")

    @pytest.mark.parametrize("effect", sorted(RATIFIED_ROWS))
    def test_the_spec_row_names_no_verb_this_file_omits(self, effect):
        named = _spec_row_tokens(effect)
        expected = _expected_spec_tokens(effect)
        assert named == expected, (
            f"§5's {effect} row names {sorted(named)}; this file transcribes "
            f"{sorted(expected)}. Gained: {sorted(named - expected)}; lost: "
            f"{sorted(expected - named)}. The row moved -- re-transcribe.")

    def test_no_verb_IS_NAMED_BY_TWO_spec_rows(self):
        """The move direction, read off the spec alone.

        The two tests above compare each row against its tuple; this one asks
        whether the SPEC is internally consistent, so a verb duplicated into a
        second row is caught even in the window before anyone transcribes it.
        The census in the comment above (13 + 7 + 13 = 33 shipped verbs by
        FIRST token, no verb in two rows) is only true while this holds.

        DISTINCT rows, and it counted TOKENS until the 2026-08-08 E2/homes
        ruling. `homes --add` and `homes --retire` are two tokens for one verb
        in ONE row -- a shape the row had never held, since `doctor --repair`
        and `sup-decision --clear` are one token each -- and the old `list`
        reported `{'homes': ['destructive', 'destructive']}` as a partition
        breach. That was this pin misreading its own question: a verb may be
        spelled by as many flagged tokens as it has destructive flags, and what
        must not happen is those tokens landing in DIFFERENT classes. Collapsing
        to a set of effects asks exactly that and is strictly no weaker -- a
        genuine two-row verb still yields two distinct effects.
        """
        seen = {}
        for effect in sorted(RATIFIED_ROWS):
            for token in _spec_row_tokens(effect):
                seen.setdefault(token.split()[0], set()).add(effect)
        doubled = {v: sorted(rows) for v, rows in seen.items() if len(rows) > 1}
        assert not doubled, (
            f"§5 classifies these verbs in more than one effect row: "
            f"{doubled}. An effect class is a partition -- a verb in two rows "
            f"means whichever row a reader finds first decides how it is "
            f"guarded.")

    @pytest.mark.parametrize("dest_row,ord_row,fires", [
        # the genuine breach: one verb, two DIFFERENT classes
        ("`clean`, `homes --add`", "`status`, `homes`", True),
        # the same verb spelled by two flagged tokens in ONE row -- legal, and
        # what the token-counting version wrongly rejected
        ("`clean`, `homes --add`, `homes --retire`", "`status`", False),
    ])
    def test_the_seed_a_verb_in_two_rows_is_still_caught(
            self, monkeypatch, tmp_path, dest_row, ord_row, fires):
        """Proof that relaxing TOKENS to DISTINCT CLASSES kept the pin's teeth.

        Driven through the real row reader against a planted spec, so both the
        reader and the predicate are exercised. Row 1 must fire; row 2 must not,
        and row 2 is the regression that motivated the change -- a seed that
        only checked the firing direction would have been satisfied by a pin
        that rejects everything."""
        planted = tmp_path / "multi-fleet.md"
        planted.write_text(
            f"| **destructive** — x | {dest_row} |\n"
            f"| **disruptive** — x | `kill` |\n"
            f"| **ordinary** | {ord_row} |\n", encoding="utf-8")
        monkeypatch.setattr(__import__(__name__), "SPEC", planted)
        run = TestRatifiedTableIsTranscribedFaithfully() \
            .test_no_verb_IS_NAMED_BY_TWO_spec_rows
        if fires:
            with pytest.raises(AssertionError, match="homes"):
                run()
        else:
            run()

    def test_every_declared_divergence_is_LIVE(self):
        """`SPEC_TOKEN_FOR` is a hand list too, so it rots the same way.

        A dead entry silently weakens the comparison it exists to keep exact:
        the tuple side would keep substituting a spelling the spec no longer
        uses, and the set-equality test would then fail for a reason nobody can
        read. Both halves are checked -- the key is a real tuple entry, and the
        value is really in the row that entry lives in.
        """
        tuples = {t: e for e in RATIFIED_ROWS for t in RATIFIED_ROWS[e]}
        for token, spelling in SPEC_TOKEN_FOR.items():
            assert token in tuples, (
                f"`{token}` is declared as diverging from the spec but is in "
                f"none of the three tuples -- delete the entry")
            # gpins F2. A divergence may only ADD flags to the tuple's token,
            # never remove them. Without this the dict is a quiet lever that
            # dissolves the distinction full-token comparison exists to keep:
            # declare `"doctor --repair": "doctor"`, collapse §5's row to bare
            # `doctor`, and both spec pins go green -- MEASURED, 271 passed,
            # gpins §6's mutant I3. The dict's declared purpose is SPELLING,
            # and a spelling that drops a flag is a reclassification.
            assert spelling.startswith(token), (
                f"`{token}` -> `{spelling}` REMOVES flags. A divergence may "
                f"only add them; dropping one silently merges two effect "
                f"classes that §5 keeps apart (gpins F2)")
            assert f"`{spelling}`" in _spec_row(tuples[token]), (
                f"`{token}` is declared to appear in §5 as `{spelling}`, and "
                f"the {tuples[token]} row does not contain that -- the spec "
                f"re-spelled it, so re-read the row")

    @pytest.mark.parametrize("planted,match", [
        # a key that is in none of the three tuples -- the dead entry
        ({"obliterate": "obliterate --hard"}, "delete the entry"),
        # a divergence that REMOVES a flag (gpins F2's lever)
        ({"doctor --repair": "doctor"}, "REMOVES flags"),
        # a spelling the row does not actually carry
        ({"clean": "clean --everything"}, "re-read the row"),
    ])
    def test_the_seed_a_dead_divergence_is_caught(self, monkeypatch, planted,
                                                  match):
        """`SPEC_TOKEN_FOR` emptied with the 2026-08-08 E2/homes ruling, and the
        test above is a loop over its entries -- with no entries it asserts
        nothing at all and would stay green through any future rot. This plants
        one entry of each of the three shapes that test rejects and proves each
        still fires, so the loop is known-live while the dict is empty."""
        monkeypatch.setattr(__import__(__name__), "SPEC_TOKEN_FOR", planted)
        with pytest.raises(AssertionError, match=match):
            TestRatifiedTableIsTranscribedFaithfully() \
                .test_every_declared_divergence_is_LIVE()

    def test_all_three_rows_are_found_and_name_verbs(self):
        """Seed. `_spec_row_tokens` returning an empty set for a row would make
        that row's set-equality test assert `set() == set()` the day its tuple
        emptied, and its membership test is parametrised over the tuple, so an
        empty row plus an empty tuple is silently total agreement."""
        for effect in sorted(RATIFIED_ROWS):
            assert _spec_row_tokens(effect), (
                f"§5's {effect} row names no shipped verb -- the reader is "
                f"broken or the row moved, and either way every comparison "
                f"against it is vacuous")
            assert RATIFIED_ROWS[effect], f"RATIFIED_{effect.upper()} is empty"


class TestEveryShippedVerbHasAnEffectDisposition:
    def test_no_verb_is_both_classified_and_declared_unclassified(self):
        overlap = _classified_verbs() & set(UNCLASSIFIED_BY_THE_RATIFIED_TABLE)
        assert not overlap, f"declared unclassified but the table names it: {sorted(overlap)}"

    def test_the_ratified_table_cites_no_verb_that_does_not_exist(self):
        cited = _classified_verbs() | set(RATIFIED_BUT_UNBUILT)
        missing = sorted(cited - set(_verbs()) - set(RATIFIED_BUT_UNBUILT))
        assert not missing, (
            f"§5's verb-effect table classifies verbs `build_parser()` does not "
            f"ship: {missing}")

    def test_every_shipped_verb_is_classified_or_declared_unclassified(self):
        """A new verb lands with no effect tier and this goes RED. That is the
        whole pin: the 2026-07-30 ratification asked that a verb added without an
        effect classification cannot pass silently, and until now nothing in the
        repo enumerated verbs by effect at all."""
        undisposed = sorted(set(_verbs())
                            - _classified_verbs()
                            - set(UNCLASSIFIED_BY_THE_RATIFIED_TABLE))
        assert not undisposed, (
            f"these verbs have no effect disposition: {undisposed}. Classify "
            f"them in `docs/specs/multi-fleet.md` §5's verb-effect table (an "
            f"operator-owned edit to a ratified section) or record them in "
            f"UNCLASSIFIED_BY_THE_RATIFIED_TABLE with the reason. Do not guess "
            f"a tier: a wrong `ordinary` is a destructive verb running unguarded "
            f"in a foreign home.")

    def test_the_seed_a_new_verb_with_no_disposition_is_caught(self, monkeypatch):
        """The assertion above is a negative over a derived set. Plant a new
        subparser -- exactly what a future feature does -- and prove it fires."""
        real = fleet.build_parser

        def planted():
            p = real()
            _subparsers_action(p).add_parser("obliterate")
            return p

        monkeypatch.setattr(fleet, "build_parser", planted)
        with pytest.raises(AssertionError, match="obliterate"):
            TestEveryShippedVerbHasAnEffectDisposition() \
                .test_every_shipped_verb_is_classified_or_declared_unclassified()


class TestRatifiedButUnbuiltIsWatchedBySomething:
    """WHICH ASSERTION ACTUALLY GUARDS `RATIFIED_BUT_UNBUILT`, measured when
    slice a1 emptied it.

    The tuple's own comment said it was kept separate *"so the 'the table cites
    no dead verb' pin cannot be satisfied by an unbuilt name"* -- and that pin
    subtracts the tuple back out of its own comparison, so it is blind to the
    tuple in both directions. When `homes` shipped with the tuple untouched, the
    assertion that went RED was `test_every_shipped_verb_is_classified_or_
    declared_unclassified`. This records that, so the next unbuilt verb is
    entered here knowing what will and will not notice it going stale."""

    def test_a_stale_unbuilt_entry_is_caught_by_the_disposition_pin(self, monkeypatch):
        """Plant the exact state a1 was in before its coupled edit: a verb that
        SHIPS while still being listed as unbuilt and classified nowhere."""
        real = fleet.build_parser

        def planted():
            p = real()
            _subparsers_action(p).add_parser("adopt")
            return p

        monkeypatch.setattr(fleet, "build_parser", planted)
        monkeypatch.setattr(__import__(__name__), "RATIFIED_BUT_UNBUILT", ("adopt",))
        with pytest.raises(AssertionError, match="adopt"):
            TestEveryShippedVerbHasAnEffectDisposition() \
                .test_every_shipped_verb_is_classified_or_declared_unclassified()

    def test_the_dead_verb_pin_is_blind_to_the_tuple_in_both_directions(self):
        """The finding, as an executable statement rather than a comment. If
        someone strengthens `test_the_ratified_table_cites_no_verb_that_does_
        not_exist` so that it DOES see the tuple, this goes RED and the comment
        above it has to be rewritten with it."""
        import test_round7_defect_pins as me
        src = Path(__file__).read_text(encoding="utf-8")
        body = src.split("def test_the_ratified_table_cites_no_verb_that_does_not_exist")[1]
        body = body.split("\n    def ")[0]
        assert "- set(RATIFIED_BUT_UNBUILT)" in body and "| set(RATIFIED_BUT_UNBUILT)" in body, (
            "the dead-verb pin no longer both adds and subtracts "
            "RATIFIED_BUT_UNBUILT -- it may now be load-bearing for that tuple, "
            "so re-read the comment on the tuple before trusting this file")
        assert me.RATIFIED_BUT_UNBUILT == ()


class TestDestructiveEnumerationsCarryTheRatifiedClass:
    """THE ASSERTION THAT WENT RED. `DESTRUCTIVE_VERBS` is the repo's one live
    verb-level destructive enumeration -- the guard that keeps a read-only
    `/fleet:*` grant from reaching a destructive subcommand, born of the
    2026-07-09 kill/clean data loss. Four of the five ratified destructive
    tokens were missing from it, `doctor --repair` among them."""

    def test_every_ratified_destructive_verb_reaches_the_read_only_grant_lint(self):
        listed = set(_sibling("test_terminal_surface").TestCommandFiles.DESTRUCTIVE_VERBS)
        missing = sorted(set(RATIFIED_DESTRUCTIVE) - listed)
        assert not missing, (
            f"`tests/test_terminal_surface.py::TestCommandFiles.DESTRUCTIVE_VERBS` "
            f"omits ratified destructive verbs {missing}, so a read-only "
            f"/fleet:* command could be granted them without the lint noticing.")

    def test_the_repair_flag_is_carried_as_the_flagged_spelling(self):
        """Not bare `doctor`. The lint asserts `f"fleet {verb}" not in grant`,
        and `commands/doctor.md` legitimately grants `Bash(fleet doctor)` -- the
        read-only invocation its own body inlines. A bare `doctor` entry would
        fail that file for doing the right thing; the destructive capability is
        the FLAG."""
        listed = set(_sibling("test_terminal_surface").TestCommandFiles.DESTRUCTIVE_VERBS)
        assert "doctor --repair" in listed
        assert "doctor" not in listed

    def test_the_homes_writes_are_carried_as_the_flagged_spellings(self):
        """The 2026-08-08 E2/homes ruling, in the half that binds.

        This is the ruling's SECOND ground made enforceable: ORDINARY meant a
        read-only `/fleet:*` grant of `Bash(fleet homes)` reached `--add`, the
        same class as the 2026-07-09 kill/clean fix. The entries close it for
        any future `commands/homes.md`.

        BARE `homes` MUST STAY OUT, for the reason bare `doctor` does: the lint
        asserts `f"fleet {verb}" not in grant`, so a bare entry would fail a
        read-only command file for granting the read its own body inlines --
        which is precisely the grant the operator ruled should stay useful.

        MEASURED at this landing: no `commands/homes.md` ships, so the hole is
        PROSPECTIVE rather than live. The entry is what makes it stay shut."""
        listed = set(_sibling("test_terminal_surface").TestCommandFiles.DESTRUCTIVE_VERBS)
        assert "homes --add" in listed and "homes --retire" in listed
        assert "homes" not in listed
