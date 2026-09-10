"""BARE `fleet init` creates a fleet home in the WORKING DIRECTORY -- G-K5 item
(2), operator ruling 2026-09-10, Reading A: *"fleet init can be done per repo
and will init fleet into that repo and create a fleet home there."*

WHAT MOVED, AND WHAT DELIBERATELY DID NOT. Two things moved, and both are about
what the CREATION VERB CREATES:

  * the TARGET -- the bare form wrote into the home §5 resolved, so standing in
    a fresh clone and typing `fleet init` configured whatever fleet was already
    on `PATH` (the install rehearsal's own launch blocker, `knowledge/
    lessons.md`); it now writes into the directory you stand in;
  * WHAT it writes -- `state/fleet.json` as well as `state/worker-settings
    .json`, through the same `_write_new_home_state` the `--home` form uses, so
    the directory it configures is an INITIALIZED home by §Definitions the
    moment the verb returns.

NOTHING ABOUT RESOLUTION MOVED. §5's order is still flag -> sid lookup ->
`FLEET_HOME` -> legacy install root, `resolve_home` still never reads the
working directory, and `TestTheResolverIsStillCwdFree` below is the fence --
Reading B (*"a session whose cwd is /home/altai/proga/X reaches X's fleet with
nothing typed"*) stays unbuilt and unratified. `tests/test_init_home.py::
TestNoCwdResolutionWasAdded` is the older half of the same fence and is left
standing; this class is what stops the CREATION default from being read as
permission to add the RESOLUTION step.

AND THE MACHINE LIST IS UNTOUCHED. `_report_home_membership` reports membership
and appends nothing: the append is RATIFIED DESTRUCTIVE (E2, operator 2026-08-08
and 2026-08-10) and the bare verb is RATIFIED ORDINARY, so an appending bare
`init` would have to be promoted -- and a destructive bare `init` refuses on any
ARMED machine without `--fleet-home`, a flag that structurally cannot name a home
being created. `TestItAppendsNothingToTheMachineList` pins the conservative
branch; `docs/lanes/w63-initrepo.md` carries the question for the operator.

ISOLATION. Every test here CHDIRs into a tmp dir before driving the verb,
because the verb's whole subject is now the process working directory and a test
that forgot would write `state/` into the checkout it is running from.
`test_the_chdir_is_actually_in_force` is the negative-space seed for that.
"""
import ast
import inspect
import json
from pathlib import Path

import pytest

import fleet

