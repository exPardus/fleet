"""Automatic reap never takes a long-lived peer row just for being idle.

THE DEFECT THIS FILE PINS. A boot reap archived a worker spawned with
`--category kernel`: a long-lived peer session, status idle, no unread mail,
never landed or abandoned. Its session was removed and `fleet send` then
refused the row as archived. Two arms reached it: the reap's legacy TTL
fallback (an idle row with any outcome record, older than the TTL) and the
daemon-dead arm (a roster entry with no status/pid, which is also what an
idle-stopped session looks like).

Rules pinned here:
  * automatic reap takes an ordinary row only on an explicit landing
    (lane_state landed/abandoned or a matching outcome kind) or a
    daemon-confirmed dead entry -- never on age alone;
  * a long-lived category row (built-in `kernel`, plus `gc.keep_categories`)
    is never reaped, archived by a sweep, or idle-stopped;
  * `fleet archive NAME` still archives such a row on explicit request.

Every home and daemon response is synthetic; these tests never call a daemon.
"""
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import fleet


SID = "aaaa1111-1111-2222-3333-444455556666"
OLD = "2026-01-01T00:00:00Z"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MCX_WORKER", "1")
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    monkeypatch.setattr(fleet, "FLEET_HOME", tmp_path)
    for directory in ("state", "logs", "mailbox", "supervisor", "knowledge"):
        (tmp_path / directory).mkdir()
    (tmp_path / "state/worker-settings.json").write_text("{}", encoding="utf-8")
    (tmp_path / "supervisor/GOALS.md").write_text("# Test goals\n", encoding="utf-8")
    fleet.save_registry({"workers": {}})
    monkeypatch.setattr(fleet, "find_transcript_path", lambda *_a: None)
    return tmp_path


def seed(name, category=None, **fields):
    record = fleet.new_worker_record(SID, str(fleet.FLEET_HOME), "peer", "accept",
                                     dispatch_kind="bg", category=category)
    record.update(status="idle", last_activity=OLD, created=OLD,
                  last_dispatch_at=OLD)
    record.update(fields)
    data = fleet.load_registry()
    data["workers"][name] = record
    fleet.save_registry(data)
    # The peer has answered turns: result outcomes exist, none is a landing.
    fleet.append_outcome(name, {"session_id": SID, "kind": "result", "ts": OLD})
    return record


def entry(**fields):
    result = {"id": SID[:8], "sessionId": SID, "name": "fleet|peer|task",
              "kind": "background", "state": "done"}
    result.update(fields)
    return result


def runner(roster, calls):
    roster = list(roster)

    def run(argv, **kwargs):
        calls.append(argv)
        assert argv[1] in ("agents", "rm", "stop"), argv
        if argv[1] == "agents":
            return SimpleNamespace(returncode=0, stdout=json.dumps(roster), stderr="")
        roster[:] = [row for row in roster if row["id"] != argv[2]]
        return SimpleNamespace(returncode=0, stdout="removed", stderr="")
    return run


def eligible(name, record, roster, reap=True, explicit=False):
    return fleet._archive_eligible(name, record, roster, datetime.now(timezone.utc),
                                   reap=reap, explicit=explicit)


# ---- the boot reap path, end to end -------------------------------------

@pytest.mark.parametrize("roster", [[], [entry()]],
                         ids=["roster-absent", "daemon-dead-entry"])
def test_boot_reap_never_archives_an_idle_kernel_peer(home, roster):
    seed("kernel", category="kernel")
    calls = []
    count, error = fleet._supervisor_reap(run=runner(roster, calls),
                                          which=lambda _: "claude")
    assert count == 0 and not error
    record = fleet.load_registry()["workers"]["kernel"]
    assert record.get("archived_at") is None
    assert not [argv for argv in calls if argv[1] == "rm"]
    # The row stays sendable.
    fleet.refuse_if_archived("kernel", record, "send")


def test_idle_unlanded_ordinary_row_is_not_reaped_for_age(home):
    """Root cause: the reap's TTL fallback archived idle, never-landed rows."""
    seed("peer")
    calls = []
    count, _error = fleet._supervisor_reap(run=runner([], calls),
                                           which=lambda _: "claude")
    assert count == 0
    assert fleet.load_registry()["workers"]["peer"].get("archived_at") is None


# ---- eligibility --------------------------------------------------------

def test_reap_eligibility_requires_landing_or_daemon_dead(home):
    record = seed("peer")
    assert eligible("peer", record, []) == (False, "lane-not-terminal")
    assert eligible("peer", record, [entry()]) == (True, "daemon-dead")
    landed = dict(record, lane_state="landed")
    assert eligible("peer", landed, [entry(status="idle")]) == (True, "lane-landed")


@pytest.mark.parametrize("roster", [[], [entry()], [entry(status="idle")]])
@pytest.mark.parametrize("lane_state", [None, "landed", "abandoned"])
def test_kernel_category_is_protected_in_every_reap_arm(home, roster, lane_state):
    record = seed("kernel", category="kernel", lane_state=lane_state)
    assert eligible("kernel", record, roster) == (False, "long-lived-category")


def test_ttl_sweep_skips_kernel_but_explicit_archive_takes_it(home):
    record = seed("kernel", category="kernel")
    assert eligible("kernel", record, [], reap=False) == (False, "long-lived-category")
    assert eligible("kernel", record, [], reap=False, explicit=True) == (True, "eligible")


def test_keep_categories_config_extends_the_protected_set(home):
    record = seed("peer", category="steward")
    assert eligible("peer", record, [entry()])[0]
    (home / "state/config.json").write_text(
        json.dumps({"gc": {"keep_categories": ["steward"]}}), encoding="utf-8")
    assert eligible("peer", record, [entry()]) == (False, "long-lived-category")
    assert "kernel" in fleet.long_lived_categories()


@pytest.mark.parametrize("value", ["kernel", 7, None, [3, ""]])
def test_malformed_keep_categories_keeps_the_defaults(home, value):
    (home / "state/config.json").write_text(
        json.dumps({"gc": {"keep_categories": value}}), encoding="utf-8")
    assert fleet.long_lived_categories() == fleet.LONG_LIVED_CATEGORIES_DEFAULT


def test_manual_archive_by_name_still_archives_a_kernel_row(home, monkeypatch):
    seed("kernel", category="kernel")
    monkeypatch.setattr(fleet, "_supervisor_gate", lambda *_a, **_k: None)
    args = SimpleNamespace(name="kernel", ttl_hours=None, dry_run=False, nonce=None)
    calls = []
    assert fleet.cmd_archive(args, run=runner([], calls), which=lambda _: "claude") == 0
    assert fleet.load_registry()["workers"]["kernel"]["archived_at"]


# ---- idle stop -----------------------------------------------------------

def test_idle_stop_never_stops_a_kernel_peer(home):
    kernel = seed("kernel", category="kernel")
    live = [{"sessionId": SID, "status": "idle", "pid": 11, "state": "working"}]
    later = datetime.now(timezone.utc) + timedelta(days=1)
    assert fleet.idle_stop_candidates(
        {"kernel": kernel}, live, now=later, caller=None, ttl_minutes=30,
        protected=set()) == []
    ordinary = dict(kernel, category=None)
    assert fleet.idle_stop_candidates(
        {"kernel": ordinary}, live, now=later, caller=None, ttl_minutes=30,
        protected=set()) == [("kernel", SID, "idle-ttl")]
