# Lane `w63-initrepo` — G-K5 item (2): `fleet init` inside a repo creates a home THERE

**Branch:** `w63/init-in-repo`, based at `aee5fdf`. **Worktree:** `/home/altai/proga/fleet-w63-initrepo`.
**Ruling built:** operator, 2026-09-10, G-K5 **Reading A**, item (2): *"fleet init can be done per
repo and will init fleet into that repo and create a fleet home there."*
**Fence honoured:** commits on this branch only; no push, no merge, no other ref moved. No existing
project under `/home/altai/proga/` was initialised, spawned into, or written to. **No append was
made to `~/.claude/fleet-homes.list`** — the real machine list is byte-identical to what it was at
lane start (`/home/altai/proga/fleet-dogfood`, one line), MEASURED before and after every drive.

Every line below is marked **MEASURED** (I ran it and read the output) or **BELIEVED** (I reasoned
it from code or spec and did not drive it).

---

## 1. What shipped

**MEASURED.** Bare `fleet init` now creates a fleet home in the **working directory** — both files,
through the same writer the `--home` form uses:

```
$ cd <fresh dir> && fleet init
fleet init: initialized home /…/receipts/proj
  registry:    /…/receipts/proj/state/fleet.json
  settings:    /…/receipts/proj/state/worker-settings.json
  python:      /usr/bin/python3.12
  homes list:  /…/receipts/home/.claude/fleet-homes.list (not listed -- nothing was appended)
  to list it:  fleet homes --add /…/receipts/proj
               -- that append is permanent; the list is append-only and only `fleet homes --retire` folds it out.
rc=0
```

Five changes in `bin/fleet.py`, one in `tests/conftest.py`, one new test file, two reworked pins,
three docs.

| # | Change | Why | Evidence |
|---|---|---|---|
| 1 | `apply_resolved_home` stamps `args.init_target = _init_cwd_target()` for the **flagless** form and returns before `resolve_home` | the bare verb NAMES its target now, so §5's order has no question left to answer for it | MEASURED (receipts §2, §4) |
| 2 | `cmd_init`'s bare arm writes through `_write_new_home_state(target, …)` — the `--home` form's writer | closes the gap the brief named: bare `init` wrote `state/worker-settings.json` only, so the directory it configured was **not** an initialized home by §Definitions | MEASURED |
| 3 | `_init_cwd_target()` — resolve `Path.cwd()`, refuse with a named remedy if the CWD is gone | an unresolved CWD makes one directory answer to two spellings; a deleted CWD is a refusal, not a traceback | BELIEVED (the refusal arm is not driven — `Path.cwd()` raising needs a CWD deleted mid-process) |
| 4 | `_report_home_membership(target)` — reports membership, appends nothing, names `fleet homes --add` | the conservative branch; §3 below is the whole argument | MEASURED (all three arms: absent / listed / unreadable) |
| 5 | `--fleet-home <H>` + bare `init` still targets H (falls through to §5 step 1) | *"step 1's contract is the flag's, not the verb's"* — silently ignoring a typed flag is its own defect | MEASURED |

**Not changed, and checked rather than assumed:**

* **`resolve_home` is untouched** — MEASURED by `git diff`, and by driving `fleet home` while
  standing inside a home the bare verb had just created: it still answers the install root.
  Reading B stays unbuilt and unratified.
* **`init --home` is untouched** — still creates the home it names and still makes the one append
  that puts it in the destructive tier. MEASURED.
* **The tier is untouched.** `verb_effect_tier("init", <bare args>) == "ordinary"`,
  `VERB_EFFECT_RESIDUAL["init"] == "ordinary"`, `"init --home"` still in
  `VERB_EFFECT_DESTRUCTIVE`. MEASURED (pinned in `tests/test_init_in_repo.py`).
* **§7's supervisor gate still arms on the AMBIENT home.** `FLEET_HOME` is never reassigned for
  the bare form — the target rides on the namespace instead — so the gate sees the home §5
  resolved, exactly as it does for `--home`. MEASURED through the seam.

---

## 2. The decision the brief asked me to make — and the gate it needs

The brief's own *"where I expect to be wrong"*: **does *"creates a fleet home there"* imply the
homes-list append on a plain `fleet init`?** I measured both readings against §5 and the E2 tier
and built the conservative one.

**It is not a matter of cost. The appending reading does not compose.** MEASURED, in this order:

1. E2 (operator, 2026-08-08 and again 2026-08-10) makes **every** append to
   `~/.claude/fleet-homes.list` DESTRUCTIVE, on the ground *"an irreversible append IS an
   irreversible effect"*. An appending bare `init` therefore has to leave §5's **ordinary** row.
