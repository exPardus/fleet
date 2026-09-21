"""Default-safe entry points for the bounded native Codex acceptance harness."""

import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import uuid

import pytest


REPO = Path(__file__).resolve().parents[1]
HARNESS = REPO / "tools" / "codex_native_acceptance.py"
NO_INFERENCE_FIXTURE = (
    REPO / "tests" / "fixtures" / "codex_app_server" / "0.155.1"
    / "no-inference-acceptance.json")
NO_INFERENCE_RECEIPT = (
    REPO / "docs" / "lanes" / "codex-native-public-no-inference.json")
INTERFACE_LIVE_RECEIPT = (
    REPO / "docs" / "lanes" / "codex-native-interface-live.json")
BOUNDED_LIVE_RECEIPT = (
    REPO / "docs" / "lanes" / "codex-native-bounded-live.json")


def _harness_scope(name="live_cleanup"):
    scope = {"__name__": name, "__file__": str(HARNESS)}
    exec(compile(HARNESS.read_text(encoding="utf-8"), str(HARNESS), "exec"), scope)
    return scope


class _CleanupClient:
    def __init__(self, home, journal_factory, generation=None, failures=None):
        self.home = home
        self.generation = generation or str(uuid.uuid4())
        self.journal = journal_factory(home, self.generation)
        self.failures = dict(failures or {})
        self.calls = []

    def call(self, operation, timeout):
        self.calls.append(operation)
        record = self.journal.prepare(operation)
        method = record["public_method"]
        mode = self.failures.get(method)
        self.journal.accept(operation["operation_id"])
        if mode == "accepted_timeout":
            raise TimeoutError(f"{method} response lost before observation")
        result = {"ok": True}
        self.journal.observe(operation["operation_id"], result)
        if mode == "observed_timeout":
            raise TimeoutError(f"{method} response lost after observation")
        return SimpleNamespace(result=result)

    def commit(self, operation_id):
        self.journal.commit(operation_id)


def _cleanup_plan(scope, tmp_path):
    root = tmp_path / "fleet-codex-live-owned"
    home = root / "fleet-home"
    worktree = root / "worktree"
    (home / "state").mkdir(parents=True)
    worktree.mkdir()
    return scope["_create_live_cleanup_plan"](
        root, home, worktree,
        "019f22d3-9b4a-7cc3-8a0e-36d4f59106c1")


def test_fake_acceptance_manifest_names_existing_exact_probes():
    scope = {"__name__": "acceptance_manifest", "__file__": str(HARNESS)}
    exec(compile(HARNESS.read_text(encoding="utf-8"), str(HARNESS), "exec"), scope)
    cases = scope["FAKE_CASES"]
    assert set(cases) == {
        "interface_registration", "supervisor_boot_claim", "idle_wake",
        "active_steer", "result", "usage",
        "interrupt", "checkpoint_handoff", "restart_adoption",
        "stale_predecessor_denial",
    }
    for nodes in cases.values():
        for node in nodes:
            relative, test_name = node.split("::", 1)
            source = (REPO / relative).read_text(encoding="utf-8")
            assert f"def {test_name}(" in source
    assert scope["BLOCKED_CASES"] == {}


def test_interface_live_gate_disabled_starts_no_codex_process(tmp_path):
    stub = tmp_path / "codex"
    marker = tmp_path / "called"
    stub.write_text(
        f"#!/bin/sh\nprintf called > {str(marker)!r}\nexit 97\n",
        encoding="utf-8")
    stub.chmod(0o700)
    env = dict(os.environ)
    env.pop("FLEET_CODEX_INTERFACE_ACCEPTANCE", None)
    env["PATH"] = f"{tmp_path}{os.pathsep}{env.get('PATH', '')}"

    completed = subprocess.run(
        [sys.executable, str(HARNESS), "--interface-live"], cwd=REPO, env=env,
        stdin=subprocess.DEVNULL, text=True, capture_output=True,
        timeout=10, check=False)

    assert completed.returncode == 0
    report = json.loads(completed.stdout)
    assert report["mode"] == "interface-live"
    assert report["overall"] == "SKIP"
    assert not marker.exists()


