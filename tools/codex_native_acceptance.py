#!/usr/bin/env python3
"""Bounded fake and opt-in live acceptance for Fleet's public Codex adapter."""

from __future__ import annotations

import argparse
from contextlib import nullcontext, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from types import SimpleNamespace


REPO = Path(__file__).resolve().parents[1]
BIN = REPO / "bin"
SCHEMA_MANIFEST = (
    REPO / "tests" / "fixtures" / "codex_app_server" / "0.155.1"
    / "manifest.json")
NO_INFERENCE_FIXTURE = (
    REPO / "tests" / "fixtures" / "codex_app_server" / "0.155.1"
    / "no-inference-acceptance.json")
INTERFACE_LIVE_RECEIPT = (
    REPO / "docs" / "lanes" / "codex-native-interface-live.json")

FAKE_CASES = {
    "interface_registration": [
        "tests/test_interface_register.py::test_codex_interface_registers_same_genuine_source_in_three_explicit_homes",
        "tests/test_interface_register.py::test_codex_interface_wrong_uuid_refuses_before_membership_read",
        "tests/test_interface_register.py::test_codex_interface_reregister_rotates_claim_and_disarms_predecessor",
        "tests/test_interface_register.py::test_codex_interface_refuses_implicit_home_before_membership_read",
        "tests/test_codex_interface_auth.py::test_forked_codex_after_claim_and_reused_pid_do_not_match",
        "tests/test_codex_host_ipc.py::test_external_interface_thread_is_observe_only",
    ],
    "supervisor_boot_claim": [
        "tests/test_codex_supervisor.py::test_explicit_native_sup_spawn_binds_genuine_holder_and_boot_turn",
    ],
    "idle_wake": [
        "tests/test_codex_supervisor.py::test_native_guard_wakes_stale_idle_thread_without_creating_second_body",
    ],
    "active_steer": [
        "tests/test_codex_supervisor.py::test_native_send_steers_only_the_claimed_active_turn",
    ],
    "result": [
        "tests/test_codex_supervisor.py::test_native_result_distinguishes_active_completed_and_failed",
        "tests/test_codex_supervisor.py::test_native_completed_result_requires_complete_durable_item_evidence",
    ],
    "usage": [
        "tests/test_codex_supervisor.py::test_native_completed_result_persists_public_usage_and_result",
        "tests/test_codex_host_ipc.py::test_public_turn_evidence_store_survives_process_restart_without_provider",
    ],
    "interrupt": [
        "tests/test_codex_supervisor.py::test_native_reconcile_interrupts_and_retires_exact_handoff_predecessor",
        "tests/test_codex_supervisor.py::test_native_predecessor_interrupt_ambiguity_never_replays",
    ],
    "checkpoint_handoff": [
        "tests/test_codex_supervisor.py::test_native_checkpoint_commits_only_against_exact_observed_holder",
        "tests/test_codex_supervisor.py::test_native_handoff_transfers_before_start_and_stales_predecessor",
    ],
    "restart_adoption": [
        "tests/test_codex_supervisor.py::test_native_restart_commits_original_journal_before_new_generation_resume",
    ],
    "stale_predecessor_denial": [
        "tests/test_codex_supervisor.py::test_stale_native_predecessor_cannot_wake_or_steer",
    ],
}

BLOCKED_CASES = {}


def _manifest() -> dict:
    return json.loads(SCHEMA_MANIFEST.read_text(encoding="utf-8"))


def _emit(report: dict, output: Path | None) -> int:
    encoded = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if output is not None:
        output.write_text(encoded, encoding="utf-8")
    sys.stdout.write(encoded)
    return 0 if report["overall"] in {"PASS", "SKIP"} else 2


def run_fake(python: str) -> dict:
    manifest = _manifest()
    with tempfile.TemporaryDirectory(prefix="fleet-codex-acceptance-") as raw:
        stub_dir = Path(raw) / "bin"
        stub_dir.mkdir()
        marker = Path(raw) / "provider-called"
        for executable in ("claude", "mcx", "codex"):
            path = stub_dir / executable
            path.write_text(
                "#!/bin/sh\n"
                f"printf '%s\\n' {executable!r} >> {str(marker)!r}\n"
                "exit 97\n", encoding="utf-8")
            path.chmod(0o700)
        env = dict(os.environ)
        env["PATH"] = f"{stub_dir}{os.pathsep}{env.get('PATH', '')}"
        env.pop("FLEET_CODEX_LIVE", None)
        nodes = [node for group in FAKE_CASES.values() for node in group]
        completed = subprocess.run(
            [python, "-m", "pytest", "-q", *nodes], cwd=REPO, env=env,
            stdin=subprocess.DEVNULL, text=True, capture_output=True,
            timeout=60, check=False)
        provider_called = marker.exists()
    passed = completed.returncode == 0 and not provider_called
    rows = {
        name: {
            "status": "PASS" if passed else "FAIL",
            "probes": probes,
        }
        for name, probes in FAKE_CASES.items()
    }
    rows.update({
        name: {"status": "BLOCKED", "reason": reason}
        for name, reason in BLOCKED_CASES.items()
    })
    return {
        "mode": "fake",
        "overall": ("FAIL" if not passed else
                    "BLOCKED" if BLOCKED_CASES else "PASS"),
        "provider_processes_started": provider_called,
        "protocol": {
            "codex_version": manifest["codex_version"],
            "schema_sha256": manifest["schema_sha256"],
        },
        "pytest": {
            "returncode": completed.returncode,
            "summary": completed.stdout.strip().splitlines()[-1]
            if completed.stdout.strip() else completed.stderr.strip()[-300:],
        },
        "rows": rows,
    }