2. A DESTRUCTIVE verb resolved at §5 step 3/4 on an **armed** machine refuses without
   `--fleet-home`. MEASURED, same machine shape, same invocation, one verb apart:

   ```
   $ FLEET_HOME=<A> fleet autoclean          # DESTRUCTIVE, armed, step 3
   fleet: `autoclean` destroys evidence or sessions and nothing recovers it, this machine runs
   2 fleets, and no `--fleet-home` and no session membership chose this home:
   [fleet] home /…/armed2/A (via $FLEET_HOME)

   $ FLEET_HOME=<A> fleet init               # ORDINARY, same armed machine
   fleet init: initialized home /…/armed2/proj
   ```
3. `--fleet-home` **cannot** be that refusal's remedy here: §5 step 1 validates an already-
   initialized home (`validate_named_home`), and the point of this verb is the home that is not one
   yet. This is the deadlock `TERMINUS_EXEMPT_FLAGS` was minted for, one form over —
   *"a guard that eats its own remedy is a deadlock with a friendly message."*

So the appending reading turns the ruling's own verb into a refusal on the first machine that runs
two fleets — **which is the machine the operator has today.** The conservative branch is what keeps
`fleet init` usable at all. **BELIEVED**, on the reasoning above; **MEASURED** for steps 1–2.

### GATE DRAFT — for `docs/OPERATOR-GATES.md` `## Open`, not filed by me

> - [ ] **`fleet init` creates a home in the working directory and does NOT add it to
>   `~/.claude/fleet-homes.list`. Is that what "create a fleet home there" meant, or should the
>   machine-list append ride along?**
>   *(Raised 2026-09-10 by lane `w63-initrepo` while building G-K5 item (2); the gate's own
>   instruction was to file rather than build around a collision with the E2 tier, and this is that
>   collision.)* **What shipped (the conservative branch):** creating a home and LISTING it are two
>   acts. §Definitions makes creating one exactly *"a directory whose `state/fleet.json` exists and
>   parses"*, which the verb now does; §4 membership is separate, ruled irreversible, and is what
>   `fleet homes --add` is for. The verb reports membership and names that command. **Why not the
>   other branch:** E2 makes the append DESTRUCTIVE, a destructive bare `init` refuses on any armed
>   machine resolved at step 3/4 without `--fleet-home`, and that flag cannot name a home being
>   created — MEASURED above. **If you want the append**, it should ride an explicit flag on the
>   flagless form (`fleet init --list`, say), never the bare invocation, so the destructive tier
>   keeps its grip on the irreversible half and the bare verb keeps working on an armed machine.
>   **A second, smaller question rides with it:** should `fleet init` refuse when the working
>   directory is not a git repository? The ruling says *"per repo"*; I did not add the check,
>   because `init --home` has never required one and a home is not obliged to be a repo.

---

## 3. Suite

**MEASURED**, from a separate `git clone --no-local`, never the main checkout and never a sibling
worktree, `env -u CLAUDE_CODE_SESSION_ID`:

| run | tree | interpreter | result |
|---|---|---|---|
| baseline | `aee5fdf` | 3.12 | `6 failed, 5002 passed, 16 skipped, 1 xfailed in 461.88s` — exactly the brief's number |
| branch, run 1 | this branch | 3.12 | `8 failed, 5022 passed, 16 skipped, 1 xfailed in 325.39s` |
| branch, run 1 | this branch | 3.10 | `8 failed, 5022 passed, 16 skipped, 1 xfailed in 370.91s` — identical failure set |
| branch, run 2 | final tree | 3.12 | `6 failed, 5026 passed, 16 skipped, 1 xfailed in 338.81s` — **the predicted floor, the same six** |
| branch, run 2 | final tree | 3.10 | `6 failed, 5026 passed, 16 skipped, 1 xfailed in 351.31s` — **identical to 3.12, test for test** |

**Run 1's two extra failures were mine, and they are worth writing down because the guard I had
just added was the thing that caused them.** `tests/test_supervisor_gate.py`'s `[init]` parameters,
both arms. The first draft of `_never_init_a_home_into_the_checkout` wrapped `_init_cwd_target`,
which `apply_resolved_home` calls **before dispatch** — so it fired on the two drives whose entire
point is that §7's gate refuses `init` *before it writes anything*. Those tests were never
polluting, and the guard was calling them defects. **A guard that reddens correct tests gets
deleted, and takes the real protection with it.** Moved onto `_write_new_home_state`: the WRITE is
the hazard, both forms of the verb go through that one function, and the false positives are gone
without weakening what is caught. `test_the_checkout_guard_is_armed_and_discriminates` is the
non-vacuity seed, because a guard nobody exercises is a guard that can be silently removed.

