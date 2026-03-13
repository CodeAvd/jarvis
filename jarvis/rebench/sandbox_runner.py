from __future__ import annotations

import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from threading import Thread

from ..config import Settings
from .artifacts import append_text, build_workspace_patch, ensure_attempt_dir, read_text, write_text
from .schemas import SandboxPolicy, SandboxRunRequest, SandboxRunResult, SandboxStatus, SimulatedSandboxError


class SandboxConfigurationError(RuntimeError):
    """Raised when the configured sandbox backend cannot run safely."""


@dataclass(slots=True)
class _CommandResult:
    exit_code: int | None
    timed_out: bool


@dataclass(slots=True)
class PreparedWorkspace:
    source_dir: Path
    pristine_dir: Path
    workspace_dir: Path


class SandboxRunner:
    def __init__(self, *, settings: Settings, backend: str | None = None) -> None:
        self.settings = settings
        self.backend = backend or settings.sandbox_backend
        self._ready_images: set[str] = set()

    def default_policy(self) -> SandboxPolicy:
        image = self.settings.sandbox_image_tag if self.backend == "docker" else self.settings.sandbox_image
        return SandboxPolicy(
            backend=self.backend,
            image=image,
            timeout_seconds=self.settings.sandbox_timeout_seconds,
            memory_mb=self.settings.sandbox_memory_mb,
            cpu_count=self.settings.sandbox_cpu_count,
            network_enabled=self.settings.sandbox_network_enabled,
        )

    def ensure_runtime_ready(self, policy: SandboxPolicy | None = None, *, rebuild_image: bool = False) -> None:
        policy = policy or self.default_policy()
        if policy.backend != "docker":
            return
        if policy.image in self._ready_images and not rebuild_image:
            return
        if shutil.which("docker") is None:
            raise SandboxConfigurationError("Docker backend requested but `docker` is not installed or not on PATH.")

        self._run_cli(["docker", "--version"])
        self._run_cli(["docker", "info"])
        image_exists = self._docker_image_exists(policy.image)
        if rebuild_image or not image_exists:
            if not rebuild_image and not self.settings.sandbox_build_if_missing:
                raise SandboxConfigurationError(
                    f"Docker image `{policy.image}` is missing and SANDBOX_BUILD_IF_MISSING is disabled."
                )
            self._build_sandbox_image(policy.image)
        self._ready_images.add(policy.image)

    def prepare_workspace(self, task: SandboxRunRequest | object, attempt_dir: Path) -> PreparedWorkspace:
        if isinstance(task, SandboxRunRequest):
            task_spec = task.task
        else:
            task_spec = task
        source_dir = task_spec.resolve_workspace_source(self.settings.repo_root)
        if not source_dir.exists():
            raise SandboxConfigurationError(f"Workspace source does not exist: {source_dir}")

        pristine_dir = attempt_dir / "pristine"
        workspace_dir = attempt_dir / "sandbox_sys"
        if pristine_dir.exists():
            shutil.rmtree(pristine_dir)
        if workspace_dir.exists():
            shutil.rmtree(workspace_dir)
        shutil.copytree(source_dir, pristine_dir)
        shutil.copytree(source_dir, workspace_dir)
        return PreparedWorkspace(source_dir=source_dir, pristine_dir=pristine_dir, workspace_dir=workspace_dir)

    def collect_failure_context(
        self,
        *,
        request: SandboxRunRequest,
        prepared_workspace: PreparedWorkspace,
    ) -> str:
        attempt_dir = ensure_attempt_dir(request.artifacts_dir, request.attempt_index)
        stdout_path = attempt_dir / "pre_patch_stdout.log"
        stderr_path = attempt_dir / "pre_patch_stderr.log"
        write_text(stdout_path, "")
        write_text(stderr_path, "")

        if request.policy.backend == "stub":
            message = "Stub baseline failure output: expected failing target tests before patch generation.\n"
            write_text(stderr_path, message)
            return message

        self.ensure_runtime_ready(request.policy)
        executed_commands: list[str] = []
        setup_result = self._run_command_group(
            request.task.setup_commands,
            request=request,
            workspace_dir=prepared_workspace.workspace_dir,
            stdout_path=stdout_path,
            stderr_path=stderr_path,
            executed_commands=executed_commands,
            phase_name="pre_patch_setup",
        )
        if setup_result.timed_out:
            return read_text(stdout_path) + read_text(stderr_path)
        test_commands = request.task.target_test_commands or request.task.regression_test_commands
        self._run_command_group(
            test_commands,
            request=request,
            workspace_dir=prepared_workspace.workspace_dir,
            stdout_path=stdout_path,
            stderr_path=stderr_path,
            executed_commands=executed_commands,
            phase_name="pre_patch_tests",
        )
        return read_text(stdout_path) + read_text(stderr_path)

    def run(self, request: SandboxRunRequest) -> SandboxRunResult:
        if request.policy.backend == "stub":
            return self._run_stub(request)
        attempt_dir = ensure_attempt_dir(request.artifacts_dir, request.attempt_index)
        prepared_workspace = self.prepare_workspace(request, attempt_dir)
        return self.run_prepared_workspace(
            request=request,
            prepared_workspace=prepared_workspace,
            include_setup=True,
            include_agent_command=True,
        )

    def run_prepared_workspace(
        self,
        *,
        request: SandboxRunRequest,
        prepared_workspace: PreparedWorkspace,
        include_setup: bool,
        include_agent_command: bool,
    ) -> SandboxRunResult:
        if request.policy.backend == "stub":
            return self._run_stub(request)

        self.ensure_runtime_ready(request.policy)
        attempt_dir = ensure_attempt_dir(request.artifacts_dir, request.attempt_index)
        stdout_path = attempt_dir / "stdout.log"
        stderr_path = attempt_dir / "stderr.log"
        patch_path = attempt_dir / "workspace_diff.patch"
        write_text(stdout_path, "")
        write_text(stderr_path, "")

        executed_commands: list[str] = []
        target_tests_passed = False
        regression_tests_passed = False
        exit_code: int | None = 0
        timed_out = False
        failure_summary: str | None = None
        status = SandboxStatus.PASSED
        started = time.monotonic()

        if include_setup:
            setup_result = self._run_command_group(
                request.task.setup_commands,
                request=request,
                workspace_dir=prepared_workspace.workspace_dir,
                stdout_path=stdout_path,
                stderr_path=stderr_path,
                executed_commands=executed_commands,
                phase_name="setup",
            )
            if setup_result.timed_out:
                timed_out = True
                status = SandboxStatus.TIMED_OUT
                failure_summary = "timeout"
            elif (setup_result.exit_code or 0) != 0:
                status = SandboxStatus.FAILED
                exit_code = setup_result.exit_code
                failure_summary = "setup_command_failed"

        if not timed_out and status == SandboxStatus.PASSED and include_agent_command and request.task.agent_command:
            agent_result = self._run_command_group(
                [request.task.agent_command],
                request=request,
                workspace_dir=prepared_workspace.workspace_dir,
                stdout_path=stdout_path,
                stderr_path=stderr_path,
                executed_commands=executed_commands,
                phase_name="agent",
            )
            if agent_result.timed_out:
                timed_out = True
                status = SandboxStatus.TIMED_OUT
                failure_summary = "timeout"
            elif (agent_result.exit_code or 0) != 0:
                status = SandboxStatus.FAILED
                exit_code = agent_result.exit_code
                failure_summary = "agent_command_failed"

        if not timed_out and status == SandboxStatus.PASSED:
            target_result = self._run_command_group(
                request.task.target_test_commands,
                request=request,
                workspace_dir=prepared_workspace.workspace_dir,
                stdout_path=stdout_path,
                stderr_path=stderr_path,
                executed_commands=executed_commands,
                phase_name="target_tests",
            )
            if target_result.timed_out:
                timed_out = True
                status = SandboxStatus.TIMED_OUT
                failure_summary = "timeout"
            else:
                target_tests_passed = (target_result.exit_code or 0) == 0
                exit_code = target_result.exit_code
                failure_summary = None if target_tests_passed else "target_tests_failed"

        if not timed_out and status == SandboxStatus.PASSED:
            regression_result = self._run_command_group(
                request.task.regression_test_commands,
                request=request,
                workspace_dir=prepared_workspace.workspace_dir,
                stdout_path=stdout_path,
                stderr_path=stderr_path,
                executed_commands=executed_commands,
                phase_name="regression_tests",
            )
            if regression_result.timed_out:
                timed_out = True
                status = SandboxStatus.TIMED_OUT
                failure_summary = "timeout"
            else:
                regression_tests_passed = (regression_result.exit_code or 0) == 0
                exit_code = regression_result.exit_code if regression_result.exit_code is not None else exit_code
                if not regression_tests_passed:
                    failure_summary = "regression_tests_failed"
            if not timed_out and (not target_tests_passed or not regression_tests_passed):
                status = SandboxStatus.FAILED

        patch_text, touched_files = build_workspace_patch(
            prepared_workspace.pristine_dir,
            prepared_workspace.workspace_dir,
        )
        write_text(patch_path, patch_text)

        duration_ms = round((time.monotonic() - started) * 1000, 2)
        return SandboxRunResult(
            run_id=request.run_id,
            task_id=request.task.task_id,
            status=status,
            artifacts_dir=attempt_dir,
            stdout_path=stdout_path,
            stderr_path=stderr_path,
            patch_path=patch_path,
            attempt_index=request.attempt_index,
            duration_ms=duration_ms,
            executed_commands=executed_commands,
            target_tests_passed=target_tests_passed,
            regression_tests_passed=regression_tests_passed,
            timed_out=timed_out,
            exit_code=None if timed_out else exit_code,
            touched_files=touched_files,
            failure_summary=failure_summary,
        )

    def _run_stub(self, request: SandboxRunRequest) -> SandboxRunResult:
        attempt_dir = ensure_attempt_dir(request.artifacts_dir, request.attempt_index)
        stdout_path = attempt_dir / "stdout.log"
        stderr_path = attempt_dir / "stderr.log"
        patch_path = attempt_dir / "workspace_diff.patch"
        stdout_text = "stub sandbox executed successfully\n"
        stderr_text = ""
        status = SandboxStatus.PASSED
        exit_code = 0
        timed_out = False
        failure_summary = None
        target_tests_passed = True
        regression_tests_passed = True
        touched_files = ["app/math_ops.py"]
        patch_text = "--- app/math_ops.py\n+++ app/math_ops.py\n@@\n-return a - b\n+return a + b\n"

        if request.simulate_error == SimulatedSandboxError.SYNTAX_ERROR:
            status = SandboxStatus.FAILED
            exit_code = 1
            failure_summary = "syntax_error"
            target_tests_passed = False
            regression_tests_passed = False
            stderr_text = 'File "app/math_ops.py", line 1\n    def broken(:\n              ^\nSyntaxError: invalid syntax\n'
        elif request.simulate_error == SimulatedSandboxError.TEST_FAILURE:
            status = SandboxStatus.FAILED
            exit_code = 1
            failure_summary = "target_tests_failed"
            target_tests_passed = False
            regression_tests_passed = True
            stderr_text = "AssertionError: expected 4 but got 5\n"
        elif request.simulate_error == SimulatedSandboxError.TIMEOUT:
            status = SandboxStatus.TIMED_OUT
            exit_code = None
            timed_out = True
            failure_summary = "timeout"
            target_tests_passed = False
            regression_tests_passed = False
            stderr_text = "Sandbox execution exceeded timeout budget.\n"
        elif request.simulate_error == SimulatedSandboxError.TOOL_CRASH:
            status = SandboxStatus.TOOL_ERROR
            exit_code = 2
            failure_summary = "tool_crash"
            target_tests_passed = False
            regression_tests_passed = False
            stderr_text = "Sandbox backend crashed before finishing the command.\n"

        write_text(stdout_path, stdout_text)
        write_text(stderr_path, stderr_text)
        write_text(patch_path, patch_text)

        return SandboxRunResult(
            run_id=request.run_id,
            task_id=request.task.task_id,
            status=status,
            artifacts_dir=attempt_dir,
            stdout_path=stdout_path,
            stderr_path=stderr_path,
            patch_path=patch_path,
            attempt_index=request.attempt_index,
            duration_ms=10.0,
            executed_commands=request.task.setup_commands + [request.task.agent_command] + request.task.target_test_commands + request.task.regression_test_commands,
            target_tests_passed=target_tests_passed,
            regression_tests_passed=regression_tests_passed,
            timed_out=timed_out,
            exit_code=exit_code,
            touched_files=touched_files,
            failure_summary=failure_summary,
        )

    def _run_command_group(
        self,
        commands: list[str],
        *,
        request: SandboxRunRequest,
        workspace_dir: Path,
        stdout_path: Path,
        stderr_path: Path,
        executed_commands: list[str],
        phase_name: str,
    ) -> _CommandResult:
        if not commands:
            return _CommandResult(exit_code=0, timed_out=False)
        for command in commands:
            executed_commands.append(command)
            append_text(stdout_path, f"$ [{phase_name}] {command}\n")
            container_name = self._build_container_name(request.run_id, request.attempt_index, phase_name)
            result = self._run_docker_process(
                command=command,
                workspace_dir=workspace_dir,
                policy=request.policy,
                container_name=container_name,
                stdout_path=stdout_path,
                stderr_path=stderr_path,
            )
            if result.timed_out or result.exit_code != 0:
                return result
        return _CommandResult(exit_code=0, timed_out=False)

    def _run_docker_process(
        self,
        *,
        command: str,
        workspace_dir: Path,
        policy: SandboxPolicy,
        container_name: str,
        stdout_path: Path,
        stderr_path: Path,
    ) -> _CommandResult:
        docker_command = self._build_docker_command(command, workspace_dir, policy, container_name=container_name)
        process = subprocess.Popen(
            docker_command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        threads = self._start_stream_threads(process, stdout_path, stderr_path)
        try:
            exit_code = process.wait(timeout=policy.timeout_seconds)
        except subprocess.TimeoutExpired:
            self._cleanup_container(container_name)
            process.kill()
            exit_code = None
            timed_out = True
        else:
            timed_out = False
        finally:
            self._join_stream_threads(threads)
        return _CommandResult(exit_code=exit_code, timed_out=timed_out)

    def _start_stream_threads(
        self,
        process: subprocess.Popen[str],
        stdout_path: Path,
        stderr_path: Path,
    ) -> list[Thread]:
        threads: list[Thread] = []
        if process.stdout is not None:
            thread = Thread(target=self._stream_pipe, args=(process.stdout, stdout_path), daemon=True)
            thread.start()
            threads.append(thread)
        if process.stderr is not None:
            thread = Thread(target=self._stream_pipe, args=(process.stderr, stderr_path), daemon=True)
            thread.start()
            threads.append(thread)
        return threads

    def _join_stream_threads(self, threads: list[Thread]) -> None:
        for thread in threads:
            thread.join(timeout=1.0)

    def _stream_pipe(self, pipe, output_path: Path) -> None:
        try:
            for line in iter(pipe.readline, ""):
                append_text(output_path, line)
        finally:
            pipe.close()

    def _cleanup_container(self, container_name: str) -> None:
        self._run_cli(["docker", "kill", container_name], check=False)
        self._run_cli(["docker", "rm", "-f", container_name], check=False)

    def _build_container_name(self, run_id: str, attempt_index: int, phase_name: str) -> str:
        raw = f"jarvis-rebench-{run_id}-{attempt_index}-{phase_name}".lower()
        normalized = "".join(char if char.isalnum() or char == "-" else "-" for char in raw)
        while "--" in normalized:
            normalized = normalized.replace("--", "-")
        return normalized[:63].strip("-") or "jarvis-rebench"

    def _build_docker_command(
        self,
        command: str,
        workspace_dir: Path,
        policy: SandboxPolicy,
        *,
        container_name: str,
    ) -> list[str]:
        docker_command = [
            "docker",
            "run",
            "--rm",
            "--name",
            container_name,
            "--workdir",
            "/workspace",
            "--volume",
            f"{workspace_dir}:/workspace:rw",
            "--volume",
            f"{self.settings.repo_root}:/jarvis_src:ro",
            "--memory",
            f"{policy.memory_mb}m",
            "--cpus",
            str(policy.cpu_count),
        ]
        if not policy.network_enabled:
            docker_command.extend(["--network", "none"])
        for env_entry in policy.env_allowlist:
            docker_command.extend(["--env", env_entry])
        docker_command.extend([policy.image, "/bin/sh", "-lc", command])
        return docker_command

    def _build_sandbox_image(self, image_tag: str) -> None:
        dockerfile_path = self.settings.sandbox_dockerfile_path
        if not dockerfile_path.exists():
            raise SandboxConfigurationError(f"Sandbox Dockerfile does not exist: {dockerfile_path}")
        self._run_cli(
            [
                "docker",
                "build",
                "-f",
                str(dockerfile_path),
                "-t",
                image_tag,
                str(self.settings.repo_root),
            ]
        )

    def _docker_image_exists(self, image_tag: str) -> bool:
        completed = self._run_cli(["docker", "image", "inspect", image_tag], check=False)
        return completed.returncode == 0

    def _run_cli(self, args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
        completed = subprocess.run(
            args,
            capture_output=True,
            text=True,
            check=False,
        )
        if check and completed.returncode != 0:
            raise SandboxConfigurationError((completed.stderr or completed.stdout or f"Command failed: {' '.join(args)}").strip())
        return completed
