"""Name-parameterized OpenShell sandbox handles.

agentic-ci's ``backends/openshell/sandbox`` module hardcodes
``SANDBOX_NAME = "ci"`` as a module global and bakes it into all eight of its
CLI calls, so one process can only ever address one sandbox. That is fine for
a single-sandbox run and fatal for a sharded one: a module global cannot hold
a different value per concurrently running shard, which rules out
monkeypatching it as well as using it.

The openshell CLI itself is name-addressed throughout (``sandbox create
--name``, ``sandbox get NAME``, ``exec --name``, ``upload NAME``, ``download
NAME``, ``delete NAME``, ``policy update ... NAME``), so nothing here
reimplements behaviour — it just passes a name the wrapper won't. The argv
built by :meth:`Sandbox.create` is deliberately identical to what
``sandbox.create()`` produces, so a single-shard run is the same run it was.

The *host*-level pieces stay with agentic-ci: the gateway and the credential
provider are shared by every sandbox in the job and must be started once and
stopped once, which is exactly what ``OpenShellBackend.setup()``/``stop()``
bundle together with the per-sandbox work and why they can't be reused here.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import tempfile
import time
from typing import TYPE_CHECKING, Any

import yaml
from agentic_ci.backends.openshell import gateway, provider
from agentic_ci.backends.openshell.policy import build_credential_binding_patch, resolve_endpoints
from agentic_ci.backends.openshell.sandbox import AGENT_BINARY_PATHS

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

# Where the sourced env script lands inside every sandbox. Matches
# OpenShellBackend._ENV_SCRIPT — the harness scripts source this path.
ENV_SCRIPT = "/tmp/.agentic-ci-env.sh"


def ensure_host_services(auth_mode: str) -> None:
    """Start the gateway and configure the credential provider, once per job.

    Both are host-level and shared by every sandbox, so this must not be
    called per shard — ``gateway.start()`` is idempotent-ish via
    ``is_running()`` but ``provider.setup()`` is not free, and more
    importantly the teardown side is destructive: ``gateway.stop()`` would
    take every other shard's sandbox down with it.
    """
    if not gateway.is_running():
        print("  Starting OpenShell gateway", flush=True)
        gateway.start()
    else:
        print("  OpenShell gateway already running", flush=True)
    provider.setup(auth_mode=auth_mode)


def stop_host_services() -> None:
    """Stop the gateway. Call once, after every sandbox is deleted."""
    gateway.stop()


class Sandbox:
    """One named OpenShell sandbox.

    Every method is a thin wrapper over the corresponding ``openshell``
    subcommand with ``self.name`` threaded through.
    """

    def __init__(self, name: str) -> None:
        self.name = name

    def __repr__(self) -> str:
        return f"Sandbox({self.name!r})"

    # --- lifecycle ---------------------------------------------------------

    def exists(self) -> bool:
        """Return True if a sandbox by this name is already present."""
        return (
            subprocess.run(
                ["openshell", "sandbox", "get", self.name],
                capture_output=True,
                check=False,
            ).returncode
            == 0
        )

    def create(self, image: str | None = None, auth_mode: str | None = None) -> None:
        """Create the sandbox and apply the network policy to it.

        Policy is applied per sandbox, so this runs once per shard. The
        endpoint list comes from agentic-ci so a sharded run and a
        single-sandbox run get the same egress.
        """
        args = [
            "openshell",
            "sandbox",
            "create",
            "--name",
            self.name,
            "--no-tty",
            "--no-auto-providers",
            "--provider",
            provider.PROVIDER_NAME,
        ]
        if image:
            args.extend(["--from", image])
        # The trailing command is the sandbox's canonical main process. It must
        # stay alive while the runner uploads files and executes eval steps.
        args.extend(["--detach", "--", "sleep", "infinity"])
        subprocess.run(args, check=True)
        self._apply_policy(auth_mode)

    def _apply_policy(self, auth_mode: str | None) -> None:
        endpoints = resolve_endpoints(None, auth_mode=auth_mode)
        if not endpoints:
            return
        args = ["openshell", "policy", "update", "--wait"]
        for binary in AGENT_BINARY_PATHS:
            args.extend(["--binary", binary])
        for endpoint in endpoints:
            args.extend(["--add-endpoint", endpoint])
        args.append(self.name)
        subprocess.run(args, check=True)
        self._apply_credential_bindings()

    def _apply_credential_bindings(self) -> None:
        """Bind GCP policy endpoints to the shared provider for this shard."""
        result = subprocess.run(
            ["openshell", "policy", "get", "--base", "-o", "json", self.name],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            return
        try:
            policy = json.loads(result.stdout)
        except (TypeError, json.JSONDecodeError):
            return
        patched = build_credential_binding_patch(policy)
        if patched is None:
            return

        path = ""
        try:
            with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as handle:
                yaml.safe_dump(patched, handle, default_flow_style=False)
                path = handle.name
            subprocess.run(
                [
                    "openshell",
                    "policy",
                    "set",
                    "--wait",
                    "--policy",
                    path,
                    self.name,
                ],
                check=True,
            )
        finally:
            if path:
                os.unlink(path)

    def delete(self) -> None:
        """Delete the sandbox if it exists. Never raises."""
        if not self.exists():
            return
        subprocess.run(
            ["openshell", "sandbox", "delete", self.name],
            check=False,
        )

    # --- transfer ----------------------------------------------------------

    def upload(self, local_path: str) -> None:
        """Upload a local file or directory. It lands at /sandbox/<basename>."""
        subprocess.run(
            ["openshell", "sandbox", "upload", "--no-git-ignore", self.name, local_path],
            check=True,
        )

    def download(self, sandbox_path: str, local_dest: str, *, check: bool = True) -> int:
        """Download a path out of the sandbox.

        ``check=False`` is for the shard merge, where a shard that produced no
        run directory should be reported rather than abort the whole eval.
        """
        return subprocess.run(
            ["openshell", "sandbox", "download", self.name, sandbox_path, local_dest],
            check=check,
        ).returncode

    # --- execution ---------------------------------------------------------

    def exec_raw(
        self,
        cmd: list[str],
        *,
        capture: bool = False,
        check: bool = True,
    ) -> subprocess.CompletedProcess[Any]:
        """Run argv inside the sandbox with no env sourcing or cwd change."""
        args = ["openshell", "sandbox", "exec", "--name", self.name, "--no-tty", "--", *cmd]
        kwargs: dict[str, Any] = {"check": check}
        if capture:
            kwargs["capture_output"] = True
            kwargs["text"] = True
        return subprocess.run(args, **kwargs)

    def exec_in_workdir(
        self,
        workdir: str,
        cmd: str,
        *,
        capture: bool = False,
        check: bool = True,
    ) -> subprocess.CompletedProcess[Any]:
        """Run a shell command with the env script sourced and PYTHONPATH set."""
        bash_cmd = (
            f". {ENV_SCRIPT} && cd {shlex.quote(workdir)} && "
            f"PYTHONPATH={workdir}/.python-packages:$PYTHONPATH "
            f"{cmd}"
        )
        return self.exec_raw(["bash", "-c", bash_cmd], capture=capture, check=check)

    def exec_to_file(
        self,
        workdir: str,
        cmd: str,
        log_path: Path,
    ) -> int:
        """Run a command in the sandbox, streaming its output to ``log_path``.

        Returns the exit code. Never raises on a non-zero exit — the caller
        decides what a failing step means.

        The child writes the file directly rather than the parent buffering and
        writing at the end, which is the whole point: a sharded run that is
        killed (job timeout, OOM, a quota storm taking every shard down at
        once) still leaves everything each shard managed to print. Buffering
        loses all of it, and a run long enough to need sharding is exactly the
        run most likely to be killed.

        stderr is merged into stdout so the file reads in the order the step
        actually produced it.
        """
        bash_cmd = (
            f". {ENV_SCRIPT} && cd {shlex.quote(workdir)} && "
            f"PYTHONPATH={workdir}/.python-packages:$PYTHONPATH "
            f"{cmd}"
        )
        args = [
            "openshell",
            "sandbox",
            "exec",
            "--name",
            self.name,
            "--no-tty",
            "--",
            "bash",
            "-c",
            bash_cmd,
        ]
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("w") as handle:
            return subprocess.Popen(args, stdout=handle, stderr=subprocess.STDOUT).wait()

    def write_env_script(
        self,
        env_lines: list[str],
        extra_env: Mapping[str, str],
        model: str,
    ) -> None:
        """Write the sourced env script into this sandbox.

        Reimplements ``OpenShellBackend._write_env_script`` because that method
        routes through the name-hardcoded ``sandbox.upload``/``exec_cmd``. The
        content is the same: the harness's own lines, then the CI context vars,
        then AGENT_MODEL. OTEL is off, matching how this runner already called
        it (``_write_env_script(model)`` with no otel_port).
        """
        lines = [*env_lines, "export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1"]
        lines.extend(f"export {key}={shlex.quote(val)}" for key, val in extra_env.items())
        lines.append(f"export AGENT_MODEL={shlex.quote(model)}")

        with tempfile.NamedTemporaryFile(
            mode="w", prefix="agentic-ci-env-", suffix=".sh", delete=False
        ) as handle:
            handle.write("\n".join(lines) + "\n")
            local_path = handle.name
        try:
            self.upload(local_path)
            self.exec_raw(
                [
                    "bash",
                    "-c",
                    f"mv {shlex.quote(os.path.basename(local_path))} {ENV_SCRIPT}",
                ]
            )
        finally:
            os.unlink(local_path)

    # --- provisioning ------------------------------------------------------

    def provision(self, *, image: str | None, workdir: str, auth_mode: str) -> float:
        """Create the sandbox and upload the workdir. Returns seconds taken.

        Timed because this is the per-shard fixed cost that decides how wide
        sharding is worth going: podman runs on the **vfs** storage driver in
        CI (the docker executor has no user namespaces), so there is no
        copy-on-write and each sandbox is a full copy of the image plus a full
        copy of the workspace.
        """
        started = time.monotonic()
        self.create(image=image, auth_mode=auth_mode)
        self.upload(workdir)
        return time.monotonic() - started
