# fleet-dogfood

**Throwaway.** Created 2026-09-10 by fleet lane `w62-dogfood`
(`/home/altai/proga/fleet-w62-dogfood`, branch `w62/dogfood`) to dogfood
**multi-fleet**: a SECOND fleet home on this machine, alongside the real one at
`/home/altai/proga/fleet`.

This repo is not a project. It exists to be a `FLEET_HOME` — a `state/`,
`logs/` and `mailbox/` that a second fleet's registry can live in — so that
`docs/specs/multi-fleet.md` §4/§5 (the homes list, the resolution order, the
isolation between two registries) can be exercised against something real
instead of a `tmp_path` fixture.

Nothing here is precious. Delete it whenever the dogfood is over.

## State as this lane left it

- It **is** an initialized fleet home: `state/fleet.json` exists and parses.
- It is **NOT** a member of `~/.claude/fleet-homes.list`. That append was
  withheld deliberately — lane `w62-dogfood` measured that the first append to
  that file arms `docs/specs/multi-fleet.md` §5's wrong-home guard machine-wide
  and would make the server interface tier's `fleet autoclean` and
  `fleet sup-spawn` start refusing. It is filed as an operator gate.
  See `docs/lanes/w62-dogfood.md` in the fleet repo.
- Until that gate is ruled, reach this home the way the lane did:
  `fleet --fleet-home /home/altai/proga/fleet-dogfood <verb>`.

The fleet INSTALL this home was rendered against is `/home/altai/proga/fleet`
(its `state/worker-settings.json` hook commands point there), not the lane
worktree — so it stays usable after the lane's worktree is gone.
