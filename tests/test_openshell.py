"""Tests for the name-parameterized sandbox handles.

The point of this module is that a sandbox name reaches every openshell
command, so these assert on the argv rather than on outcomes — an argv missing
its name is the exact failure that makes sharding silently address the wrong
container.
"""

import json
import subprocess

import pytest

from strat_creator_eval import openshell
from strat_creator_eval.openshell import Sandbox


@pytest.fixture
def calls(monkeypatch):
    """Record every subprocess argv the module issues."""
    recorded: list[list[str]] = []

    def fake_run(args, **kwargs):
        recorded.append(list(args))
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(openshell.subprocess, "run", fake_run)
    return recorded


class TestNaming:
    def test_every_command_carries_the_name(self, calls, monkeypatch):
        """The regression this whole module exists to prevent: agentic-ci's
        wrapper hardcodes "ci", so a shard that slipped through it would
        address the primary sandbox instead of its own."""
        monkeypatch.setattr(openshell, "resolve_endpoints", lambda _, **_kwargs: [])
        sb = Sandbox("ci-3")

        sb.exists()
        sb.create()
        sb.upload("/tmp/x")
        sb.download("/sandbox/w", "/tmp/out")
        sb.exec_raw(["true"])
        sb.exec_in_workdir("/sandbox/w", "true")
        sb.delete()

        assert all("ci-3" in argv for argv in calls), [a for a in calls if "ci-3" not in a]
        assert not any("ci" in argv for argv in calls), "bare 'ci' must never appear"


class TestCreate:
    def test_argv_matches_what_agentic_ci_would_build(self, calls, monkeypatch):
        """Kept identical so a single-shard run is the run it always was."""
        monkeypatch.setattr(openshell, "resolve_endpoints", lambda _, **_kwargs: [])

        Sandbox("ci").create(image="quay.io/example/img:latest")

        assert calls[0] == [
            "openshell",
            "sandbox",
            "create",
            "--name",
            "ci",
            "--no-tty",
            "--no-auto-providers",
            "--provider",
            openshell.provider.PROVIDER_NAME,
            "--from",
            "quay.io/example/img:latest",
            "--detach",
            "--",
            "sleep",
            "infinity",
        ]

    def test_no_image_omits_the_from_flag(self, calls, monkeypatch):
        monkeypatch.setattr(openshell, "resolve_endpoints", lambda _, **_kwargs: [])
        Sandbox("ci").create()
        assert "--from" not in calls[0]

    def test_policy_is_applied_per_sandbox(self, calls, monkeypatch):
        """Policy is sandbox-scoped, so every shard needs its own update or
        its judges lose egress."""
        monkeypatch.setattr(
            openshell, "resolve_endpoints", lambda _, **_kwargs: ["example.com:443:full"]
        )

        Sandbox("ci-1").create()

        policy = next(argv for argv in calls if argv[:3] == ["openshell", "policy", "update"])
        assert policy[:4] == ["openshell", "policy", "update", "--wait"]
        assert policy[-1] == "ci-1"
        assert "example.com:443:full" in policy
        assert "/usr/local/bin/claude" in policy

    def test_no_endpoints_skips_the_policy_call(self, calls, monkeypatch):
        monkeypatch.setattr(openshell, "resolve_endpoints", lambda _, **_kwargs: [])
        Sandbox("ci").create()
        assert len(calls) == 1

    def test_gcp_endpoints_are_bound_to_the_provider_per_sandbox(self, monkeypatch):
        written = {}
        policy = {
            "policy": {
                "network_policies": {"api": {"endpoints": [{"host": "aiplatform.googleapis.com"}]}}
            }
        }

        def fake_run(args, **_kwargs):
            if args[:4] == ["openshell", "policy", "get", "--base"]:
                return subprocess.CompletedProcess(args, 0, stdout=json.dumps(policy), stderr="")
            if args[:3] == ["openshell", "policy", "set"]:
                import yaml

                written["name"] = args[-1]
                written["policy"] = yaml.safe_load(open(args[args.index("--policy") + 1]))
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

        monkeypatch.setattr(openshell.subprocess, "run", fake_run)
        seen = {}

        def endpoints(_path, **kwargs):
            seen.update(kwargs)
            return ["aiplatform.googleapis.com:443:read-write"]

        monkeypatch.setattr(openshell, "resolve_endpoints", endpoints)

        Sandbox("ci-3").create(auth_mode="vertex")

        endpoint = written["policy"]["network_policies"]["api"]["endpoints"][0]
        assert written["name"] == "ci-3"
        assert endpoint["credential_binding"] == {"provider": openshell.provider.PROVIDER_NAME}
        assert endpoint["allow_uninspected_credentials"] is True
        assert seen["auth_mode"] == "vertex"


class TestDelete:
    def test_absent_sandbox_is_not_deleted(self, monkeypatch):
        """`openshell sandbox delete` on a name that never existed is noise in
        a teardown that may already be handling a failure."""
        monkeypatch.setattr(Sandbox, "exists", lambda self: False)
        seen: list[list[str]] = []
        monkeypatch.setattr(
            openshell.subprocess,
            "run",
            lambda args, **kw: seen.append(list(args)) or subprocess.CompletedProcess(args, 0),
        )

        Sandbox("ci-9").delete()

        assert seen == []

    def test_delete_never_raises(self, monkeypatch):
        """Teardown runs in a finally; a raising delete would mask the real
        failure and skip the sandboxes after it."""
        monkeypatch.setattr(Sandbox, "exists", lambda self: True)
        monkeypatch.setattr(
            openshell.subprocess,
            "run",
            lambda args, **kw: subprocess.CompletedProcess(args, 1),
        )

        Sandbox("ci-9").delete()  # must not raise