def test_live_gate_disabled_starts_no_codex_process(tmp_path):
    stub = tmp_path / "codex"
    marker = tmp_path / "called"
    stub.write_text(
        f"#!/bin/sh\nprintf called > {str(marker)!r}\nexit 97\n",
        encoding="utf-8")
    stub.chmod(0o700)
    env = dict(os.environ)
    env.pop("FLEET_CODEX_LIVE", None)
    env["PATH"] = f"{tmp_path}{os.pathsep}{env.get('PATH', '')}"

    completed = subprocess.run(
        [sys.executable, str(HARNESS), "--live"], cwd=REPO, env=env,
        stdin=subprocess.DEVNULL, text=True, capture_output=True,
        timeout=10, check=False)

    assert completed.returncode == 0
    assert json.loads(completed.stdout)["overall"] == "SKIP"
    assert not marker.exists()


def test_live_turn_request_has_fixed_schema_and_no_unbounded_input():
    scope = {"__name__": "acceptance_live_request", "__file__": str(HARNESS)}
    exec(compile(HARNESS.read_text(encoding="utf-8"), str(HARNESS), "exec"), scope)

    request = scope["_live_turn_request"](
        "018f22d3-9b4a-7cc3-8a0e-36d4f59106c1", "BOOT")

    assert request["effort"] == "low"
    assert request["approvalPolicy"] == "never"
    assert request["outputSchema"] == {
        "type": "object", "additionalProperties": False,
        "properties": {"ok": {"type": "string", "const": "BOOT"}},
        "required": ["ok"], "maxProperties": 1,
    }
    assert request["input"] == [{
        "type": "text",
        "text": 'Return only JSON {"ok":"BOOT"}. Do not use tools.',
        "text_elements": [],
    }]


def test_public_no_inference_fixture_has_no_turn_or_duplicate_start():
    fixture = json.loads(NO_INFERENCE_FIXTURE.read_text(encoding="utf-8"))

    assert fixture["codex_version"] == "0.155.1"
    assert fixture["rpc_sequence"].count("thread/start") == 1
    assert fixture["rpc_sequence"].count("thread/resume") == 1
    assert fixture["rpc_sequence"].count("thread/inject_items") == 1
    assert set(fixture["rpc_sequence"]).isdisjoint(fixture["forbidden_methods"])
    assert fixture["expected_thread_count"] == 1
    assert fixture["maximum_pre_restart_thread_count"] == 1
    assert fixture["expected_turn_count"] == 0
    assert fixture["thread_read_include_turns"] is False
    assert fixture["thread_list_cwd_filter"] is False
    assert fixture["thread_list_state_db_only"] is False


def test_public_no_inference_gate_disabled_starts_no_codex_process(tmp_path):
    stub = tmp_path / "codex"
    marker = tmp_path / "called"
    stub.write_text(
        f"#!/bin/sh\nprintf called > {str(marker)!r}\nexit 97\n",
        encoding="utf-8")
    stub.chmod(0o700)
    env = dict(os.environ)
    env.pop("FLEET_CODEX_PUBLIC_ACCEPTANCE", None)
    env["PATH"] = f"{tmp_path}{os.pathsep}{env.get('PATH', '')}"

    completed = subprocess.run(
        [sys.executable, str(HARNESS), "--public-no-inference"],
        cwd=REPO, env=env, stdin=subprocess.DEVNULL, text=True,
        capture_output=True, timeout=10, check=False)

    assert completed.returncode == 0
    report = json.loads(completed.stdout)
    assert report["mode"] == "public-no-inference"
    assert report["overall"] == "SKIP"
    assert not marker.exists()