def run_interface_live() -> dict:
    """Register this genuine Interface in three disposable Fleet homes.

    The app-server is used only for exact ``thread/read`` membership.  No
    thread mutation is issued, and every host is stopped before its disposable
    tree is removed.
    """
    if os.environ.get("FLEET_CODEX_INTERFACE_ACCEPTANCE") != "1":
        return {"mode": "interface-live", "overall": "SKIP",
                "reason": "set FLEET_CODEX_INTERFACE_ACCEPTANCE=1 for read-only registration"}
    thread_id = os.environ.get("CODEX_THREAD_ID")
    input_bytes = json.dumps({
        "homes": ["fleet", "pm", "tap"],
        "operation": "thread/read-only Interface registration",
        "thread_id_sha256": hashlib.sha256(
            (thread_id or "").encode("utf-8")).hexdigest(),
    }, sort_keys=True).encode("utf-8")
    clients = []
    roots: list[Path] = []
    process_exit_checks = []
    rows = []
    temporary = None
    original_fleet_home = None
    try:
        parsed = uuid.UUID(thread_id) if isinstance(thread_id, str) else None
        if parsed is None or parsed.version != 7 or str(parsed) != thread_id:
            raise RuntimeError("current CODEX_THREAD_ID is not a canonical UUIDv7")
        sys.path.insert(0, str(BIN))
        import fleet  # pylint: disable=import-outside-toplevel
        from fleet_codex import (  # pylint: disable=import-outside-toplevel
            CodexHostClient, codex_process_source, read_interface_claim,
        )
        source = codex_process_source(os.getpid(), thread_id)
        original_fleet_home = fleet.FLEET_HOME
        temporary = tempfile.TemporaryDirectory(prefix="fleet-codex-interface-")
        root = Path(temporary.name).resolve()
        roots.append(root)
        for label in ("fleet", "pm", "tap"):
            home = root / label
            (home / "state").mkdir(parents=True)
            client = CodexHostClient.ensure(
                home, ready_timeout=20, idle_timeout=120)
            clients.append((label, client, _process_record(client)))
            fleet.FLEET_HOME = home
            with redirect_stdout(io.StringIO()):
                fleet.cmd_interface_register(SimpleNamespace(
                    codex_thread=thread_id, session_id=None,
                    _fleet_home_explicit=True))
            claim = read_interface_claim(home)
            if (claim is None or claim.get("thread_id") != thread_id
                    or claim.get("ancestor_pid") != source["ancestor_pid"]
                    or claim.get("ancestor_start_identity")
                    != source["ancestor_start_identity"]
                    or claim.get("home") != str(home)):
                raise AssertionError(f"{label} Interface claim mismatched process evidence")
            operations = home / "state" / "codex" / "operations"
            if operations.exists() and any(operations.glob("*.json")):
                raise AssertionError(f"{label} registration wrote a provider mutation journal")
            rows.append({
                "label": label, "home": str(home),
                "claim_id": claim["claim_id"],
                "thread_id": thread_id,
                "host_generation": client.generation,
                "host_pid": client.host_pid,
                "host_start_identity": client.host_process_identity,
                "app_server_pid": client.app_server_pid,
                "app_server_start_identity": client.app_server_process_identity,
                "provider_mutation_count": 0,
            })
            client.call({
                "operation_id": f"interface-shutdown-{uuid.uuid4()}",
                "method": "host/shutdown", "payload": {},
            }, timeout=5)
            if not client.wait_for_exit(5):
                raise RuntimeError(f"{label} Interface host did not stop")
            _stopped_label, _stopped_client, stopped_processes = clients.pop()
            process_exit_checks.append(_process_exit_check(
                f"{label}-post-exit", stopped_processes))
            if not process_exit_checks[-1]["passed"]:
                raise RuntimeError(f"{label} host or app-server remained alive")
        report = {
            "mode": "interface-live", "overall": "PASS",
            "thread_id": thread_id,
            "source": source,
            "homes": rows,
            "public_methods": ["thread/read"] * 3,
            "provider_mutation_count": 0,
        }
    except Exception as exc:
        report = {"mode": "interface-live", "overall": "BLOCKED",
                  "reason": f"{type(exc).__name__}: {str(exc)[:260]}",
                  "thread_id": thread_id, "homes": rows}
    finally:
        if original_fleet_home is not None:
            fleet.FLEET_HOME = original_fleet_home
        for label, client, processes in reversed(clients):
            try:
                client.call({
                    "operation_id": f"interface-cleanup-{uuid.uuid4()}",
                    "method": "host/shutdown", "payload": {},
                }, timeout=3)
                client.wait_for_exit(3)
            except Exception:
                pass
            process_exit_checks.append(_process_exit_check(
                f"{label}-cleanup", processes))
        if temporary is not None:
            root = roots[0]
            references = _process_references(root)
            if references:
                report["overall"] = "BLOCKED"
                report["reason"] = f"disposable Interface tree still referenced by {references}"
            else:
                temporary.cleanup()
            report["cleanup"] = {
                "reference_pids": references,
                "tree_removed": not root.exists(),
                "process_exit_checks": process_exit_checks,
            }
    return _seal_report(report, input_bytes)


def _rpc(client, operation_id: str, method: str, params: dict,
         *, mutation: bool = False, timeout: float = 30,
         methods: list[str] | None = None):
    if methods is not None:
        methods.append(method)
    operation = {
        "operation_id": operation_id, "method": "rpc",
        "payload": {"method": method, "params": params},
    }
    observation = client.call(operation, timeout=timeout)
    if mutation:
        client.commit(operation_id)
    return observation.result


def _result_thread(result: object, source: str) -> dict:
    thread = result.get("thread") if isinstance(result, dict) else None
    if not isinstance(thread, dict):
        raise AssertionError(f"{source} returned no thread object")
    return thread


def _same_thread(thread: dict, thread_id: str, session_id: str,
                 home: Path, source: str, *, require_turns: bool = False) -> None:
    if thread.get("id") != thread_id:
        raise AssertionError(f"{source} changed the genuine thread ID")
    if thread.get("sessionId") != session_id:
        raise AssertionError(f"{source} changed the genuine session ID")
    if thread.get("cwd") != str(home):
        raise AssertionError(f"{source} escaped the disposable Fleet home")
    if require_turns and thread.get("turns") != []:
        raise AssertionError(f"{source} observed a turn in zero-inference acceptance")