class TestExec:
    def test_exec_in_workdir_sources_env_and_sets_pythonpath(self, calls):
        Sandbox("ci-2").exec_in_workdir("/sandbox/workspace", "python3 x.py")

        script = calls[0][-1]
        assert script.startswith(f". {openshell.ENV_SCRIPT} &&")
        assert "cd /sandbox/workspace" in script
        assert "PYTHONPATH=/sandbox/workspace/.python-packages:$PYTHONPATH" in script
        assert script.endswith("python3 x.py")

    def test_exec_raw_does_not_wrap(self, calls):
        Sandbox("ci").exec_raw(["echo", "hi"])
        assert calls[0][-2:] == ["echo", "hi"]


class TestWriteEnvScript:
    def test_uploads_then_moves_into_place(self, calls, monkeypatch):
        """The harness scripts source a fixed path, so the uploaded temp file
        has to be renamed to it inside the sandbox."""
        Sandbox("ci-1").write_env_script(["export FOO=1"], {}, "claude-opus-4-6")

        upload, move = calls[0], calls[1]
        assert upload[:5] == ["openshell", "sandbox", "upload", "--no-git-ignore", "ci-1"]
        assert "mv " in move[-1]
        assert openshell.ENV_SCRIPT in move[-1]

    def test_carries_harness_lines_extra_env_and_model(self, monkeypatch):
        written: dict[str, str] = {}

        def capture_upload(self, local_path):
            written["body"] = open(local_path).read()

        monkeypatch.setattr(Sandbox, "upload", capture_upload)
        monkeypatch.setattr(Sandbox, "exec_raw", lambda self, cmd, **kw: None)

        Sandbox("ci").write_env_script(
            ["export ANTHROPIC_VERTEX_PROJECT_ID=p"],
            {"GITHUB_PR_NUMBER": "42"},
            "claude-opus-4-6",
        )

        body = written["body"]
        assert "export ANTHROPIC_VERTEX_PROJECT_ID=p" in body
        assert "export GITHUB_PR_NUMBER=42" in body
        assert "export AGENT_MODEL=claude-opus-4-6" in body

    def test_quotes_hostile_values(self, monkeypatch):
        """extra_env comes from CI variables; an unquoted value with a space or
        a semicolon would run as shell."""
        written: dict[str, str] = {}
        monkeypatch.setattr(Sandbox, "upload", lambda self, p: written.update(body=open(p).read()))
        monkeypatch.setattr(Sandbox, "exec_raw", lambda self, cmd, **kw: None)

        Sandbox("ci").write_env_script([], {"CI_JOB_NAME": "a b; rm -rf /"}, "m")

        assert "export CI_JOB_NAME='a b; rm -rf /'" in written["body"]

    def test_temp_file_is_cleaned_up(self, monkeypatch):
        paths: list[str] = []
        monkeypatch.setattr(Sandbox, "upload", lambda self, p: paths.append(p))
        monkeypatch.setattr(Sandbox, "exec_raw", lambda self, cmd, **kw: None)

        Sandbox("ci").write_env_script([], {}, "m")

        import os

        assert not os.path.exists(paths[0])


class TestExecToFile:
    """A sharded run's output is only worth having when something goes wrong,
    and the things that go wrong kill the process before a buffer is printed."""

    def test_child_writes_the_file_directly(self, tmp_path, monkeypatch):
        """Not parent-side buffering: a killed shard has to leave behind
        whatever it managed to print."""
        log = tmp_path / "shard-ci-1.log"
        captured = {}

        class _Proc:
            def wait(self):
                return 0

        def fake_popen(args, stdout=None, stderr=None):
            captured["args"] = list(args)
            captured["stdout_is_file"] = hasattr(stdout, "write")
            captured["stderr"] = stderr
            stdout.write("live output\n")
            return _Proc()

        monkeypatch.setattr(openshell.subprocess, "Popen", fake_popen)

        rc = Sandbox("ci-1").exec_to_file("/sandbox/workspace", "python3 x.py", log)

        assert rc == 0
        assert captured["stdout_is_file"]
        assert captured["stderr"] is subprocess.STDOUT
        assert log.read_text() == "live output\n"

    def test_carries_the_sandbox_name_and_env(self, tmp_path, monkeypatch):
        captured = {}

        class _Proc:
            def wait(self):
                return 0

        monkeypatch.setattr(
            openshell.subprocess,
            "Popen",
            lambda args, **kw: captured.update(args=list(args)) or _Proc(),
        )

        Sandbox("ci-7").exec_to_file("/sandbox/workspace", "run", tmp_path / "l.log")

        assert "ci-7" in captured["args"]
        assert openshell.ENV_SCRIPT in captured["args"][-1]

    def test_returns_the_exit_code(self, tmp_path, monkeypatch):
        class _Proc:
            def wait(self):
                return 3

        monkeypatch.setattr(openshell.subprocess, "Popen", lambda args, **kw: _Proc())

        assert Sandbox("ci").exec_to_file("/w", "cmd", tmp_path / "l.log") == 3

    def test_creates_the_log_directory(self, tmp_path, monkeypatch):
        class _Proc:
            def wait(self):
                return 0

        monkeypatch.setattr(openshell.subprocess, "Popen", lambda args, **kw: _Proc())
        log = tmp_path / "eval-results" / "shard-ci.log"

        Sandbox("ci").exec_to_file("/w", "cmd", log)

        assert log.is_file()