**5049 collected on both floors** (5026 + 16 + 1 + 6) = the baseline's 5025 plus this lane's 24.
The floor was PREDICTED IN WRITING BEFORE THE BUILD and hit: 6 failed, 0 new failures, identical
on 3.10 and 3.12.

**Floor predicted in writing before the build** (journal, `state/journals/w63-initrepo.md`):
6 failed, 0 new failures, collected = 5025 + the new tests. Predicted RED-and-rewrite:
(1) `test_bare_init_still_takes_the_order_at_the_terminus`; (2) doc/citation pins on
`home_is_initialized`'s superseded sentence; (3) `test_cli.py::TestCmdInit`, predicted green.

**What actually went RED**, all three predicted, one of them for a reason I had not predicted:

1. `tests/test_init_home.py::…::test_bare_init_still_takes_the_order_at_the_terminus` — the
   contract inversion, exactly as predicted. Rewritten in place as
   `test_the_bare_form_creates_at_the_terminus_INSTEAD_of_refusing`, with the superseded text
   quoted rather than deleted, because it is what every pre-2026-09-10 lane report describes.
2. Seven `tests/test_self_citations.py` failures — predicted as *"doc/citation pins"*, but they
   fired on the **+216-line shift**, not on the quoted sentence. 26 distinct `:NNNN` self-citations
   re-pinned by an explicit whitelist derived from a census of HEAD's file; a blanket remap of
   every `:NNNN` is wrong and I measured it being wrong — it rewrites `SPEC.md:204`,
   `three-tier-command.md :432`, `SPAWN:461` and the `[:200]` truncation slices too.
3. `tests/test_cli.py::TestCmdInit` — green as predicted, **except** for one member. See §4.

New file `tests/test_init_in_repo.py`: 24 tests over the creation contract, the machine list, the
flags, §5's order, the fence that a creation DEFAULT is not a resolution STEP, and two
negative-space seeds (the homes-list redirect, the checkout guard). MEASURED green.

**The six baseline failures are unchanged and are host assumptions, not fleet defects**, exactly as
`CLAUDE.md` records: four Windows drive-qualified-path escapes in `test_fleet_index.py` /
`test_fleet_q.py`, two venv-shim re-execs in `test_terminal_surface.py`. They carry no `skipif` and
I did not add one.

---

## 4. Prerequisites done on the way (per the 2026-09-10 standing directive)

* **A test that was green for the wrong reason, and the guard for its class.** MEASURED:
  `test_main_dispatches_init_command` and the old terminus pin both drove `fleet.main(["init"])`
  to rc 0 **without chdir'ing**, so under the new default they wrote `state/fleet.json` +
  `state/worker-settings.json` into the checkout — and **neither went RED**, because `state/` is
  gitignored and both assert on `instance_settings_path()`, which the suite points at a tmp home.
  Worse on a checkout that IS a live fleet home: an empty `{"workers": {}}` registry dropped on it
  makes `home_is_initialized` answer True for a directory nothing ever spawned into, and §5 steps
  3/4 resolve on exactly that predicate. Fixed both tests, and added
  `tests/conftest.py::_never_init_a_home_into_the_checkout`, which refuses the CWD default when CWD
  is inside the repo and names the fix in its own message. A chdir fixture would have been the
  wrong shape — `fleet index` and the collaborator-install tests read the real repo from the real
  CWD.
* **Self-citation re-pin** (26 distinct), above.

---

## 5. WHERE THIS BRIEF WAS WRONG

**1. *"The wrong-home guard is therefore ARMED"* — true of the machine, FALSE of this lane's
worktree, and the difference is the kind that makes a containment audit come back clean for the
wrong reason.** MEASURED, both spellings, same moment:

```
INSTALL_ROOT=/home/altai/proga/fleet              armed: True   ['…/fleet-dogfood', '…/fleet']
INSTALL_ROOT=/home/altai/proga/fleet-w63-initrepo armed: False  reason: population_below_two
```

`multi_fleet_arming` counts the folded list **plus the legacy install root**, and a lane worktree's
install root has no `state/fleet.json`, so it contributes nothing and the population drops to one.
**A lane that measures arming from its own worktree is measuring a different machine than the
operator has** — which is `knowledge/lessons.md`'s *"ask why a lane was contained, never merely
whether"* in a new shape. I built and drove the armed case in a sandboxed `HOME` with two planted
homes instead. The brief's operational claim was still correct where it mattered: bare unmembered
`fleet autoclean` refuses, and `--fleet-home` fixes it.