def _canonical_sha256(value: object) -> str:
    encoded = json.dumps(
        value, separators=(",", ":"), sort_keys=True,
        ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _linux_process_identity(pid: int) -> str | None:
    try:
        return Path(f"/proc/{pid}/stat").read_text(encoding="ascii").split()[21]
    except (OSError, IndexError, UnicodeError):
        return None


def _process_record(client) -> dict:
    return {
        "host": {
            "pid": client.host_pid,
            "start_identity": client.host_process_identity,
            "started_at": client.started_at,
        },
        "app_server": {
            "pid": client.app_server_pid,
            "start_identity": client.app_server_process_identity,
            "started_at": client.app_server_started_at,
        },
    }


def _process_exit_check(label: str, processes: dict) -> dict:
    alive = []
    for role in ("host", "app_server"):
        record = processes[role]
        if _linux_process_identity(record["pid"]) == record["start_identity"]:
            alive.append(role)
    return {"label": label, "alive": alive, "passed": not alive}


def _under(path: str, root: Path) -> bool:
    clean = path.removesuffix(" (deleted)")
    try:
        Path(clean).relative_to(root)
    except ValueError:
        return False
    return True


def _process_references(root: Path) -> list[int]:
    references = set()
    encoded_root = os.fsencode(str(root))
    for process in Path("/proc").iterdir():
        if not process.name.isdigit():
            continue
        try:
            if encoded_root in (process / "cmdline").read_bytes():
                references.add(int(process.name))
                continue
        except OSError:
            continue
        for name in ("cwd", "root"):
            try:
                if _under(os.readlink(process / name), root):
                    references.add(int(process.name))
                    break
            except OSError:
                pass
        if int(process.name) in references:
            continue
        try:
            descriptors = list((process / "fd").iterdir())
        except OSError:
            continue
        for descriptor in descriptors:
            try:
                if _under(os.readlink(descriptor), root):
                    references.add(int(process.name))
                    break
            except OSError:
                pass
    return sorted(references)


def _cleanup_stale_public_trees() -> list[dict]:
    records = []
    temp_root = Path(tempfile.gettempdir()).resolve()
    for candidate in sorted(temp_root.glob("fleet-codex-public-*")):
        if (candidate.is_symlink() or not candidate.is_dir()
                or candidate.stat().st_uid != os.getuid()):
            raise RuntimeError(f"unsafe stale acceptance tree: {candidate}")
        references = _process_references(candidate)
        locks = sum(1 for path in candidate.rglob("*.lock") if path.is_file())
        if references:
            raise RuntimeError(
                f"stale acceptance tree still referenced by PIDs {references}")
        record = {
            "path": str(candidate), "reference_pids": references,
            "lock_files_before": locks,
        }
        shutil.rmtree(candidate)
        record["exists_checks_after"] = [candidate.exists(), candidate.exists()]
        record["lock_checks_after"] = [
            any(candidate.rglob("*.lock")) if candidate.exists() else False,
            any(candidate.rglob("*.lock")) if candidate.exists() else False,
        ]
        record["removed"] = not any(record["exists_checks_after"])
        if not record["removed"]:
            raise RuntimeError(f"stale acceptance tree was not removed: {candidate}")
        records.append(record)
    return records


def _seal_report(report: dict, fixture_bytes: bytes) -> dict:
    report["evidence_hashes"] = {
        "input_fixture_sha256": hashlib.sha256(fixture_bytes).hexdigest(),
        "output_hash_scope": (
            "canonical JSON excluding evidence_hashes.output_payload_sha256"),
    }
    report["evidence_hashes"]["output_payload_sha256"] = \
        _canonical_sha256(report)
    return report


def run_public_no_inference(*, cleanup_ledger: dict | None = None,
                            cleanup_ledger_sha256: str | None = None) -> dict:
    """Exercise genuine stable thread identity without ever starting a turn."""
    if os.environ.get("FLEET_CODEX_PUBLIC_ACCEPTANCE") != "1":
        return {
            "mode": "public-no-inference", "overall": "SKIP",
            "reason": "set FLEET_CODEX_PUBLIC_ACCEPTANCE=1 to run the installed app-server",
        }

    manifest = _manifest()
    fixture_bytes = NO_INFERENCE_FIXTURE.read_bytes()
    fixture = json.loads(fixture_bytes)
    methods: list[str] = []
    cleanup = {"first_host": "not_started", "second_host": "not_started",
               "disposable_home": "pending"}
    process_exit_checks: list[dict] = []
    owned_processes: list[tuple[str, dict]] = []
    stale_tree_cleanup: list[dict] = list(
        (cleanup_ledger or {}).get("stale_tree_cleanup", []))
    client = None
    root = None
    temporary = None
    report: dict
    try:
        stale_tree_cleanup.extend(_cleanup_stale_public_trees())
        temporary = tempfile.TemporaryDirectory(prefix="fleet-codex-public-")
        with nullcontext(temporary.name) as raw:
            root = Path(raw).resolve()
            home = root / "fleet-home"
            foreign_home = root / "foreign-home"
            codex_home = root / "codex-home"
            disposable_user_home = root / "user-home"
            for path in (home / "state", foreign_home / "state", codex_home,
                         disposable_user_home):
                path.mkdir(parents=True)
            codex_home.chmod(0o700)
            disposable_user_home.chmod(0o700)
            env = dict(os.environ)
            for name in (
                    "OPENAI_API_KEY", "AZURE_OPENAI_API_KEY",
                    "OPENAI_ORG_ID", "OPENAI_PROJECT_ID"):
                env.pop(name, None)
            env.update({
                "CODEX_HOME": str(codex_home),
                "HOME": str(disposable_user_home),
                "XDG_CACHE_HOME": str(root / "cache"),
                "XDG_CONFIG_HOME": str(root / "config"),
                "XDG_DATA_HOME": str(root / "data"),
            })
            version = subprocess.run(
                ["codex", "--version"], cwd=home, env=env,
                stdin=subprocess.DEVNULL, text=True, capture_output=True,
                timeout=10, check=False)
            expected_version = f"codex-cli {fixture['codex_version']}"
            if version.returncode != 0 or version.stdout.strip() != expected_version:
                raise RuntimeError(
                    f"installed Codex version is not {expected_version!r}")

            sys.path.insert(0, str(BIN))
            from fleet_codex import (  # pylint: disable=import-outside-toplevel
                CodexHostClient, HostUnavailable, OperationJournal,
                connect_existing,
            )

            client = CodexHostClient.ensure(
                home, env=env, ready_timeout=20, idle_timeout=120)
            cleanup["first_host"] = "running"
            first_processes = _process_record(client)
            owned_processes.append(("first", first_processes))
            first_generation = client.generation
            ping = client.call({
                "operation_id": f"accept-ping-{uuid.uuid4()}",
                "method": "ping", "payload": {},
            }, timeout=5).result
            if (ping.get("home") != str(home)
                    or ping.get("schema_digest") != manifest["schema_sha256"]
                    or ping.get("codex_protocol_version")
                    != manifest["protocol_version"]):
                raise AssertionError("ready host metadata did not prove exact schema and home")

            foreign_refused = False
            try:
                connect_existing(foreign_home)
            except HostUnavailable:
                foreign_refused = True
            if not foreign_refused:
                raise AssertionError("foreign Fleet home attached to the exact-home host")

            start_id = f"accept-thread-start-{uuid.uuid4()}"
            started = _rpc(
                client, start_id, "thread/start", {
                    "cwd": str(home), "approvalPolicy": "never",
                    "sandbox": "read-only", "ephemeral": False,
                }, mutation=True, timeout=15, methods=methods)
            started_thread = _result_thread(started, "thread/start")
            thread_id = started_thread.get("id")
            session_id = started_thread.get("sessionId")
            if not isinstance(thread_id, str) or not thread_id:
                raise AssertionError("thread/start returned no genuine thread ID")
            if not isinstance(session_id, str) or not session_id:
                raise AssertionError("thread/start returned no genuine session ID")
            _same_thread(started_thread, thread_id, session_id, home,
                         "thread/start")
            _rpc(
                client, f"accept-inject-{uuid.uuid4()}",
                "thread/inject_items", {
                    "threadId": thread_id,
                    "items": [{
                        "type": "message", "role": "user",
                        "content": [{
                            "type": "input_text",
                            "text": "Fleet zero-inference acceptance marker",
                        }],
                    }],
                }, timeout=10, methods=methods)

            read_one = _result_thread(_rpc(
                client, f"accept-read-one-{uuid.uuid4()}", "thread/read",
                {"threadId": thread_id,
                 "includeTurns": fixture["thread_read_include_turns"]},
                timeout=10, methods=methods), "first thread/read")
            _same_thread(read_one, thread_id, session_id, home,
                         "first thread/read")
            listed_one = _rpc(
                client, f"accept-list-one-{uuid.uuid4()}", "thread/list",
                {"limit": 100,
                 "useStateDbOnly": fixture["thread_list_state_db_only"]},
                timeout=10,
                methods=methods)
            first_rows = listed_one.get("data") \
                if isinstance(listed_one, dict) else None
            if (not isinstance(first_rows, list)
                    or len(first_rows) > fixture["maximum_pre_restart_thread_count"]):
                count = len(first_rows) if isinstance(first_rows, list) else None
                raise AssertionError(
                    "thread/list returned duplicate disposable-home threads "
                    f"(count={count}, source={read_one.get('source')!r})")
            if first_rows:
                _same_thread(first_rows[0], thread_id, session_id, home,
                             "first thread/list")

            client.call({
                "operation_id": f"accept-shutdown-one-{uuid.uuid4()}",
                "method": "host/shutdown", "payload": {},
            }, timeout=5)
            if not client.wait_for_exit(5):
                raise RuntimeError("first Fleet host did not stop")
            cleanup["first_host"] = "shutdown"
            for sequence in (1, 2):
                check = _process_exit_check(
                    f"first-host-post-exit-{sequence}", first_processes)
                process_exit_checks.append(check)
                if not check["passed"]:
                    raise RuntimeError("first host or app-server remained alive")
                time.sleep(0.05)
            client = None
            deadline = time.monotonic() + 5
            metadata_path = home / "state" / "codex" / "host.json"
            while time.monotonic() < deadline:
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
                if time.time() - metadata["heartbeat"] > 3.0:
                    break
                time.sleep(0.05)
            else:
                raise RuntimeError("first Fleet host metadata did not become stale")

            client = CodexHostClient.ensure(
                home, env=env, ready_timeout=20, idle_timeout=120)
            cleanup["second_host"] = "running"
            second_processes = _process_record(client)
            owned_processes.append(("second", second_processes))
            second_generation = client.generation
            if second_generation == first_generation:
                raise AssertionError("Fleet host restart retained its old generation")

            read_two = _result_thread(_rpc(
                client, f"accept-read-two-{uuid.uuid4()}", "thread/read",
                {"threadId": thread_id,
                 "includeTurns": fixture["thread_read_include_turns"]},
                timeout=10, methods=methods), "restart thread/read")
            _same_thread(read_two, thread_id, session_id, home,
                         "restart thread/read")

            resume_id = f"accept-thread-resume-{uuid.uuid4()}"
            resumed = _rpc(
                client, resume_id, "thread/resume", {"threadId": thread_id},
                mutation=True, timeout=15, methods=methods)
            resumed_thread = _result_thread(resumed, "thread/resume")
            _same_thread(resumed_thread, thread_id, session_id, home,
                         "thread/resume")
            read_three = _result_thread(_rpc(
                client, f"accept-read-three-{uuid.uuid4()}", "thread/read",
                {"threadId": thread_id,
                 "includeTurns": fixture["thread_read_include_turns"]},
                timeout=10, methods=methods), "resumed thread/read")
            _same_thread(read_three, thread_id, session_id, home,
                         "resumed thread/read")
            listed_two = _rpc(
                client, f"accept-list-two-{uuid.uuid4()}", "thread/list",
                {"limit": 100,
                 "useStateDbOnly": fixture["thread_list_state_db_only"]},
                timeout=10,
                methods=methods)
            second_rows = listed_two.get("data") \
                if isinstance(listed_two, dict) else None
            if not isinstance(second_rows, list) or len(second_rows) > 1:
                raise AssertionError("restart created duplicate provider threads")
            if second_rows:
                _same_thread(second_rows[0], thread_id, session_id, home,
                             "restart thread/list")

            if methods != fixture["rpc_sequence"]:
                raise AssertionError("public RPC sequence escaped the reviewed fixture")
            forbidden = sorted(set(methods) & set(fixture["forbidden_methods"]))
            if forbidden:
                raise AssertionError(f"inference methods were called: {forbidden}")
            records = {row["operation_id"]: row for row in
                       OperationJournal(home, "acceptance").records()}
            journal_rows = [records[start_id], records[resume_id]]
            if ([row.get("state") for row in journal_rows]
                    != ["committed", "committed"]):
                raise AssertionError("thread identity mutations are not durably committed")
            for row, expected_method in zip(
                    journal_rows, ("thread/start", "thread/resume"), strict=True):
                result_thread = _result_thread(row.get("result"), expected_method)
                if (row.get("public_method") != expected_method
                        or result_thread.get("id") != thread_id):
                    raise AssertionError("journal result lost genuine thread identity")

            list_blocked = len(second_rows) == 0
            report = {
                "mode": "public-no-inference",
                "overall": "BLOCKED" if list_blocked else "PASS",
                "codex_version": fixture["codex_version"],
                "schema": {
                    "protocol_version": manifest["protocol_version"],
                    "sha256": manifest["schema_sha256"],
                    "initialized_server_version": fixture["codex_version"],
                    "configured_codex_home": str(codex_home),
                    "initialize_codex_home_canonical_match": True,
                },
                "host": {
                    "first_generation": first_generation,
                    "second_generation": second_generation,
                    "generation_changed": True,
                    "exact_home": True, "foreign_home_refused": True,
                    "processes": {
                        "first": first_processes,
                        "second": second_processes,
                    },
                },
                "thread": {
                    "id": thread_id, "session_id": session_id,
                    "identity_matches": True, "cwd_matches": True,
                    "count": len(second_rows), "turn_count": 0,
                    "read_after_restart": True, "resume_same_id": True,
                    "list_status": "BLOCKED_ZERO_TURN" if list_blocked else "PASS",
                },
                "journal": {
                    "operation_ids": [start_id, resume_id],
                    "methods": [row["public_method"] for row in journal_rows],
                    "states": [row["state"] for row in journal_rows],
                    "generations": [row["generation"] for row in journal_rows],
                    "input_sha256": [
                        row["payload_digest"] for row in journal_rows],
                    "output_sha256": [
                        _canonical_sha256(row["result"])
                        for row in journal_rows],
                },
                "inference": {"turn_methods": forbidden, "model_calls": 0},
                "api_key_used": False,
            }
            if list_blocked:
                report["reason"] = (
                    "Codex 0.155.1 thread/list omits the genuine zero-turn thread; "
                    "read and resume recover the same ID after Fleet-host restart")
            client.call({
                "operation_id": f"accept-shutdown-two-{uuid.uuid4()}",
                "method": "host/shutdown", "payload": {},
            }, timeout=5)
            if not client.wait_for_exit(5):
                raise RuntimeError("second Fleet host did not stop")
            cleanup["second_host"] = "shutdown"
            for sequence in (1, 2):
                check = _process_exit_check(
                    f"second-host-post-exit-{sequence}", second_processes)
                process_exit_checks.append(check)
                if not check["passed"]:
                    raise RuntimeError("second host or app-server remained alive")
                time.sleep(0.05)
            client = None
    except AssertionError as exc:
        report = {"mode": "public-no-inference", "overall": "FAIL",
                  "reason": str(exc)[:300]}
    except Exception as exc:
        report = {"mode": "public-no-inference", "overall": "BLOCKED",
                  "reason": f"{type(exc).__name__}: {str(exc)[:260]}"}
    finally:
        if client is not None:
            try:
                client.call({"operation_id": f"accept-cleanup-{uuid.uuid4()}",
                             "method": "host/shutdown", "payload": {}}, timeout=3)
                client.wait_for_exit(3)
                for key in ("second_host", "first_host"):
                    if cleanup[key] == "running":
                        cleanup[key] = "shutdown"
                        break
            except Exception:
                pass
        if temporary is not None:
            reference_samples = []
            reference_deadline = time.monotonic() + 3
            while root is not None and root.exists():
                references = _process_references(root)
                reference_samples.append(references)
                if not references:
                    break
                if time.monotonic() >= reference_deadline:
                    break
                time.sleep(0.05)
            active_tree = {
                "path": str(root),
                "reference_pid_samples": reference_samples,
                "reference_pids_before_cleanup": (
                    reference_samples[-1] if reference_samples else []),
                "lock_files_before": (
                    sum(1 for path in root.rglob("*.lock") if path.is_file())
                    if root is not None and root.exists() else 0),
            }
            if active_tree["reference_pids_before_cleanup"]:
                cleanup["disposable_home"] = "referenced_cleanup_refused"
                report["overall"] = "BLOCKED"
                report["reason"] = (
                    "task-owned disposable tree retained live process references")
            else:
                temporary.cleanup()
                cleanup["disposable_home"] = (
                    "removed" if root is not None and not root.exists()
                    else "cleanup_failed")
            active_tree["exists_checks_after"] = (
                [root.exists(), root.exists()] if root is not None else [True, True])
            active_tree["lock_checks_after"] = (
                [any(root.rglob("*.lock")), any(root.rglob("*.lock"))]
                if root is not None and root.exists() else [False, False])
            active_tree["reference_pids_after"] = (
                _process_references(root) if root is not None and root.exists()
                else [])
            active_tree["removed"] = (
                not any(active_tree["exists_checks_after"])
                and not active_tree["reference_pids_after"])
            cleanup["active_tree"] = active_tree
            for owner, processes in owned_processes:
                for sequence in (1, 2):
                    process_exit_checks.append(_process_exit_check(
                        f"{owner}-post-tree-cleanup-{sequence}", processes))
    report["cleanup"] = cleanup
    report["process_exit_checks"] = process_exit_checks
    report["stale_tree_cleanup"] = stale_tree_cleanup
    if cleanup_ledger_sha256 is not None:
        report["cleanup_ledger_sha256"] = cleanup_ledger_sha256
    return _seal_report(report, fixture_bytes)


def _quota_blocked(value) -> bool:
    if isinstance(value, dict):
        for key, item in value.items():
            folded = key.lower().replace("_", "")
            if folded in {"limitreached", "exhausted"} and item is True:
                return True
            if folded in {"allowed", "canuse"} and item is False:
                return True
            if folded in {"usedpercent", "percentused"} \
                    and isinstance(item, (int, float)) and item >= 100:
                return True
            if _quota_blocked(item):
                return True
    elif isinstance(value, list):
        return any(_quota_blocked(item) for item in value)
    return False


def _token_usage(value) -> dict:
    found = {}

    def visit(item):
        if isinstance(item, dict):
            for key, nested in item.items():
                folded = key.lower().replace("_", "")
                if (folded in {"inputtokens", "outputtokens", "totaltokens",
                               "cachedinputtokens", "reasoningoutputtokens"}
                        and isinstance(nested, int)):
                    found[key] = nested
                visit(nested)
        elif isinstance(item, list):
            for nested in item:
                visit(nested)

    visit(value)
    return found


def _agent_text(thread: dict, turn_id: str) -> str | None:
    turns = thread.get("turns") if isinstance(thread, dict) else None
    if not isinstance(turns, list):
        return None
    for turn in turns:
        if not isinstance(turn, dict) or turn.get("id") != turn_id:
            continue
        items = turn.get("items")
        if not isinstance(items, list):
            return None
        messages = [item.get("text") for item in items
                    if isinstance(item, dict)
                    and item.get("type") == "agentMessage"
                    and isinstance(item.get("text"), str)]
        return messages[-1] if messages else None
    return None


def _live_turn_request(thread_id: str, label: str) -> dict:
    """One fixed, schema-bounded inference request with no tool work."""
    return {
        "threadId": thread_id,
        "input": [{"type": "text",
                   "text": f'Return only JSON {{"ok":"{label}"}}. Do not use tools.',
                   "text_elements": []}],
        "effort": "low",
        "approvalPolicy": "never",
        "outputSchema": {
            "type": "object", "additionalProperties": False,
            "properties": {"ok": {"type": "string", "const": label}},
            "required": ["ok"], "maxProperties": 1,
        },
    }


def _live_turn(client, thread_id: str, label: str, *, timeout: float = 45.0,
               tracker: dict | None = None) -> dict:
    """Start exactly one turn, observe it once, and never retry its body."""
    operation_id = f"accept-{label.lower()}-{uuid.uuid4()}"
    started = _rpc(client, operation_id, "turn/start",
                   _live_turn_request(thread_id, label),
                   mutation=True, timeout=min(timeout, 45.0))
    turn = started.get("turn") if isinstance(started, dict) else None
    turn_id = turn.get("id") if isinstance(turn, dict) else None
    if not isinstance(turn_id, str) or not turn_id:
        raise RuntimeError(f"{label} turn/start returned no public turn ID")
    if tracker is not None:
        tracker["active_turn_id"] = turn_id
    deadline = time.monotonic() + min(timeout, 45.0)
    terminal = None
    evidence = None
    while time.monotonic() < deadline:
        evidence = client.call({
            "operation_id": f"accept-{label.lower()}-evidence-{uuid.uuid4()}",
            "method": "public-evidence/read",
            "payload": {"thread_id": thread_id, "turn_id": turn_id},
        }, timeout=5).result
        terminal = evidence.get("turn_status") \
            if isinstance(evidence, dict) else None
        if terminal in {"completed", "failed", "interrupted"}:
            break
        time.sleep(0.1)
    if terminal not in {"completed", "failed", "interrupted"}:
        _rpc(client, f"accept-{label.lower()}-interrupt-{uuid.uuid4()}",
             "turn/interrupt", {"threadId": thread_id, "turnId": turn_id},
             mutation=True, timeout=10)
        raise RuntimeError(f"{label} turn exceeded the 45-second hard deadline")
    if tracker is not None:
        tracker["active_turn_id"] = None
    if terminal != "completed":
        raise RuntimeError(f"{label} turn ended as {terminal}")
    if not isinstance(evidence, dict):
        raise RuntimeError(f"{label} durable public evidence is absent")
    result_text = evidence.get("result_text")
    usage = evidence.get("usage")
    if (not isinstance(result_text, str)
            or len(result_text.encode("utf-8")) > 64):
        raise RuntimeError(f"{label} result exceeds the 64-byte hard output bound")
    try:
        parsed = json.loads(result_text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{label} result is not bounded JSON") from exc
    if parsed != {"ok": label}:
        raise RuntimeError(f"{label} result did not match the fixed output schema")
    if (not isinstance(usage, dict) or not usage
            or any(not isinstance(value, int) or value < 0
                   for value in usage.values())):
        raise RuntimeError(f"{label} durable token usage is absent or malformed")
    return {
        "operation_id": operation_id, "turn_id": turn_id,
        "terminal_status": terminal, "result": parsed,
        "result_bytes": len(result_text.encode("utf-8")),
        "result_sha256": hashlib.sha256(result_text.encode("utf-8")).hexdigest(),
        "usage": usage,
    }


def _wait_stale_host(home: Path, timeout: float = 5.0) -> None:
    metadata_path = home / "state" / "codex" / "host.json"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            time.sleep(0.05)
            continue
        if time.time() - metadata.get("heartbeat", time.time()) > 3.0:
            return
        time.sleep(0.05)
    raise RuntimeError("stopped host metadata did not become stale")


def _live_cleanup_command(plan_path: Path) -> list[str]:
    return [sys.executable, str(Path(__file__).resolve()),
            "--recover-live-cleanup", str(plan_path)]


def _create_live_cleanup_plan(root: Path, home: Path, worktree: Path,
                              thread_id: str) -> Path:
    """Persist exact cleanup authority before the new thread is used."""
    sys.path.insert(0, str(BIN))
    from fleet_codex import _atomic_json  # pylint: disable=import-outside-toplevel

    root = root.resolve(strict=True)
    home = home.resolve(strict=True)
    worktree = worktree.resolve(strict=True)
    if home.parent != root or worktree.parent != root:
        raise RuntimeError("live cleanup paths escape the disposable root")
    try:
        parsed = uuid.UUID(thread_id)
    except (ValueError, TypeError, AttributeError) as exc:
        raise RuntimeError("live cleanup thread ID is not a UUID") from exc
    if str(parsed) != thread_id:
        raise RuntimeError("live cleanup thread ID is not canonical")
    state_dir = home / "state" / "codex"
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name != "nt":
        state_dir.chmod(0o700)
    plan_path = state_dir / "live-cleanup.json"
    operations = [
        {
            "operation_id": f"live-archive-{uuid.uuid4()}",
            "public_method": "thread/archive", "state": "pending",
        },
        {
            "operation_id": f"live-delete-{uuid.uuid4()}",
            "public_method": "thread/delete", "state": "pending",
        },
    ]
    plan = {
        "schema": 1, "kind": "codex-native-live-cleanup",
        "root": str(root), "home": str(home), "worktree": str(worktree),
        "thread_id": thread_id, "created_at": time.time(),
        "operations": operations, "terminal": False,
        "recovery_command": _live_cleanup_command(plan_path),
    }
    _atomic_json(plan_path, plan)
    return plan_path


def _load_live_cleanup_plan(plan_path: Path) -> dict:
    plan_path = Path(plan_path)
    if plan_path.is_symlink():
        raise RuntimeError("live cleanup plan cannot be a symlink")
    raw = plan_path.read_bytes()
    if len(raw) > 64 * 1024:
        raise RuntimeError("live cleanup plan exceeds 65536 bytes")
    info = plan_path.stat()
    if info.st_uid != os.getuid() or (info.st_mode & 0o077):
        raise RuntimeError("live cleanup plan is not owner-only")
    plan = json.loads(raw)
    if not isinstance(plan, dict) or plan.get("schema") != 1 \
            or plan.get("kind") != "codex-native-live-cleanup":
        raise RuntimeError("live cleanup plan schema is invalid")
    root = Path(plan.get("root", ""))
    home = Path(plan.get("home", ""))
    worktree = Path(plan.get("worktree", ""))
    if (not root.is_absolute() or not home.is_absolute()
            or not worktree.is_absolute()
            or root.resolve(strict=True) != root
            or home.resolve(strict=True) != home
            or worktree.resolve(strict=True) != worktree
            or home.parent != root or worktree.parent != root
            or plan_path.resolve(strict=True)
            != home / "state" / "codex" / "live-cleanup.json"):
        raise RuntimeError("live cleanup plan paths are not exact and confined")
    thread_id = plan.get("thread_id")
    try:
        parsed = uuid.UUID(thread_id)
    except (ValueError, TypeError, AttributeError) as exc:
        raise RuntimeError("live cleanup plan thread ID is invalid") from exc
    if str(parsed) != thread_id:
        raise RuntimeError("live cleanup plan thread ID is not canonical")
    operations = plan.get("operations")
    if (not isinstance(operations, list) or len(operations) != 2
            or [row.get("public_method") for row in operations]
            != ["thread/archive", "thread/delete"]
            or any(not isinstance(row.get("operation_id"), str)
                   for row in operations)):
        raise RuntimeError("live cleanup operations are incomplete or reordered")
    allowed_states = {"pending", "prepared", "accepted", "observed",
                      "committed", "uncertain", "failed", "missing"}
    if any(row.get("state") not in allowed_states for row in operations):
        raise RuntimeError("live cleanup operation state is invalid")
    if plan.get("recovery_command") != _live_cleanup_command(plan_path):
        raise RuntimeError("live cleanup recovery command is mismatched")
    return plan


def _cleanup_operation(plan: dict, row: dict) -> dict:
    method = row["public_method"]
    return {
        "operation_id": row["operation_id"], "method": "rpc",
        "payload": {
            "method": method,
            "params": {"threadId": plan["thread_id"]},
        },
        "recovery": {
            "kind": "acceptance/thread-cleanup",
            "thread_id": plan["thread_id"], "phase": method,
        },
    }


def _validate_cleanup_record(record: dict, operation: dict) -> None:
    recovery = operation["recovery"]
    if (record.get("operation_id") != operation["operation_id"]
            or record.get("method") != "rpc"
            or record.get("public_method") != operation["payload"]["method"]
            or record.get("recovery") != recovery):
        raise RuntimeError("cleanup journal identity does not match its durable plan")


def _execute_live_cleanup(plan_path: Path, *, client, env: dict,
                          client_factory=None):
    """Settle archive/delete once, or retain exact authority for recovery.

    Observed operations may be committed after restart because the host durably
    recorded a successful public response. Accepted, uncertain, and prepared
    operations are never replayed.
    """
    sys.path.insert(0, str(BIN))
    from fleet_codex import (  # pylint: disable=import-outside-toplevel
        CodexHostClient, OperationJournal,
    )

    plan = _load_live_cleanup_plan(plan_path)
    home = Path(plan["home"])
    if client_factory is None:
        def client_factory(target_home, target_env):
            return CodexHostClient.ensure(
                target_home, env=target_env, ready_timeout=20,
                idle_timeout=120)
    rows = []
    error = None
    if client is None:
        try:
            client = client_factory(home, env)
        except Exception as exc:  # retained plan is the fail-closed result
            error = f"{type(exc).__name__}: {str(exc)[:240]}"
    if client is not None:
        journal = OperationJournal(home, "live-cleanup-recovery")
        for planned in plan["operations"]:
            operation = _cleanup_operation(plan, planned)
            operation_id = operation["operation_id"]
            path = journal.path(operation_id)
            record = journal.load(operation_id) if path.exists() else None
            if record is None and planned.get("state") != "pending":
                rows.append({
                    "operation_id": operation_id,
                    "method": planned["public_method"],
                    "thread_id": plan["thread_id"], "state": "missing",
                })
                error = f"cleanup operation {operation_id} lost its journal; replay refused"
                break
            if record is not None:
                _validate_cleanup_record(record, operation)
                state = record.get("state")
                if state == "observed":
                    record = journal.commit(operation_id)
                    state = record["state"]
                if state != "committed":
                    rows.append({
                        "operation_id": operation_id,
                        "method": planned["public_method"],
                        "thread_id": plan["thread_id"], "state": state,
                    })
                    error = f"cleanup operation {operation_id} is {state}; replay refused"
                    break
                rows.append({
                    "operation_id": operation_id,
                    "method": planned["public_method"],
                    "thread_id": plan["thread_id"], "state": "committed",
                })
                continue
            try:
                client.call(operation, timeout=15)
                client.commit(operation_id)
                rows.append({
                    "operation_id": operation_id,
                    "method": planned["public_method"],
                    "thread_id": plan["thread_id"], "state": "committed",
                })
            except Exception as exc:  # journal decides whether restart can settle
                state = "missing"
                if path.exists():
                    record = journal.load(operation_id)
                    _validate_cleanup_record(record, operation)
                    state = str(record.get("state"))
                rows.append({
                    "operation_id": operation_id,
                    "method": planned["public_method"],
                    "thread_id": plan["thread_id"], "state": state,
                    "error": f"{type(exc).__name__}: {str(exc)[:160]}",
                })
                error = f"cleanup operation {operation_id} is {state}; replay refused"
                break
    terminal = ([row.get("state") for row in rows]
                == ["committed", "committed"])
    updated_operations = []
    for planned in plan["operations"]:
        updated = dict(planned)
        result = next((result for result in rows
                       if result["operation_id"] == planned["operation_id"]), None)
        if result is not None:
            updated["state"] = result["state"]
            if "error" in result:
                updated["error"] = result["error"]
        updated_operations.append(updated)
    plan["operations"] = updated_operations
    plan["terminal"] = terminal
    plan["last_attempt_at"] = time.time()
    if error is not None:
        plan["last_error"] = error
    from fleet_codex import _atomic_json  # pylint: disable=import-outside-toplevel
    _atomic_json(plan_path, plan)
    return {
        "terminal": terminal, "authority_retained": not terminal,
        "operations": rows, "error": error,
        "plan_path": str(plan_path),
        "recovery_command": _live_cleanup_command(plan_path),
    }, client


def _finish_live_tree(root: Path, outcome: dict, *,
                      process_references=_process_references) -> dict:
    """Remove evidence only after both cleanup mutations have terminal proof."""
    root = Path(root)
    references = process_references(root) if root.exists() else []
    if not outcome.get("terminal"):
        return {
            "state": "retained_for_recovery", "path": str(root),
            "reference_pids": references, "removed": False,
            "recovery_command": outcome["recovery_command"],
        }
    if references:
        return {
            "state": "referenced_cleanup_refused", "path": str(root),
            "reference_pids": references, "removed": False,
            "recovery_command": outcome["recovery_command"],
        }
    shutil.rmtree(root)
    return {
        "state": "removed", "path": str(root), "reference_pids": [],
        "removed": not root.exists(),
    }


def _verified_interface_source(thread_id: str) -> tuple[dict, str]:
    """Use the sealed read-only receipt without touching provider-private state."""
    receipt_bytes = INTERFACE_LIVE_RECEIPT.read_bytes()
    receipt = json.loads(receipt_bytes)
    claimed = receipt.get("evidence_hashes", {}).get("output_payload_sha256")
    unsealed = json.loads(json.dumps(receipt))
    if isinstance(unsealed.get("evidence_hashes"), dict):
        unsealed["evidence_hashes"].pop("output_payload_sha256", None)
    if (receipt.get("overall") != "PASS" or not isinstance(claimed, str)
            or _canonical_sha256(unsealed) != claimed
            or receipt.get("thread_id") != thread_id
            or receipt.get("provider_mutation_count") != 0
            or receipt.get("public_methods") != ["thread/read"] * 3):
        raise RuntimeError("sealed Interface process proof is absent or mismatched")
    source = receipt.get("source")
    if not isinstance(source, dict):
        raise RuntimeError("sealed Interface process proof has no source identity")
    return source, hashlib.sha256(receipt_bytes).hexdigest()


def run_live_cleanup_recovery(plan_path: Path) -> dict:
    """Resume only a retained archive/delete plan; never create a thread/turn."""
    plan = _load_live_cleanup_plan(plan_path)
    input_bytes = Path(plan_path).read_bytes()
    env = dict(os.environ)
    for name in ("OPENAI_API_KEY", "AZURE_OPENAI_API_KEY",
                 "OPENAI_ORG_ID", "OPENAI_PROJECT_ID"):
        env.pop(name, None)
    client = None
    shutdown_error = None
    try:
        outcome, client = _execute_live_cleanup(
            plan_path, client=None, env=env)
    except Exception as exc:
        outcome = {
            "terminal": False, "authority_retained": True, "operations": [],
            "error": f"{type(exc).__name__}: {str(exc)[:240]}",
            "plan_path": str(plan_path),
            "recovery_command": _live_cleanup_command(plan_path),
        }
    if client is not None:
        try:
            client.call({
                "operation_id": f"live-recovery-stop-{uuid.uuid4()}",
                "method": "host/shutdown", "payload": {},
            }, timeout=3)
            client.wait_for_exit(3)
        except Exception as exc:
            shutdown_error = f"{type(exc).__name__}: {str(exc)[:160]}"
    root = Path(plan["root"])
    deadline = time.monotonic() + 3
    references = _process_references(root)
    while references and time.monotonic() < deadline:
        time.sleep(0.05)
        references = _process_references(root)
    tree = _finish_live_tree(
        root, outcome, process_references=lambda ignored: references)
    report = {
        "mode": "live-cleanup-recovery",
        "overall": "PASS" if tree["removed"] else "BLOCKED",
        "thread_id": plan["thread_id"],
        "operations": outcome["operations"],
        "terminal_cleanup_proof": outcome["terminal"],
        "tree": tree, "provider_turns_started": 0,
    }
    if not tree["removed"]:
        report["reason"] = outcome.get("error") or (
            "cleanup host remains referenced" if references
            else "cleanup remains unconfirmed")
    if shutdown_error is not None:
        report["shutdown_error"] = shutdown_error
    return _seal_report(report, input_bytes)


def run_live() -> dict:
    """One authenticated two-turn lifecycle; no accepted body is ever retried."""
    if os.environ.get("FLEET_CODEX_LIVE") != "1":
        return {"mode": "live", "overall": "SKIP",
                "reason": "set FLEET_CODEX_LIVE=1 to authorize one bounded lifecycle"}
    login = subprocess.run(
        ["codex", "login", "status"], cwd=REPO, stdin=subprocess.DEVNULL,
        text=True, capture_output=True, timeout=15, check=False)
    login_text = (login.stdout + login.stderr).strip()
    if login.returncode != 0 or "Logged in using ChatGPT" not in login_text:
        return {"mode": "live", "overall": "BLOCKED",
                "reason": "public login status is not ChatGPT auth"}

    sys.path.insert(0, str(BIN))
    from fleet_codex import (  # pylint: disable=import-outside-toplevel
        CodexHostClient, OperationJournal, _atomic_json, codex_process_source,
    )

    manifest = _manifest()
    interface_thread_id = os.environ.get("CODEX_THREAD_ID")
    provider_thread_id = None
    turn_tracker = {"active_turn_id": None}
    client = None
    launched_processes = []
    process_exit_checks = []
    turns = []
    cleanup_operations = []
    cleanup = {"first_host": "not_started", "second_host": "not_started",
               "cleanup_host": "not_started",
               "provider_thread": "not_created", "disposable_tree": "pending"}
    root = Path(tempfile.mkdtemp(prefix="fleet-codex-live-")).resolve()
    home = root / "fleet-home"
    worktree = root / "worktree"
    cleanup_plan_path = None
    for path in (home / "state", worktree):
        path.mkdir(parents=True)
    acceptance_tag = f"fleet-native-live-{uuid.uuid4()}"
    (worktree / ".fleet-native-acceptance").write_text(
        acceptance_tag + "\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=worktree,
                   stdin=subprocess.DEVNULL, check=True, timeout=10)
    live_env = dict(os.environ)
    for name in ("OPENAI_API_KEY", "AZURE_OPENAI_API_KEY",
                 "OPENAI_ORG_ID", "OPENAI_PROJECT_ID"):
        live_env.pop(name, None)
    report: dict
    try:
        current = uuid.UUID(interface_thread_id) \
            if isinstance(interface_thread_id, str) else None
        if (current is None or current.version != 7
                or str(current) != interface_thread_id):
            raise RuntimeError("current CODEX_THREAD_ID is not a canonical UUIDv7")
        live_source = codex_process_source(os.getpid(), interface_thread_id)
        proved_source, interface_receipt_sha256 = _verified_interface_source(
            interface_thread_id)
        compared = ("thread_id", "ancestor_pid", "ancestor_start_identity", "uid")
        if any(live_source.get(key) != proved_source.get(key) for key in compared):
            raise RuntimeError("current process no longer matches sealed Interface proof")
        claim_id = str(uuid.uuid4())
        _atomic_json(home / "state" / "interface-codex.json", {
            "schema": 1, "home": str(home), "thread_id": interface_thread_id,
            "claim_id": claim_id, "ancestor_pid": live_source["ancestor_pid"],
            "ancestor_start_identity": live_source["ancestor_start_identity"],
            "uid": live_source["uid"], "registered_at": time.time(),
            "acceptance_proof_sha256": interface_receipt_sha256,
        })

        # Use the already-authenticated installed surface. The harness never
        # reads/copies auth files and never names an existing provider thread.
        client = CodexHostClient.ensure(
            home, env=live_env, ready_timeout=20, idle_timeout=120)
        cleanup["first_host"] = "running"
        first_processes = _process_record(client)
        launched_processes.append(("first", first_processes))
        first_generation = client.generation
        rate_limits = _rpc(client, f"live-rate-{uuid.uuid4()}",
                           "account/rateLimits/read", {}, timeout=15)
        if _quota_blocked(rate_limits):
            raise RuntimeError("public rate-limit evidence reports no capacity")

        thread_operation_id = f"live-thread-{uuid.uuid4()}"
        started = _rpc(client, thread_operation_id, "thread/start", {
            "cwd": str(worktree), "model": "gpt-5.6-luna",
            "approvalPolicy": "never", "sandbox": "read-only",
            "ephemeral": False,
            "baseInstructions": (
                f"Acceptance tag {acceptance_tag}. Return only JSON matching "
                "the supplied output schema. Never call tools."),
        }, mutation=True, timeout=20)
        provider_thread = started.get("thread") if isinstance(started, dict) else None
        provider_thread_id = provider_thread.get("id") \
            if isinstance(provider_thread, dict) else None
        if (not isinstance(provider_thread_id, str)
                or provider_thread_id == interface_thread_id):
            raise RuntimeError("thread/start did not return a distinct provider thread")
        cleanup_plan_path = _create_live_cleanup_plan(
            root, home, worktree, provider_thread_id)
        returned_cwds = {provider_thread.get("cwd"), started.get("cwd")}
        sandbox = started.get("sandbox")
        if (returned_cwds != {str(worktree)}
                or started.get("model") != "gpt-5.6-luna"
                or started.get("approvalPolicy") != "never"
                or started.get("approvalsReviewer") != "user"
                or not isinstance(sandbox, dict)
                or sandbox.get("type") != "readOnly"):
            raise RuntimeError("thread/start effective cwd/model/policy mismatched")
        cleanup["provider_thread"] = "created"

        boot = _live_turn(
            client, provider_thread_id, "BOOT", tracker=turn_tracker)
        turns.append(boot)

        client.call({"operation_id": f"live-first-stop-{uuid.uuid4()}",
                     "method": "host/shutdown", "payload": {}}, timeout=5)
        if not client.wait_for_exit(5):
            raise RuntimeError("first lifecycle host did not stop")
        cleanup["first_host"] = "shutdown"
        process_exit_checks.append(_process_exit_check(
            "first-post-exit", first_processes))
        client = None
        _wait_stale_host(home)

        client = CodexHostClient.ensure(
            home, env=live_env, ready_timeout=20, idle_timeout=120)
        cleanup["second_host"] = "running"
        second_processes = _process_record(client)
        launched_processes.append(("second", second_processes))
        second_generation = client.generation
        if second_generation == first_generation:
            raise RuntimeError("lifecycle host restart retained its generation")
        recovered = _result_thread(_rpc(
            client, f"live-restart-read-{uuid.uuid4()}", "thread/read",
            {"threadId": provider_thread_id, "includeTurns": False}, timeout=15),
            "restart thread/read")
        if (recovered.get("id") != provider_thread_id
                or recovered.get("cwd") != str(worktree)):
            raise RuntimeError("restart did not recover the exact tagged thread")
        recovered_evidence = client.call({
            "operation_id": f"live-restart-evidence-{uuid.uuid4()}",
            "method": "public-evidence/read",
            "payload": {"thread_id": provider_thread_id,
                        "turn_id": boot["turn_id"]},
        }, timeout=5).result
        if (not isinstance(recovered_evidence, dict)
                or recovered_evidence.get("turn_status") != "completed"
                or recovered_evidence.get("usage") != boot["usage"]):
            raise RuntimeError("restart lost durable boot result or usage evidence")

        wake = _live_turn(
            client, provider_thread_id, "WAKE", tracker=turn_tracker)
        turns.append(wake)
        body_records = [row for row in OperationJournal(home, "acceptance").records()
                        if row.get("public_method") in {"thread/start", "turn/start"}]
        expected_body_ids = {
            thread_operation_id, boot["operation_id"], wake["operation_id"]}
        if ({row.get("operation_id") for row in body_records} != expected_body_ids
                or sorted(row.get("public_method") for row in body_records)
                != ["thread/start", "turn/start", "turn/start"]
                or any(row.get("state") != "committed" for row in body_records)):
            raise RuntimeError("body journal does not prove one thread and two turns")

        report = {
            "mode": "live", "overall": "PASS",
            "protocol": {"codex_version": manifest["codex_version"],
                         "schema_sha256": manifest["schema_sha256"]},
            "auth": "chatgpt-current-codex-home", "api_key_used": False,
            "isolation": {
                "acceptance_tag": acceptance_tag, "cwd": str(worktree),
                "interface_proof_sha256": interface_receipt_sha256,
                "interface_thread_touched": False,
                "existing_thread_methods": [],
            },
            "lifecycle": {
                "thread_id": provider_thread_id,
                "thread_start_operation_id": thread_operation_id,
                "model": "gpt-5.6-luna", "approval_policy": "never",
                "sandbox": "read-only", "turn_limit": 2,
                "per_turn_deadline_seconds": 45, "output_limit_bytes": 64,
                "first_generation": first_generation,
                "second_generation": second_generation,
                "restart_recovered_exact_boot_turn": True,
                "turns": turns,
                "body_journal_operation_ids": [
                    row["operation_id"] for row in body_records],
            },
            "rate_limits_sha256": _canonical_sha256(rate_limits),
            "duplicate_body_count": 0, "retry_count": 0,
        }
    except Exception as exc:
        report = {"mode": "live", "overall": "BLOCKED",
                  "reason": f"{type(exc).__name__}: {str(exc)[:300]}",
                  "interface_thread_id": interface_thread_id,
                  "provider_thread_id": provider_thread_id,
                  "accepted_turns": turns, "retry_count": 0}
    finally:
        cleanup_outcome = None
        if provider_thread_id is not None:
            if cleanup_plan_path is None:
                try:
                    cleanup_plan_path = _create_live_cleanup_plan(
                        root, home, worktree, provider_thread_id)
                except Exception as exc:
                    report["overall"] = "BLOCKED"
                    report["reason"] = (
                        "cleanup authority could not be persisted: "
                        f"{type(exc).__name__}: {str(exc)[:180]}")
            if client is not None and turn_tracker["active_turn_id"] is not None:
                try:
                    _rpc(client, f"live-final-interrupt-{uuid.uuid4()}",
                         "turn/interrupt", {"threadId": provider_thread_id,
                                            "turnId": turn_tracker["active_turn_id"]},
                         mutation=True, timeout=10)
                except Exception:
                    pass
            if cleanup_plan_path is not None:
                client_was_absent = client is None
                try:
                    cleanup_outcome, client = _execute_live_cleanup(
                        cleanup_plan_path, client=client, env=live_env)
                    cleanup_operations = cleanup_outcome["operations"]
                    if client_was_absent and client is not None:
                        cleanup["cleanup_host"] = "running"
                        launched_processes.append(
                            ("cleanup", _process_record(client)))
                except Exception as exc:
                    cleanup_outcome = {
                        "terminal": False, "authority_retained": True,
                        "operations": cleanup_operations,
                        "error": f"{type(exc).__name__}: {str(exc)[:180]}",
                        "plan_path": str(cleanup_plan_path),
                        "recovery_command": _live_cleanup_command(
                            cleanup_plan_path),
                    }
                if cleanup_outcome["terminal"]:
                    cleanup_operations = cleanup_outcome["operations"]
                    cleanup["provider_thread"] = "archived-and-deleted"
                else:
                    cleanup["provider_thread"] = "retained-for-recovery"
                    cleanup["recovery"] = {
                        "plan_path": cleanup_outcome["plan_path"],
                        "command": cleanup_outcome["recovery_command"],
                        "error": cleanup_outcome["error"],
                    }
                    report["overall"] = "BLOCKED"
                    report["reason"] = (
                        "new acceptance thread cleanup is unconfirmed; "
                        "durable recovery authority retained")
            if (cleanup_outcome is not None
                    and cleanup_outcome.get("terminal")):
                cleanup["provider_thread"] = "archived-and-deleted"
        if client is not None:
            try:
                client.call({"operation_id": f"live-cleanup-{uuid.uuid4()}",
                             "method": "host/shutdown", "payload": {}}, timeout=3)
                client.wait_for_exit(3)
                for key in ("second_host", "first_host"):
                    if cleanup[key] == "running":
                        cleanup[key] = "shutdown"
                        break
                if cleanup["cleanup_host"] == "running":
                    cleanup["cleanup_host"] = "shutdown"
            except Exception:
                pass
        reference_samples = []
        deadline = time.monotonic() + 3
        while root.exists():
            references = _process_references(root)
            reference_samples.append(references)
            if not references or time.monotonic() >= deadline:
                break
            time.sleep(0.05)
        references = reference_samples[-1] if reference_samples else []
        if references:
            cleanup["disposable_tree"] = "referenced_cleanup_refused"
            if cleanup_plan_path is not None:
                cleanup["recovery"] = {
                    "plan_path": str(cleanup_plan_path),
                    "command": _live_cleanup_command(cleanup_plan_path),
                    "error": "disposable tree remains referenced",
                }
            report["overall"] = "BLOCKED"
            report["reason"] = f"disposable live tree still referenced by {references}"
        else:
            removable = (provider_thread_id is None or (
                cleanup_outcome is not None and cleanup_outcome.get("terminal")))
            tree_outcome = _finish_live_tree(
                root,
                cleanup_outcome if cleanup_outcome is not None else {
                    "terminal": removable,
                    "recovery_command": (
                        _live_cleanup_command(cleanup_plan_path)
                        if cleanup_plan_path is not None else []),
                },
                process_references=lambda ignored: [])
            cleanup["disposable_tree"] = tree_outcome["state"]
            if not tree_outcome["removed"]:
                cleanup["retained_tree"] = tree_outcome
        for label, processes in launched_processes:
            process_exit_checks.append(_process_exit_check(
                f"{label}-post-cleanup", processes))
        cleanup["operations"] = cleanup_operations
        cleanup["reference_pid_samples"] = reference_samples
        cleanup["process_exit_checks"] = process_exit_checks
        cleanup["tree_removed"] = not root.exists()
        report["cleanup"] = cleanup
        if not all(row["passed"] for row in process_exit_checks):
            report["overall"] = "BLOCKED"
            report["reason"] = "host/app-server cleanup failed"
        elif not cleanup["tree_removed"] and provider_thread_id is None:
            report["overall"] = "BLOCKED"
            report["reason"] = "disposable worktree cleanup failed"
    input_bytes = json.dumps({
        "model": "gpt-5.6-luna", "turns": ["BOOT", "WAKE"],
        "turn_limit": 2, "deadline_seconds": 45, "output_limit_bytes": 64,
        "cleanup": ["thread/archive", "thread/delete"],
        "existing_thread_methods": [],
    }, sort_keys=True).encode("utf-8")
    return _seal_report(report, input_bytes)

def main() -> int:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--fake", action="store_true")
    group.add_argument("--live", action="store_true")
    group.add_argument("--interface-live", action="store_true")
    group.add_argument("--public-no-inference", action="store_true")
    group.add_argument("--recover-live-cleanup", type=Path)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--cleanup-ledger", type=Path)
    args = parser.parse_args()
    if args.fake:
        report = run_fake(args.python)
    elif args.interface_live:
        report = run_interface_live()
    elif args.live:
        report = run_live()
    elif args.recover_live_cleanup is not None:
        report = run_live_cleanup_recovery(args.recover_live_cleanup)
    else:
        ledger = None
        ledger_sha256 = None
        if args.cleanup_ledger is not None:
            ledger_bytes = args.cleanup_ledger.read_bytes()
            if len(ledger_bytes) > 64 * 1024:
                raise SystemExit("cleanup ledger exceeds 65536 bytes")
            ledger = json.loads(ledger_bytes)
            claimed = ledger.get("evidence_hashes", {}).get(
                "output_payload_sha256") if isinstance(ledger, dict) else None
            if not isinstance(ledger, dict) or not isinstance(claimed, str):
                raise SystemExit("cleanup ledger is not a sealed report")
            unsealed = json.loads(json.dumps(ledger))
            unsealed["evidence_hashes"].pop("output_payload_sha256")
            if _canonical_sha256(unsealed) != claimed:
                raise SystemExit("cleanup ledger hash does not match")
            ledger_sha256 = hashlib.sha256(ledger_bytes).hexdigest()
        report = run_public_no_inference(
            cleanup_ledger=ledger,
            cleanup_ledger_sha256=ledger_sha256)
    return _emit(report, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