def test_public_no_inference_report_hash_has_explicit_scope():
    scope = {"__name__": "acceptance_hash", "__file__": str(HARNESS)}
    exec(compile(HARNESS.read_text(encoding="utf-8"), str(HARNESS), "exec"), scope)
    report = scope["_seal_report"]({"overall": "BLOCKED"}, b"fixture")
    output_hash = report["evidence_hashes"].pop("output_payload_sha256")

    assert output_hash == scope["_canonical_sha256"](report)
    assert report["evidence_hashes"]["input_fixture_sha256"] == (
        "f16d05ec6b29248d2c61adb1e9263f78e4f7bace1b955014a2d17872cfe4064d")


def test_checked_public_no_inference_receipt_is_sealed_and_clean():
    scope = {"__name__": "acceptance_receipt", "__file__": str(HARNESS)}
    exec(compile(HARNESS.read_text(encoding="utf-8"), str(HARNESS), "exec"), scope)
    report = json.loads(NO_INFERENCE_RECEIPT.read_text(encoding="utf-8"))
    claimed = report["evidence_hashes"].pop("output_payload_sha256")

    assert claimed == scope["_canonical_sha256"](report)
    assert report["schema"]["initialize_codex_home_canonical_match"] is True
    assert report["cleanup"]["active_tree"]["reference_pids_before_cleanup"] == []
    assert report["cleanup"]["active_tree"]["lock_checks_after"] == [False, False]
    assert all(row["passed"] for row in report["process_exit_checks"])
    assert all(row["removed"] for row in report["stale_tree_cleanup"])


@pytest.mark.parametrize("path", [INTERFACE_LIVE_RECEIPT, BOUNDED_LIVE_RECEIPT])
def test_live_receipts_are_sealed(path):
    scope = {"__name__": "acceptance_live_receipt", "__file__": str(HARNESS)}
    exec(compile(HARNESS.read_text(encoding="utf-8"), str(HARNESS), "exec"), scope)
    report = json.loads(path.read_text(encoding="utf-8"))
    claimed = report["evidence_hashes"].pop("output_payload_sha256")

    assert claimed == scope["_canonical_sha256"](report)


def test_checked_interface_live_receipt_has_no_provider_mutation():
    report = json.loads(INTERFACE_LIVE_RECEIPT.read_text(encoding="utf-8"))

    assert report["overall"] == "PASS"
    assert [home["label"] for home in report["homes"]] == ["fleet", "pm", "tap"]
    assert len({home["claim_id"] for home in report["homes"]}) == 3
    assert report["public_methods"] == ["thread/read"] * 3
    assert report["provider_mutation_count"] == 0
    assert report["cleanup"]["reference_pids"] == []
    assert report["cleanup"]["tree_removed"] is True
    assert all(row["passed"] for row in report["cleanup"]["process_exit_checks"])


def test_checked_bounded_live_receipt_proves_exact_blocker_and_cleanup():
    report = json.loads(BOUNDED_LIVE_RECEIPT.read_text(encoding="utf-8"))

    assert report["overall"] == "BLOCKED"
    assert report["reason"] == "RuntimeError: BOOT turn ended as failed"
    assert report["provider_thread_id"]
    assert report["accepted_turns"] == []
    assert report["retry_count"] == 0
    assert [row["method"] for row in report["cleanup"]["operations"]] == [
        "thread/archive", "thread/delete"]
    assert all(row["state"] == "committed"
               for row in report["cleanup"]["operations"])
    assert report["cleanup"]["provider_thread"] == "archived-and-deleted"
    assert report["cleanup"]["disposable_tree"] == "removed"
    assert report["cleanup"]["tree_removed"] is True
    assert all(row["passed"] for row in report["cleanup"]["process_exit_checks"])


def test_corrected_live_path_never_enumerates_or_resumes_existing_threads():
    source = HARNESS.read_text(encoding="utf-8")
    start = source.index("def run_live() -> dict:")
    end = source.index("\ndef main() -> int:", start)
    live_source = source[start:end]

    assert '"thread/list"' not in live_source
    assert '"thread/resume"' not in live_source
    assert '"thread/turns/list"' not in live_source
    assert '"includeTurns": True' not in live_source
    assert '"includeTurns": False' in live_source