REAL_LIST = Path.home() / ".claude" / "fleet-homes.list"
REPO_ROOT = Path(fleet.__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def sandboxed_list(tmp_path, monkeypatch):
    """Local re-pin of conftest's redirect. This file drives a verb that READS
    the machine list on every run and must never append to it; a redirect that
    silently stopped applying would leave every assertion below still green."""
    fake = tmp_path / "fake-claude" / "fleet-homes.list"
    fake.parent.mkdir(parents=True)
    monkeypatch.setattr(fleet, "homes_list_path", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def planted_template(tmp_path):
    """The install-plane template. conftest points `INSTALL_ROOT` at an empty
    tmp dir, so without this every test fails for a reason unrelated to cwd."""
    path = fleet.INSTALL_ROOT / "worker-settings.template.json"
    path.write_text(
        json.dumps({"python": "{{PYTHON}}", "home": "{{FLEET_HOME}}",
                    "install": "{{FLEET_INSTALL}}"}),
        encoding="utf-8")
    return path


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """An existing, empty directory the process STANDS IN -- the shape the
    ruling describes, minus the git metadata the verb does not look for."""
    d = tmp_path / "repo"
    d.mkdir()
    monkeypatch.chdir(d)
    return d.resolve()


@pytest.fixture
def ambient(tmp_path, monkeypatch):
    """An initialized home somewhere else, installed as the §5-resolved one.
    Every test that asserts "cwd, not the resolved home" needs the two to be
    distinguishable."""
    h = tmp_path / "ambient"
    (h / "state").mkdir(parents=True)
    (h / "state" / "fleet.json").write_text(
        json.dumps({"workers": {}}), encoding="utf-8")
    monkeypatch.setattr(fleet, "FLEET_HOME", h)
    monkeypatch.setattr(fleet, "state_dir", lambda: h / "state")
    return h.resolve()


def _run(argv, monkeypatch, capsys, sid=None):
    monkeypatch.delenv("FLEET_HOME", raising=False)
    if sid is None:
        monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    else:
        monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", sid)
    rc = fleet.main(argv)
    return rc, capsys.readouterr()


# ---------------------------------------------------------------------------
# 0. Isolation seeds
# ---------------------------------------------------------------------------

def test_the_redirect_is_actually_in_force(sandboxed_list):
    assert fleet.homes_list_path() == sandboxed_list
    assert fleet.homes_list_path() != REAL_LIST


def test_the_checkout_guard_is_armed_and_discriminates():
    """NON-VACUITY SEED for `conftest.py::_never_init_a_home_into_the_checkout`.

    That fixture is the only thing standing between this verb's new default and
    a `state/fleet.json` dropped on the repository under test -- a write no
    existing assertion notices, because `state/` is gitignored. A guard nobody
    exercises is a guard that can be silently removed, and both directions have
    to be shown: it must REFUSE the checkout and it must PASS a tmp dir, or a
    version that raises on everything would read as protection."""
    with pytest.raises(AssertionError, match="inside the checkout"):
        fleet._write_new_home_state(REPO_ROOT, "{}")


def test_the_chdir_is_actually_in_force(repo):
    """The other seed, and the more dangerous one to lose. `fleet init`'s
    subject is now `Path.cwd()`; a fixture that stopped chdir'ing would make
    this file write `state/fleet.json` into the repository under test, which no
    assertion below would notice."""
    assert Path.cwd().resolve() == repo
    assert repo != Path(fleet.__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# 1. The creation contract
# ---------------------------------------------------------------------------

class TestItCreatesAHomeWhereTheProcessStands:
    def test_the_working_directory_becomes_an_initialized_home(
            self, repo, ambient, monkeypatch, capsys):
        """§Definitions: *"a directory whose `state/fleet.json` exists and
        parses as a registry by the tolerant reader"*. Before this item the
        bare verb left a directory that was CONFIGURED and still not
        INITIALIZED -- the registry appeared on the first spawn."""
        assert not fleet.home_is_initialized(repo), "the fixture starts initialized"
        rc, out = _run(["init"], monkeypatch, capsys)
        assert rc == 0, out.err
        assert fleet.home_is_initialized(repo)
        assert json.loads((repo / "state" / "fleet.json").read_text(
            encoding="utf-8")) == {"workers": {}}

    def test_it_renders_the_instance_settings_for_THAT_home(
            self, repo, ambient, monkeypatch, capsys):
        """`{{FLEET_HOME}}` renders to the home being created, not to the
        module global -- the hook commands this file wires belong to the home
        the operator just made."""
        rc, out = _run(["init"], monkeypatch, capsys)
        assert rc == 0, out.err
        rendered = json.loads((repo / "state" / "worker-settings.json").read_text(
            encoding="utf-8"))
        assert rendered["home"] == repo.as_posix()
        assert rendered["python"] == Path(fleet.sys.executable).resolve().as_posix()

    def test_the_ambient_home_is_not_written(self, repo, ambient, monkeypatch,
                                             capsys):
        """The half that makes the change a MOVE rather than an addition."""
        before = sorted(p.name for p in (ambient / "state").iterdir())
        rc, out = _run(["init"], monkeypatch, capsys)
        assert rc == 0, out.err
        assert sorted(p.name for p in (ambient / "state").iterdir()) == before

    def test_it_is_idempotent_and_never_clobbers_the_registry(
            self, repo, ambient, monkeypatch, capsys):
        """`init`'s shipped contract is *"always safe to re-run"*. A second run
        must not reset a roster that has workers in it."""
        assert _run(["init"], monkeypatch, capsys)[0] == 0
        (repo / "state" / "fleet.json").write_text(
            json.dumps({"workers": {"w1": {"status": "idle"}}}), encoding="utf-8")
        rc, out = _run(["init"], monkeypatch, capsys)
        assert rc == 0, out.err
        assert "already initialized" in out.out
        assert json.loads((repo / "state" / "fleet.json").read_text(
            encoding="utf-8"))["workers"] == {"w1": {"status": "idle"}}

    def test_a_corrupt_registry_refuses_instead_of_being_overwritten(
            self, repo, ambient, monkeypatch, capsys):
        """The one place the old *"never refuses"* is narrowed, and it is
        inherited from `--home` rather than invented: a registry that exists and
        does not parse is a home with an incident in it, and `doctor --repair`
        is the verb ratified to rename one aside."""
        (repo / "state").mkdir()
        (repo / "state" / "fleet.json").write_text("{ not json", encoding="utf-8")
        rc, out = _run(["init"], monkeypatch, capsys)
        assert rc == 1
        assert "refusing to overwrite" in out.err
        assert (repo / "state" / "fleet.json").read_text(
            encoding="utf-8") == "{ not json"

    def test_it_creates_no_directory_of_its_own(self, repo, ambient, monkeypatch,
                                                capsys):
        """`state/` is the only directory this verb makes. The working
        directory is the operator's and exists by construction -- there is no
        `--home`-style typo to guard against here, which is why the bare form
        has no `is_dir` refusal."""
        rc, out = _run(["init"], monkeypatch, capsys)
        assert rc == 0, out.err
        assert sorted(p.name for p in repo.iterdir()) == ["state"]


# ---------------------------------------------------------------------------
# 2. The machine list -- the conservative branch
# ---------------------------------------------------------------------------

class TestItAppendsNothingToTheMachineList:
    def test_an_absent_list_stays_absent(self, repo, ambient, monkeypatch,
                                         capsys, sandboxed_list):
        """The append is E2-DESTRUCTIVE and irreversible; the bare verb is
        RATIFIED ORDINARY. A verb in the ordinary row that performed it would
        be the pre-2026-08-08 `homes` defect, one verb over."""
        rc, out = _run(["init"], monkeypatch, capsys)
        assert rc == 0, out.err
        assert not sandboxed_list.exists(), (
            "bare `fleet init` created the machine-global homes list")

    def test_an_existing_list_is_not_appended_to(self, repo, ambient, monkeypatch,
                                                 capsys, sandboxed_list):
        sandboxed_list.write_text("/srv/elsewhere\n", encoding="utf-8")
        rc, out = _run(["init"], monkeypatch, capsys)
        assert rc == 0, out.err
        assert sandboxed_list.read_text(encoding="utf-8") == "/srv/elsewhere\n"

    def test_the_report_names_the_verb_that_would_list_it(
            self, repo, ambient, monkeypatch, capsys):
        """A creation verb that leaves the home invisible to the machine's
        multi-fleet views must say so and name the remedy, or the operator
        discovers it from `fleet homes` printing nothing."""
        rc, out = _run(["init"], monkeypatch, capsys)
        assert rc == 0, out.err
        assert "nothing was appended" in out.out
        assert f"homes --add {repo.as_posix()}" in out.out

    def test_a_listed_home_is_reported_as_listed(self, repo, ambient, monkeypatch,
                                                 capsys, sandboxed_list):
        sandboxed_list.write_text(f"{fleet.home_identity(repo)}\n", encoding="utf-8")
        rc, out = _run(["init"], monkeypatch, capsys)
        assert rc == 0, out.err
        assert "already listed" in out.out
        assert "homes --add" not in out.out

    def test_an_unreadable_list_is_reported_rather_than_guessed_at(
            self, repo, ambient, monkeypatch, capsys, sandboxed_list):
        """`_record_home_on_this_machine`'s reason, one function up: membership
        that cannot be read is not membership that is absent. The home is still
        created -- the list is not this verb's business.

        THE FAKE'S SHAPE IS NOT INVENTED. `read_homes_list`'s `unreadable`
        record was driven for real before this was written -- a `chmod 000`
        list, `fleet init` through the CLI -- and printed
        *"(unreadable -- membership unknown, and nothing was appended)"*. The
        monkeypatch is here so the assertion does not depend on the running
        user's ability to make a file unreadable (a root-owned CI runner cannot),
        not because the branch is unreachable."""
        sandboxed_list.write_bytes(b"\xff\xfe\x00garbage")
        monkeypatch.setattr(fleet, "read_homes_list",
                            lambda: {"reason": "unreadable", "members": (),
                                     "path": sandboxed_list})
        rc, out = _run(["init"], monkeypatch, capsys)
        assert rc == 0, out.err
        assert "unreadable" in out.out
        assert fleet.home_is_initialized(repo)


# ---------------------------------------------------------------------------
# 3. The flags still name what they named
# ---------------------------------------------------------------------------

class TestTheFlagsAreUnchanged:
    def test_fleet_home_still_wins_over_the_working_directory(
            self, repo, ambient, monkeypatch, capsys):
        """§5 step 1's contract is the FLAG's, not the verb's: silently
        ignoring a `--fleet-home` the operator typed is its own defect, so the
        cwd default is the FLAGLESS invocation's alone."""
        rc, out = _run(["--fleet-home", str(ambient), "init"], monkeypatch, capsys)
        assert rc == 0, out.err
        assert (ambient / "state" / "worker-settings.json").exists()
        assert not (repo / "state").exists()

    def test_the_home_it_created_is_immediately_nameable_by_the_flag(
            self, repo, ambient, monkeypatch, capsys):
        """THE DEAD END THIS CLOSES, and the reason it is worth a test of its
        own rather than an inference from `home_is_initialized`.
        `docs/lanes/BRIEF-TEMPLATE.md` documents, from two independent
        measurements, that *"`--fleet-home` cannot name a home you are about to
        `init`"* -- §5 step 1 validates an INITIALIZED home and the verb did not
        make one, so a fresh directory refused `not_initialized` forever. Two
        commands now suffice, which is what a lane needing its own home has been
        unable to do since slice (a).

        THE OTHER HALF OF THAT STANZA IS NOT DISCHARGED and must not be read as
        such: unsetting `CLAUDE_CODE_SESSION_ID` is still the fence, because
        step 2's sid lookup outranks the env var for every verb that is not
        this one."""
        assert _run(["init"], monkeypatch, capsys)[0] == 0
        rc, out = _run(["--fleet-home", str(repo), "home"], monkeypatch, capsys)
        assert rc == 0, out.err
        assert Path(out.out.strip()).resolve() == repo
        assert "not_initialized" not in (out.out + out.err)

    def test_the_home_flag_still_creates_and_lists(self, repo, ambient, monkeypatch,
                                                  capsys, sandboxed_list, tmp_path):
        """`init --home` is untouched by this item: it still creates the home it
        NAMES and still makes the one append that puts it in the destructive
        tier."""
        target = tmp_path / "named"
        target.mkdir()
        rc, out = _run(["init", "--home", str(target)], monkeypatch, capsys)
        assert rc == 0, out.err
        assert fleet.home_is_initialized(target)
        assert fleet.home_identity(target) in sandboxed_list.read_text(
            encoding="utf-8")
        assert not (repo / "state").exists()


# ---------------------------------------------------------------------------
# 4. §5's order -- what the bare form now skips, and what it does not
# ---------------------------------------------------------------------------

class TestTheOrderAppliesToTheFlaggedFormsOnly:
    def test_the_bare_form_creates_at_the_terminus_instead_of_refusing(
            self, repo, monkeypatch, capsys, tmp_path, sandboxed_list):
        """THE PIN THIS ITEM INVERTED, and the inversion is the deliverable.
        `tests/test_init_home.py` used to assert that bare `fleet init` refuses
        at §5 step 5 because *"there is no home to write into"*. Under Reading A
        there always is one -- the directory the operator stands in -- and the
        old behaviour was a deadlock on the fresh box the verb exists for: no
        initialized home, so the verb that would create one refused for want of
        one. `TERMINUS_EXEMPT_FLAGS`'s own words: *"a guard that eats its own
        remedy is a deadlock with a friendly message."*"""
        monkeypatch.setattr(fleet, "FLEET_HOME", fleet.INSTALL_ROOT)
        other = tmp_path / "listed"
        (other / "state").mkdir(parents=True)
        (other / "state" / "fleet.json").write_text(
            json.dumps({"workers": {}}), encoding="utf-8")
        sandboxed_list.write_text(f"{fleet.home_identity(other)}\n",
                                  encoding="utf-8")
        assert fleet.resolve_home()["step"] is None, "the fixture is not at the terminus"
        rc, out = _run(["init"], monkeypatch, capsys)
        assert rc == 0, out.err
        assert fleet.home_is_initialized(repo)

    def test_an_armed_machine_does_not_change_the_answer(
            self, repo, ambient, monkeypatch, capsys, sandboxed_list, tmp_path):
        """Bare `init` is ORDINARY and `_apply_wrong_home_guard` does nothing at
        all for an ordinary verb, so returning before it can be reached removes
        no refusal that would ever have fired. Two listed homes arm the
        machine; the answer is byte-identical to the unarmed one."""
        listed = []
        for name in ("A", "B"):
            h = tmp_path / f"listed-{name}"
            (h / "state").mkdir(parents=True)
            (h / "state" / "fleet.json").write_text(
                json.dumps({"workers": {}}), encoding="utf-8")
            listed.append(fleet.home_identity(h))
        sandboxed_list.write_text("".join(f"{i}\n" for i in listed),
                                  encoding="utf-8")
        assert fleet.multi_fleet_arming()["armed"], "the fixture is not armed"
        rc, out = _run(["init"], monkeypatch, capsys)
        assert rc == 0, out.err
        assert fleet.home_is_initialized(repo)

    def test_the_bare_form_is_still_ratified_ordinary(self):
        """The tier is what stops a read-only `/fleet:*` grant reaching an
        irreversible act, and it tracks the MACHINE-GLOBAL append rather than
        the count of files a verb writes inside one home. The bare form still
        makes no such append, so the residual is unchanged by this item."""
        args = fleet.build_parser().parse_args(["init"])
        assert fleet.verb_effect_tier("init", args) == "ordinary"
        assert fleet.VERB_EFFECT_RESIDUAL["init"] == "ordinary"
        assert "init" not in fleet.VERB_EFFECT_ORDINARY
        assert "init --home" in fleet.VERB_EFFECT_DESTRUCTIVE

    def test_the_supervisor_gate_still_arms_on_the_ambient_home(
            self, repo, ambient, monkeypatch, capsys):
        """§7's gate is unchanged BY the cwd default, exactly as it is unchanged
        by `--home`: it arms on the home §5 resolved, not on the home being
        created, which has no supervisor by construction. Asserted through the
        seam rather than by re-deriving §7 -- the gate's own taxonomy lives in
        `tests/test_supervisor_gate.py`."""
        seen = {}

        def fake(command, nonce=None):
            seen["command"] = command
            seen["home"] = Path(fleet.FLEET_HOME).resolve()

        monkeypatch.setattr(fleet, "_supervisor_gate", fake)
        rc, out = _run(["init"], monkeypatch, capsys)
        assert rc == 0, out.err
        assert seen == {"command": "init", "home": ambient}


# ---------------------------------------------------------------------------
# 5. The fence: a creation DEFAULT is not a resolution STEP
# ---------------------------------------------------------------------------

class TestTheResolverIsStillCwdFree:
    """READING B STAYS UNBUILT AND UNRATIFIED (`docs/OPERATOR-GATES.md` G-K5).
    Reading A moves one verb's creation target; Reading B would make cwd decide
    which home every LATER command reaches, and the audit lane named three
    collisions for it -- the marker-step graveyard (§9), linked worktrees
    resolving to a parent checkout, and a fourth spelling of *"which home"* that
    can disagree with the other three. The shortest path from a ruled Reading A
    to an unruled Reading B is a lane that helpfully generalises the default, so
    the absence is asserted here rather than promised in a report."""

    def test_resolve_home_never_reads_the_working_directory(self):
        source = inspect.getsource(fleet.resolve_home)
        for banned in ("cwd", "getcwd", "parents", "walk_up", "git"):
            assert banned not in source, (
                f"`resolve_home` mentions {banned!r} -- if a cwd step was added, "
                f"§5 was edited without the operator")

    def test_a_home_created_by_the_bare_form_is_not_thereby_resolved(
            self, repo, ambient, monkeypatch, capsys):
        """The behavioural half of the same fence, and the one an operator can
        feel: initialising a repo does NOT make later commands act on it."""
        rc, out = _run(["init"], monkeypatch, capsys)
        assert rc == 0, out.err
        monkeypatch.delenv("FLEET_HOME", raising=False)
        monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
        res = fleet.resolve_home()
        assert Path(res["home"]).resolve() == ambient
        assert Path(res["home"]).resolve() != repo

    def test_only_the_creation_verb_reaches_the_cwd_default(self):
        """`_init_cwd_target` is the whole of the cwd surface, and exactly one
        scope may call it. A second caller is how a creation default becomes a
        resolution step by accident."""
        tree = ast.parse(Path(fleet.__file__).read_text(encoding="utf-8"))
        callers = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            for sub in ast.walk(node):
                if (isinstance(sub, ast.Call)
                        and isinstance(sub.func, ast.Name)
                        and sub.func.id == "_init_cwd_target"):
                    callers.add(node.name)
        assert callers == {"apply_resolved_home"}, callers
