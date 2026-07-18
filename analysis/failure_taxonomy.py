"""
analysis/failure_taxonomy.py — Classifies agent failures from trace logs.

Reads JSON trace files produced by AgentRunner and categorises each failed
run into one or more failure modes:

  context_loss      — Agent repeats earlier incorrect actions, ignoring
                      previous tool results (forgot earlier context).
  wrong_file_edit   — Agent edits a file unrelated to the task's entry_file.
  infinite_loop     — Agent calls the exact same tool with the same args
                      3+ consecutive times.
  premature_completion — Agent emitted TASK_COMPLETE but verifier failed.
  timeout           — Run exceeded the timeout budget.
  max_steps         — Agent used all available steps without completing.
  api_error         — An LLM API error caused the run to abort.
  unknown           — None of the above patterns matched.
"""

import json
import logging
from collections import Counter, defaultdict
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# How many consecutive identical tool calls counts as a loop
INFINITE_LOOP_THRESHOLD = 3


# ---------------------------------------------------------------------------
# Taxonomy dataclasses
# ---------------------------------------------------------------------------

FAILURE_CATEGORIES = [
    "context_loss",
    "wrong_file_edit",
    "infinite_loop",
    "premature_completion",
    "timeout",
    "max_steps",
    "api_error",
    "unknown",
]


class FailureAnalysis:
    """Result of analysing a single trace file."""

    def __init__(self, task_id: str, provider: str, trace_file: str):
        self.task_id = task_id
        self.provider = provider
        self.trace_file = trace_file
        self.categories: list[str] = []
        self.evidence: dict[str, list[str]] = {}  # category -> list of evidence strings

    def add(self, category: str, evidence: str) -> None:
        if category not in self.categories:
            self.categories.append(category)
        self.evidence.setdefault(category, []).append(evidence)

    def to_dict(self) -> dict:
        return {
            "task_id": self.task_id,
            "provider": self.provider,
            "trace_file": self.trace_file,
            "failure_categories": self.categories,
            "evidence": self.evidence,
        }


# ---------------------------------------------------------------------------
# Classifier
# ---------------------------------------------------------------------------