@pytest.mark.parametrize("failure_boundary", ["stale_wait", "host2_start"])
def test_live_cleanup_reconnects_after_stale_wait_or_host2_start_failure(
        tmp_path, failure_boundary):
    scope = _harness_scope("cleanup_reconnect")
    sys.path.insert(0, str(REPO / "bin"))
    from fleet_codex import OperationJournal

    plan_path = _cleanup_plan(scope, tmp_path)
    replacement = _CleanupClient(plan_path.parents[2], OperationJournal)
    factory_calls = []

    def reconnect(home, env):
        assert failure_boundary in {"stale_wait", "host2_start"}
        factory_calls.append((home, env))
        return replacement

    outcome, connected = scope["_execute_live_cleanup"](
        plan_path, client=None, env={"PATH": "stub"},
        client_factory=reconnect)

    assert connected is replacement
    assert factory_calls == [(plan_path.parents[2], {"PATH": "stub"})]
    assert [row["payload"]["method"] for row in replacement.calls] == [
        "thread/archive", "thread/delete"]
    assert outcome["terminal"] is True
    assert [row["state"] for row in outcome["operations"]] == [
        "committed", "committed"]


@pytest.mark.parametrize("failed_method", ["thread/archive", "thread/delete"])
def test_live_cleanup_response_loss_retains_journal_tree_and_recovery_command(
        tmp_path, failed_method):
    scope = _harness_scope(f"cleanup_loss_{failed_method}")
    sys.path.insert(0, str(REPO / "bin"))
    from fleet_codex import OperationJournal

    plan_path = _cleanup_plan(scope, tmp_path)
    home = plan_path.parents[2]
    client = _CleanupClient(
        home, OperationJournal, failures={failed_method: "accepted_timeout"})

    outcome, _ = scope["_execute_live_cleanup"](
        plan_path, client=client, env={})
    scope["_finish_live_tree"](
        plan_path.parents[3], outcome, process_references=lambda root: [])

    assert outcome["terminal"] is False
    assert outcome["authority_retained"] is True
    assert outcome["recovery_command"][-2:] == [
        "--recover-live-cleanup", str(plan_path)]
    assert plan_path.exists()
    assert plan_path.parents[3].exists()
    methods = [row["payload"]["method"] for row in client.calls]
    assert methods == (["thread/archive"] if failed_method == "thread/archive"
                       else ["thread/archive", "thread/delete"])
    records = {row["public_method"]: row for row in
               OperationJournal(home, "inspect").records()}
    assert records[failed_method]["state"] == "accepted"
    if failed_method == "thread/archive":
        assert "thread/delete" not in records
    replacement = _CleanupClient(home, OperationJournal)
    still_ambiguous, _ = scope["_execute_live_cleanup"](
        plan_path, client=replacement, env={})
    assert still_ambiguous["terminal"] is False
    assert replacement.calls == []


@pytest.mark.parametrize("lost_method", ["thread/archive", "thread/delete"])
def test_live_cleanup_restart_commits_observed_response_loss_without_replay(
        tmp_path, lost_method):
    scope = _harness_scope(f"cleanup_restart_{lost_method}")
    sys.path.insert(0, str(REPO / "bin"))
    from fleet_codex import OperationJournal

    plan_path = _cleanup_plan(scope, tmp_path)
    home = plan_path.parents[2]
    first = _CleanupClient(
        home, OperationJournal, failures={lost_method: "observed_timeout"})
    first_outcome, _ = scope["_execute_live_cleanup"](
        plan_path, client=first, env={})
    assert first_outcome["terminal"] is False

    second = _CleanupClient(home, OperationJournal)
    recovered, _ = scope["_execute_live_cleanup"](
        plan_path, client=second, env={})

    assert recovered["terminal"] is True
    assert [row["payload"]["method"] for row in second.calls] == (
        ["thread/delete"] if lost_method == "thread/archive" else [])
    records = {row["public_method"]: row for row in
               OperationJournal(home, "inspect").records()}
    assert records["thread/archive"]["state"] == "committed"
    assert records["thread/delete"]["state"] == "committed"


