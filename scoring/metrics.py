"""
scoring/metrics.py — Per-run metric computation.

Combines data from AgentRunTrace and VerificationResult into a
unified RunMetrics dataclass for a single (task × model) run.
"""

from dataclasses import dataclass, asdict
from typing import Optional


@dataclass
class RunMetrics:
    """
    All metrics for a single agent run on a single task.
    """
    task_id: str
    model: str
    provider: str

    # Verification outcome
    success: bool                       # verifier tests all passed
    passed_tests: int
    failed_tests: int
    total_tests: int

    # Agent behaviour
    steps_taken: int
    completion_reason: str              # done | max_steps | timeout | error
    success_signal: bool                # agent emitted TASK_COMPLETE

    # Token usage
    total_input_tokens: int
    total_output_tokens: int
    total_tokens: int

    # Time
    wall_clock_seconds: float

    # Quality
    diff_similarity_score: float        # 0.0 – 1.0
    per_file_similarity: dict

    # Composite score (0–100)
    composite_score: float


def compute_metrics(
    task_id: str,
    model: str,
    provider: str,
    agent_trace: dict,
    verification_result,
) -> RunMetrics:
    """
    Compute RunMetrics from raw trace and verification data.

    Args:
        task_id: Task identifier string.
        model: Model name string.
        provider: Provider name string.
        agent_trace: Dict loaded from the JSON trace file (or AgentRunTrace).
        verification_result: VerificationResult dataclass instance.

    Returns:
        RunMetrics with all fields populated.
    """
    # Handle both dataclass and dict inputs for agent_trace
    if hasattr(agent_trace, "__dataclass_fields__"):
        trace = {
            "total_steps": agent_trace.total_steps,
            "total_input_tokens": agent_trace.total_input_tokens,
            "total_output_tokens": agent_trace.total_output_tokens,
            "wall_clock_seconds": agent_trace.wall_clock_seconds,
            "completion_reason": agent_trace.completion_reason,
            "success_signal": agent_trace.success_signal,
        }
    else:
        trace = agent_trace

    vr = verification_result
    total_in = trace.get("total_input_tokens", 0)
    total_out = trace.get("total_output_tokens", 0)

    composite = _compute_composite_score(
        success=vr.success,
        diff_score=vr.diff_similarity_score,
        steps_taken=trace.get("total_steps", 0),
        max_steps=50,  # normalisation ceiling
        wall_clock=trace.get("wall_clock_seconds", 0),
        timeout=300,
    )

    return RunMetrics(
        task_id=task_id,
        model=model,
        provider=provider,
        success=vr.success,
        passed_tests=vr.passed,
        failed_tests=vr.failed,
        total_tests=vr.total_tests,
        steps_taken=trace.get("total_steps", 0),
        completion_reason=trace.get("completion_reason", "unknown"),
        success_signal=trace.get("success_signal", False),
        total_input_tokens=total_in,
        total_output_tokens=total_out,
        total_tokens=total_in + total_out,
        wall_clock_seconds=trace.get("wall_clock_seconds", 0.0),
        diff_similarity_score=vr.diff_similarity_score,
        per_file_similarity=vr.per_file_scores,
        composite_score=composite,
    )


def _compute_composite_score(
    success: bool,
    diff_score: float,
    steps_taken: int,
    max_steps: int,
    wall_clock: float,
    timeout: float,
) -> float:
    """
    Compute a composite score in [0, 100].

    Breakdown:
      - 60 pts: Binary success (verifier tests pass)
      - 25 pts: Diff similarity score (scaled)
      - 10 pts: Step efficiency (fewer steps = better)
      -  5 pts: Time efficiency (faster = better)
    """
    score = 0.0

    # 60 pts for success
    if success:
        score += 60.0

    # 25 pts for similarity
    score += diff_score * 25.0

    # 10 pts for step efficiency
    if max_steps > 0 and steps_taken > 0:
        step_ratio = max(0.0, 1.0 - (steps_taken / max_steps))
        score += step_ratio * 10.0

    # 5 pts for time efficiency
    if timeout > 0 and wall_clock < timeout:
        time_ratio = max(0.0, 1.0 - (wall_clock / timeout))
        score += time_ratio * 5.0

    return round(min(100.0, score), 2)


def metrics_to_dict(m: RunMetrics) -> dict:
    """Serialize RunMetrics to a plain dict for JSON output."""
    return asdict(m)


def aggregate_metrics(metrics_list: list[RunMetrics]) -> dict:
    """
    Aggregate a list of RunMetrics into summary statistics.

    Returns a dict with keys: success_rate, avg_steps, avg_tokens,
    avg_wall_clock, avg_diff_score, avg_composite_score.
    """
    if not metrics_list:
        return {}

    n = len(metrics_list)
    return {
        "n_runs": n,
        "success_rate": round(sum(1 for m in metrics_list if m.success) / n, 3),
        "avg_steps": round(sum(m.steps_taken for m in metrics_list) / n, 1),
        "avg_tokens": round(sum(m.total_tokens for m in metrics_list) / n),
        "avg_wall_clock_seconds": round(
            sum(m.wall_clock_seconds for m in metrics_list) / n, 1
        ),
        "avg_diff_score": round(
            sum(m.diff_similarity_score for m in metrics_list) / n, 3
        ),
        "avg_composite_score": round(
            sum(m.composite_score for m in metrics_list) / n, 2
        ),
    }