class FailureTaxonomy:
    """
    Parses agent trace JSON logs and classifies failure patterns.

    Usage:
        taxonomy = FailureTaxonomy(traces_dir="results/traces")
        taxonomy.load_traces()
        report = taxonomy.analyse_all()
        taxonomy.print_report(report)
        taxonomy.save_report(report, "results/failure_report.json")
    """

    def __init__(self, traces_dir: str):
        self.traces_dir = Path(traces_dir)
        self._traces: list[dict] = []
        self._trace_files: list[Path] = []

    def load_traces(self) -> int:
        """Load all trace JSON files. Returns the number loaded."""
        self._traces = []
        self._trace_files = []
        for f in sorted(self.traces_dir.glob("*.json")):
            try:
                with open(f) as fh:
                    data = json.load(fh)
                self._traces.append(data)
                self._trace_files.append(f)
                logger.debug("Loaded trace: %s", f.name)
            except (json.JSONDecodeError, OSError) as exc:
                logger.warning("Could not load trace %s: %s", f.name, exc)
        logger.info("Loaded %d trace files", len(self._traces))
        return len(self._traces)

    def analyse_all(self) -> dict:
        """
        Analyse all loaded traces and return a full report.

        Returns:
            {
              "total_traces": int,
              "failed_traces": int,
              "by_provider": {provider: {category: count, ...}, ...},
              "category_totals": {category: count, ...},
              "details": [FailureAnalysis.to_dict(), ...]
            }
        """
        failed_analyses: list[FailureAnalysis] = []
        by_provider: dict[str, Counter] = defaultdict(Counter)
        category_totals: Counter = Counter()

        for trace, trace_file in zip(self._traces, self._trace_files):
            # Only analyse failed runs
            verification_failed = not trace.get("success_signal", False)
            completion_reason = trace.get("completion_reason", "")

            # A run is "failed" if it didn't succeed or had an abnormal stop
            is_failed = (
                verification_failed
                or completion_reason in ("timeout", "max_steps", "error")
            )
            if not is_failed:
                continue

            analysis = self._classify_trace(trace, str(trace_file))
            failed_analyses.append(analysis)

            provider = trace.get("provider", "unknown")
            for cat in analysis.categories:
                by_provider[provider][cat] += 1
                category_totals[cat] += 1

        return {
            "total_traces": len(self._traces),
            "failed_traces": len(failed_analyses),
            "by_provider": {
                p: dict(counts) for p, counts in by_provider.items()
            },
            "category_totals": dict(category_totals),
            "details": [a.to_dict() for a in failed_analyses],
        }

    def _classify_trace(self, trace: dict, trace_file: str) -> FailureAnalysis:
        """Classify a single trace into failure categories."""
        task_id = trace.get("task_id", "unknown")
        provider = trace.get("provider", "unknown")
        analysis = FailureAnalysis(task_id, provider, trace_file)

        steps: list[dict] = trace.get("steps", [])
        completion_reason = trace.get("completion_reason", "")
        success_signal = trace.get("success_signal", False)

        # --- timeout ---
        if completion_reason == "timeout":
            analysis.add("timeout", f"completion_reason=timeout after {trace.get('wall_clock_seconds', 0):.1f}s")

        # --- max_steps ---
        if completion_reason == "max_steps":
            analysis.add(
                "max_steps",
                f"Used all {trace.get('total_steps', 0)} steps without completing",
            )

        # --- api_error ---
        if completion_reason == "error":
            analysis.add("api_error", "Run aborted with completion_reason='error'")

        # --- premature_completion ---
        if success_signal and completion_reason == "done":
            # Signal fired but verification failed (caller must have noted this)
            analysis.add(
                "premature_completion",
                "Agent emitted TASK_COMPLETE but verifier tests failed",
            )

        # --- infinite_loop ---
        tool_steps = [s for s in steps if s.get("role") == "tool"]
        loop_detected = self._detect_infinite_loop(tool_steps)
        if loop_detected:
            analysis.add(
                "infinite_loop",
                f"Same tool+args repeated {loop_detected['count']} times: "
                f"{loop_detected['tool']}({loop_detected['args_snippet']})",
            )

        # --- wrong_file_edit ---
        entry_file = self._infer_entry_file(trace)
        wrong_files = self._detect_wrong_file_edits(tool_steps, entry_file)
        for wf in wrong_files:
            analysis.add(
                "wrong_file_edit",
                f"write_file called on '{wf}' (entry_file expected: '{entry_file}')",
            )

        # --- context_loss ---
        context_loss = self._detect_context_loss(tool_steps)
        if context_loss:
            analysis.add(
                "context_loss",
                f"Repeated failed tool call at steps {context_loss}",
            )

        # --- unknown ---
        if not analysis.categories:
            analysis.add("unknown", "No specific failure pattern identified")

        return analysis

    @staticmethod
    def _detect_infinite_loop(tool_steps: list[dict]) -> Optional[dict]:
        """Return loop info if the same tool+args appears 3+ times consecutively."""
        if not tool_steps:
            return None

        consecutive = 1
        prev_key = None
        for step in tool_steps:
            key = (
                step.get("tool_name"),
                json.dumps(step.get("tool_input", {}), sort_keys=True),
            )
            if key == prev_key:
                consecutive += 1
                if consecutive >= INFINITE_LOOP_THRESHOLD:
                    return {
                        "tool": step.get("tool_name"),
                        "args_snippet": json.dumps(step.get("tool_input", {}))[:80],
                        "count": consecutive,
                    }
            else:
                consecutive = 1
                prev_key = key
        return None

    @staticmethod
    def _detect_wrong_file_edits(
        tool_steps: list[dict], entry_file: Optional[str]
    ) -> list[str]:
        """
        Return list of file paths that were written but are not the entry_file.
        Only flags writes to .py files to avoid false positives on temp files.
        """
        if not entry_file:
            return []

        wrong = []
        for step in tool_steps:
            if step.get("tool_name") != "write_file":
                continue
            path = (step.get("tool_input") or {}).get("path", "")
            if not path.endswith(".py"):
                continue
            # Check if written path contains entry_file name
            if entry_file not in path:
                wrong.append(path)
        return wrong

    @staticmethod
    def _detect_context_loss(tool_steps: list[dict]) -> Optional[list[int]]:
        """
        Detect if the same failed tool call appears non-consecutively
        (agent forgot that it already tried and failed).
        Returns step numbers where the pattern occurs, or None.
        """
        failed_calls: dict[str, list[int]] = defaultdict(list)
        for step in tool_steps:
            result = step.get("tool_result") or {}
            is_failure = not result.get("success", True)
            if is_failure:
                key = (
                    step.get("tool_name"),
                    json.dumps(step.get("tool_input", {}), sort_keys=True),
                )
                failed_calls[str(key)].append(step.get("step", 0))

        # If a failing call appears 2+ times at different steps, it's context loss
        for key, step_nums in failed_calls.items():
            unique_steps = sorted(set(step_nums))
            if len(unique_steps) >= 2:
                return unique_steps
        return None

    @staticmethod
    def _infer_entry_file(trace: dict) -> Optional[str]:
        """Try to infer the entry_file from the task_id naming convention."""
        task_id = trace.get("task_id", "")
        entry_files = {
            "task_001_fix_bug": "calculator.py",
            "task_002_add_feature": "todo_app.py",
            "task_003_refactor": "string_utils.py",
        }
        return entry_files.get(task_id)

    def print_report(self, report: dict) -> None:
        """Print a human-readable failure taxonomy report."""
        print("\n" + "=" * 60)
        print("  FAILURE TAXONOMY REPORT")
        print("=" * 60)
        print(f"Total traces analysed: {report['total_traces']}")
        print(f"Failed runs:           {report['failed_traces']}")

        print("\n📂 Category Totals:")
        for cat in FAILURE_CATEGORIES:
            count = report["category_totals"].get(cat, 0)
            bar = "█" * count
            print(f"  {cat:<25} {count:>3}  {bar}")

        print("\n🤖 By Provider:")
        for provider, counts in sorted(report["by_provider"].items()):
            print(f"\n  [{provider}]")
            for cat in FAILURE_CATEGORIES:
                n = counts.get(cat, 0)
                if n > 0:
                    print(f"    {cat:<25} {n}")

    def save_report(self, report: dict, output_path: str) -> None:
        """Save the failure report to a JSON file."""
        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        with open(output, "w") as f:
            json.dump(report, f, indent=2)
        logger.info("Failure report saved to: %s", output)
        print(f"\n[Analysis] Failure report saved to: {output}")