**2. *"`--fleet-home` is refused in the same invocation as `init --home`"* — correct, and I want to
record the half the brief did not say, because it decided a design choice.** That refusal is
`--home`'s alone. For the **flagless** form `--fleet-home` is still honoured and still wins over
the working directory, MEASURED. Refusing it there would have been the symmetric-looking choice and
it would have deleted a capability: `fleet --fleet-home <H> init` re-renders H's instance settings,
and the only replacement would have been `fleet init --home <H>`, a DESTRUCTIVE verb that may
append. A non-destructive act must not be reachable only through a destructive one.

**3. *"Bare `fleet init` today writes only `state/worker-settings.json`… That gap is exactly what
this item closes"* — correct, and it undersells the item by half.** Closing the gap also required
moving the TARGET, and the target move is what the ruling actually says. The two are separable and
I built both: had I only added the registry write, `fleet init` in a fresh clone would still have
initialised *whatever fleet was already on `PATH`* — which `knowledge/lessons.md` records as a
launch blocker found by following the published quickstart exactly, and as the 2026-07-29 incident
class. **MEASURED as fixed**: `fleet init` in a fresh directory now creates that directory's home
regardless of PATH or `FLEET_HOME`.

**4. A dead end the brief inherited from `docs/lanes/BRIEF-TEMPLATE.md` is now HALF discharged, and
briefs must be told which half.** The template says *"`--fleet-home` cannot name a home you are
about to `init`"*, because `fleet init` did not create `state/fleet.json`. MEASURED, it now can:

```
$ cd <fresh dir> && fleet init && fleet --fleet-home <fresh dir> home
/…/receipts/proj                      # rc=0 — no `not_initialized` refusal
```

**The half that is NOT discharged is the important one:** unsetting `CLAUDE_CODE_SESSION_ID`
remains the working fence. `fleet init` picks its target from the working directory, but every
*other* verb still resolves through §5, where a lane's sid outranks the env var. I amended the
template stanza to say exactly that, with the two-step idiom spelled out.

**5. One thing the brief did not anticipate at all: the `--statusline` composition.** `--home`
REFUSES `--statusline` because `--chain` captures the incumbent into the home §5 resolved while
`--home` writes a different one — two homes, one invocation. The bare form now creates a home too,
so the same argument looks like it should apply. It does not, and I did not refuse: the statusline
is one machine-global setting whose renderer resolves its own home at every refresh, so `--chain`'s
capture belongs to **that** home and both effects are aimed where they belong. `fleet init
--statusline` is the documented setup command and refusing it in the common case would have been a
worse defect than the asymmetry. The invocation now prints a note naming both homes when they
differ, rather than leaving it to be discovered. **BELIEVED** — the note is pinned by construction
but I did not drive `--statusline --chain` end-to-end, because it writes a machine-global file.

**6. Ratified spec text: one annotation, no tier change, no gate needed — stated so you can
disagree.** `docs/specs/multi-fleet.md` §5's destructive row justified `init`'s ordinary residual
with *"it renders `state/worker-settings.json` into the home §5 already resolved"*. That clause is
now superseded. I annotated it **SUPERSEDED IN PLACE** in the row and stated the full change below
the table, using the same idiom the `w47/homes` and `w59/inithome` rulings used, and I did **not**
move any verb between rows — the tier tracks the machine-global append, and the bare form still
makes none. If you consider a row annotation an operator-only edit even when the row's
classification is unchanged, this is the one line to revert.

---

## 6. Files

| File | Change |
|---|---|
| `bin/fleet.py` | `_init_cwd_target`, `_report_home_membership`, `cmd_init` bare arm, `apply_resolved_home` init arm, `home_is_initialized` docstring discharge, three stale comment blocks, parser help, 26 self-citations re-pinned |
| `tests/test_init_in_repo.py` | NEW — 22 tests |
| `tests/test_init_home.py` | terminus pin inverted in place; module docstring amended |
| `tests/test_cli.py` | `test_main_dispatches_init_command` now asserts on what it actually writes |
| `tests/conftest.py` | `_never_init_a_home_into_the_checkout` |
| `docs/specs/multi-fleet.md` | §Definitions creation clause; §5 row annotation; the full statement below the table |
| `docs/getting-started.md` | install step 2, the resolution-order note, the console receipt, the verb table |
| `docs/lanes/BRIEF-TEMPLATE.md` | the half-discharged dead end, with the fence that still holds |