def test_live_cleanup_host_reconnect_failure_keeps_exact_recovery_authority(tmp_path):
    scope = _harness_scope("cleanup_host_failure")
    plan_path = _cleanup_plan(scope, tmp_path)

    def unavailable(home, env):
        raise RuntimeError("replacement host did not become ready")

    outcome, connected = scope["_execute_live_cleanup"](
        plan_path, client=None, env={}, client_factory=unavailable)
    tree = scope["_finish_live_tree"](
        plan_path.parents[3], outcome, process_references=lambda root: [])

    assert outcome["terminal"] is False
    assert connected is None
    assert outcome["authority_retained"] is True
    assert "replacement host did not become ready" in outcome["error"]
    assert tree["state"] == "retained_for_recovery"
    assert plan_path.exists()


@pytest.mark.skipif(
    os.environ.get("FLEET_CODEX_LIVE") != "1",
    reason="set FLEET_CODEX_LIVE=1 for one real ChatGPT-authenticated turn")
def test_live_public_protocol_minimal_turn():
    completed = subprocess.run(
        [sys.executable, str(HARNESS), "--live"], cwd=REPO,
        stdin=subprocess.DEVNULL, text=True, capture_output=True,
        timeout=150, check=False)
    report = json.loads(completed.stdout)
    if report["overall"] == "BLOCKED":
        pytest.skip(f"BLOCKED: {report['reason']}")
    assert completed.returncode == 0
    assert report["overall"] == "PASS"
    assert report["auth"] == "chatgpt-current-codex-home"
    assert report["api_key_used"] is False
    lifecycle = report["lifecycle"]
    assert lifecycle["turn_limit"] == 2
    assert lifecycle["output_limit_bytes"] == 64
    assert [turn["result"] for turn in lifecycle["turns"]] == [
        {"ok": "BOOT"}, {"ok": "WAKE"}]
    assert all(turn["terminal_status"] == "completed"
               for turn in lifecycle["turns"])
    assert lifecycle["restart_recovered_exact_boot_turn"] is True
    assert report["retry_count"] == 0
    assert report["isolation"]["interface_thread_touched"] is False
    assert report["isolation"]["existing_thread_methods"] == []
    assert [row["method"] for row in report["cleanup"]["operations"]] == [
        "thread/archive", "thread/delete"]
    assert all(row["state"] == "committed"
               for row in report["cleanup"]["operations"])
    assert report["cleanup"]["disposable_tree"] == "removed"
    assert report["cleanup"]["tree_removed"] is True


@pytest.mark.skipif(
    os.environ.get("FLEET_CODEX_PUBLIC_ACCEPTANCE") != "1",
    reason="set FLEET_CODEX_PUBLIC_ACCEPTANCE=1 for zero-inference app-server acceptance")
def test_real_public_protocol_without_inference():
    completed = subprocess.run(
        [sys.executable, str(HARNESS), "--public-no-inference"], cwd=REPO,
        stdin=subprocess.DEVNULL, text=True, capture_output=True,
        timeout=60, check=False)
    report = json.loads(completed.stdout)
    if report["overall"] == "BLOCKED":
        pytest.skip(f"BLOCKED: {report['reason']}")
    assert completed.returncode == 0
    assert report["overall"] == "PASS"
    assert report["codex_version"] == "0.155.1"
    assert report["thread"]["count"] == 1
    assert report["thread"]["turn_count"] == 0
    assert report["host"]["generation_changed"] is True
    assert report["journal"]["states"] == ["committed", "committed"]
    assert report["inference"]["turn_methods"] == []
