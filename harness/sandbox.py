"""
harness/sandbox.py — Docker-based sandboxed execution environment.

Spins up an isolated Docker container per task run, mounts the task's
repo directory, enforces timeouts, and tears down on completion or error.
"""

import os
import time
import logging
import tarfile
import io
import json
import tempfile
import shutil
from pathlib import Path
from typing import Optional, Tuple

import docker
from docker.errors import DockerException, ContainerError, APIError

logger = logging.getLogger(__name__)

# Default container settings
DEFAULT_IMAGE = "python:3.11-slim"
DEFAULT_MEMORY = "512m"
DEFAULT_CPU_QUOTA = 100000  # 100% of one CPU
SETUP_TIMEOUT = 60  # seconds to pull/start image


class SandboxError(Exception):
    """Raised when the sandbox encounters an unrecoverable error."""


class Sandbox:
    """
    Manages an isolated Docker container for a single task run.

    Usage:
        with Sandbox(task_path="/path/to/task_001_fix_bug", timeout=120) as sb:
            result = sb.run_command("python -c 'print(1+1)'")
    """

    def __init__(
        self,
        task_path: str,
        timeout: int = 120,
        image: str = DEFAULT_IMAGE,
        memory_limit: str = DEFAULT_MEMORY,
        network_disabled: bool = True,
    ):
        self.task_path = Path(task_path).resolve()
        self.timeout = timeout
        self.image = image
        self.memory_limit = memory_limit
        self.network_disabled = network_disabled

        self._client: Optional[docker.DockerClient] = None
        self._container = None
        self._started_at: Optional[float] = None

    # ------------------------------------------------------------------
    # Context manager
    # ------------------------------------------------------------------

    def __enter__(self) -> "Sandbox":
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.teardown()
        return False  # do not suppress exceptions

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Pull image if needed and start the container."""
        try:
            self._client = docker.from_env()
        except DockerException as exc:
            raise SandboxError(f"Cannot connect to Docker daemon: {exc}") from exc

        repo_path = self.task_path / "repo"
        if not repo_path.exists():
            raise SandboxError(f"Repo path does not exist: {repo_path}")

        logger.info(
            "Starting sandbox container | image=%s | task=%s",
            self.image,
            self.task_path.name,
        )

        try:
            self._container = self._client.containers.run(
                image=self.image,
                command="tail -f /dev/null",  # keep-alive
                detach=True,
                mem_limit=self.memory_limit,
                cpu_quota=DEFAULT_CPU_QUOTA,
                network_disabled=self.network_disabled,
                working_dir="/workspace",
                volumes={
                    str(repo_path): {
                        "bind": "/workspace",
                        "mode": "rw",
                    }
                },
                remove=False,
                tty=False,
                labels={"codeagentbench": "true"},
            )
            self._started_at = time.time()
            logger.info("Container started: %s", self._container.short_id)
        except (APIError, DockerException) as exc:
            raise SandboxError(f"Failed to start container: {exc}") from exc

        # Install pytest inside the container (needed for verifier)
        self.run_command("pip install pytest --quiet", timeout=SETUP_TIMEOUT)

    def teardown(self) -> None:
        """Stop and remove the container."""
        if self._container is not None:
            try:
                self._container.stop(timeout=5)
                self._container.remove(force=True)
                logger.info("Container torn down: %s", self._container.short_id)
            except (APIError, DockerException) as exc:
                logger.warning("Error during container teardown: %s", exc)
            finally:
                self._container = None

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------

    def run_command(
        self,
        command: str,
        workdir: str = "/workspace",
        timeout: Optional[int] = None,
    ) -> dict:
        """
        Execute a shell command inside the container.

        Returns:
            {
                "stdout": str,
                "stderr": str,
                "exit_code": int,
                "timed_out": bool,
                "elapsed_seconds": float,
            }
        """
        if self._container is None:
            raise SandboxError("Sandbox is not running. Call start() first.")

        effective_timeout = timeout or self.timeout
        elapsed_budget = self._remaining_budget()
        if elapsed_budget <= 0:
            return self._timeout_result("Global task timeout exceeded")
        effective_timeout = min(effective_timeout, elapsed_budget)

        logger.debug("Running command: %s", command)
        start = time.time()

        try:
            exit_code, output = self._container.exec_run(
                cmd=["bash", "-c", command],
                workdir=workdir,
                demux=True,
                tty=False,
            )
            elapsed = time.time() - start

            stdout_bytes, stderr_bytes = output if output else (b"", b"")
            stdout = (stdout_bytes or b"").decode("utf-8", errors="replace")
            stderr = (stderr_bytes or b"").decode("utf-8", errors="replace")

            return {
                "stdout": stdout,
                "stderr": stderr,
                "exit_code": exit_code,
                "timed_out": False,
                "elapsed_seconds": round(elapsed, 3),
            }
        except DockerException as exc:
            elapsed = time.time() - start
            logger.error("Command execution error: %s", exc)
            return {
                "stdout": "",
                "stderr": str(exc),
                "exit_code": -1,
                "timed_out": False,
                "elapsed_seconds": round(elapsed, 3),
            }

    def copy_file_to_container(self, local_path: str, container_path: str) -> None:
        """Copy a local file into the container."""
        if self._container is None:
            raise SandboxError("Sandbox is not running.")
        local_path = Path(local_path)
        if not local_path.exists():
            raise FileNotFoundError(f"Local file not found: {local_path}")

        # Build a tar in-memory
        tar_stream = io.BytesIO()
        with tarfile.open(fileobj=tar_stream, mode="w") as tar:
            tar.add(str(local_path), arcname=Path(container_path).name)
        tar_stream.seek(0)

        container_dir = str(Path(container_path).parent)
        self._container.put_archive(container_dir, tar_stream)

    def read_file_from_container(self, container_path: str) -> str:
        """Read a text file from inside the container."""
        if self._container is None:
            raise SandboxError("Sandbox is not running.")
        try:
            bits, _ = self._container.get_archive(container_path)
            tar_stream = io.BytesIO(b"".join(bits))
            with tarfile.open(fileobj=tar_stream) as tar:
                members = tar.getmembers()
                if not members:
                    return ""
                f = tar.extractfile(members[0])
                return f.read().decode("utf-8", errors="replace") if f else ""
        except APIError as exc:
            logger.warning("Could not read file %s: %s", container_path, exc)
            return ""

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _remaining_budget(self) -> float:
        """Seconds remaining before the global task timeout."""
        if self._started_at is None:
            return float(self.timeout)
        return self.timeout - (time.time() - self._started_at)

    @staticmethod
    def _timeout_result(reason: str) -> dict:
        return {
            "stdout": "",
            "stderr": reason,
            "exit_code": -1,
            "timed_out": True,
            "elapsed_seconds": 0.0,
        }

    @property
    def is_running(self) -> bool:
        if self._container is None:
            return False
        try:
            self._container.reload()
            return self._container.status == "running"
        except DockerException:
            return False

    @property
    def container_id(self) -> Optional[str]:
        return self._container.short_id if self._container else None
