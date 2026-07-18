"""
harness/verifier_engine.py — Post-run verification using the task's test suite.

After the agent run completes, this module:
  1. Copies the task's verifier/ directory into the sandbox.
  2. Runs pytest test_verifier.py inside the container.
  3. Captures pass/fail counts and the diff similarity score.
  4. Returns a structured VerificationResult.
"""

import json
import logging
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from harness.sandbox import Sandbox, SandboxError

logger = logging.getLogger(__name__)


@dataclass
class VerificationResult:
    task_id: str
    passed: int
    failed: int
    errors: int
    total_tests: int
    success: bool                       # all tests passed
    diff_similarity_score: float        # 0.0 – 1.0
    per_file_scores: dict               # per-file breakdown
    raw_output: str
    exit_code: int
    timed_out: bool = False
    error: Optional[str] = None


class VerifierEngine:
    """
    Runs the task's pytest verifier inside the sandbox and returns results.

    Args:
        task_id: The task identifier.
        task_path: Path to the task directory (contains verifier/).
        sandbox: An active (and already populated) Sandbox instance.
    """

    def __init__(self, task_id: str, task_path: Path, sandbox: Sandbox):
        self.task_id = task_id
        self.task_path = Path(task_path)
        self.sandbox = sandbox
        self.verifier_path = self.task_path / "verifier"
        self.score_output_path = "/tmp/similarity_score.json"

    def run(self) -> VerificationResult:
        """Execute the verifier and return a structured result."""
        if not self.verifier_path.exists():
            return self._error_result("Verifier directory not found")

        # Step 1: Copy verifier files into container
        copy_error = self._copy_verifier_to_container()
        if copy_error:
            return self._error_result(copy_error)

        # Step 2: Install pytest (might already be installed, idempotent)
        self.sandbox.run_command("pip install pytest --quiet 2>/dev/null")

        # Step 3: Run the verifier test
        env_vars = (
            f"REPO_PATH=/workspace "
            f"SCORE_OUTPUT_PATH={self.score_output_path}"
        )
        cmd = (
            f"{env_vars} python -m pytest /verifier/test_verifier.py "
            f"--tb=short -q 2>&1"
        )
        result = self.sandbox.run_command(cmd, workdir="/workspace")
        output = result["stdout"] + result["stderr"]
        exit_code = result["exit_code"]
        timed_out = result.get("timed_out", False)

        logger.debug("Verifier output:\n%s", output[:1000])

        # Step 4: Parse test counts
        passed, failed, errors = self._parse_counts(output)
        total = passed + failed + errors
        success = exit_code == 0 and failed == 0 and errors == 0

        # Step 5: Read similarity score file
        diff_score, per_file_scores = self._read_similarity_score()

        return VerificationResult(
            task_id=self.task_id,
            passed=passed,
            failed=failed,
            errors=errors,
            total_tests=total,
            success=success,
            diff_similarity_score=diff_score,
            per_file_scores=per_file_scores,
            raw_output=output,
            exit_code=exit_code,
            timed_out=timed_out,
        )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _copy_verifier_to_container(self) -> Optional[str]:
        """
        Copy the verifier directory into the container at /verifier.
        Also copies reference_solution into /verifier/reference_solution.
        Returns an error string if something fails, else None.
        """
        try:
            # Create /verifier directory in container
            self.sandbox.run_command("mkdir -p /verifier/reference_solution")

            # Copy each .py file in verifier/
            for py_file in self.verifier_path.glob("*.py"):
                self.sandbox.copy_file_to_container(str(py_file), f"/verifier/{py_file.name}")

            # Copy reference_solution files
            ref_path = self.verifier_path / "reference_solution"
            if ref_path.exists():
                for ref_file in ref_path.iterdir():
                    if ref_file.is_file():
                        self.sandbox.copy_file_to_container(
                            str(ref_file),
                            f"/verifier/reference_solution/{ref_file.name}",
                        )

            return None
        except (SandboxError, OSError) as exc:
            logger.error("Error copying verifier: %s", exc)
            return str(exc)

    def _parse_counts(self, output: str) -> tuple[int, int, int]:
        """Parse pytest summary: 'X passed, Y failed, Z errors'."""
        import re
        passed = failed = errors = 0
        m = re.search(r"(\d+) passed", output)
        if m:
            passed = int(m.group(1))
        m = re.search(r"(\d+) failed", output)
        if m:
            failed = int(m.group(1))
        m = re.search(r"(\d+) error", output)
        if m:
            errors = int(m.group(1))
        return passed, failed, errors

    def _read_similarity_score(self) -> tuple[float, dict]:
        """Read the JSON similarity score written by the verifier test."""
        content = self.sandbox.read_file_from_container(self.score_output_path)
        if not content:
            logger.debug("No similarity score file found at %s", self.score_output_path)
            return 0.0, {}
        try:
            data = json.loads(content)
            return data.get("overall", 0.0), data.get("per_file", {})
        except json.JSONDecodeError:
            logger.warning("Could not parse similarity score JSON")
            return 0.0, {}

    def _error_result(self, error: str) -> VerificationResult:
        return VerificationResult(
            task_id=self.task_id,
            passed=0,
            failed=0,
            errors=1,
            total_tests=1,
            success=False,
            diff_similarity_score=0.0,
            per_file_scores={},
            raw_output="",
            exit_code=-1,
            error=error,
        )
