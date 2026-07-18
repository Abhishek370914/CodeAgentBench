"""
main.py — CodeAgentBench CLI entry point.

Usage examples:
  python main.py --model claude --task task_001_fix_bug
  python main.py --model gpt4 --task all --output results/
  python main.py --model llama --task all --analyse-failures
"""

import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Optional

import click
import yaml
from dotenv import load_dotenv

# Load .env early
load_dotenv()

from harness.sandbox import Sandbox, SandboxError
from harness.agent_runner import AgentRunner
from harness.verifier_engine import VerifierEngine
from harness.llm_clients import create_client
from scoring.metrics import compute_metrics, RunMetrics
from scoring.leaderboard import Leaderboard
from analysis.failure_taxonomy import FailureTaxonomy

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

ROOT = Path(__file__).parent
TASKS_DIR = ROOT / "tasks"
CONFIG_DIR = ROOT / "config"
MODELS_YAML = CONFIG_DIR / "models.yaml"

MODEL_ALIAS = {
    "claude": "anthropic",
    "gpt4": "openai",
    "llama": "together",
}

# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------

def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def load_config() -> dict:
    with open(MODELS_YAML) as f:
        return yaml.safe_load(f)


def discover_tasks(task_arg: str) -> list[Path]:
    """Return list of task directories matching task_arg ('all' or specific ID)."""
    if task_arg == "all":
        return sorted([d for d in TASKS_DIR.iterdir() if d.is_dir()])
    task_path = TASKS_DIR / task_arg
    if not task_path.exists():
        click.echo(f"[ERROR] Task '{task_arg}' not found in {TASKS_DIR}", err=True)
        sys.exit(1)
    return [task_path]


def load_task_json(task_path: Path) -> dict:
    task_file = task_path / "task.json"
    if not task_file.exists():
        raise FileNotFoundError(f"task.json not found in {task_path}")
    with open(task_file) as f:
        return json.load(f)


def print_separator(char: str = "─", width: int = 70) -> None:
    click.echo(char * width)


def print_header(text: str) -> None:
    print_separator("═")
    click.echo(f"  {text}")
    print_separator("═")


def print_run_summary(metrics: RunMetrics) -> None:
    status = "✅ PASS" if metrics.success else "❌ FAIL"
    click.echo(f"\n  Task:     {metrics.task_id}")
    click.echo(f"  Model:    {metrics.provider} ({metrics.model})")
    click.echo(f"  Status:   {status}")
    click.echo(f"  Steps:    {metrics.steps_taken}")
    click.echo(f"  Tokens:   {metrics.total_tokens:,}")
    click.echo(f"  Time:     {metrics.wall_clock_seconds:.1f}s")
    click.echo(f"  Diff:     {metrics.diff_similarity_score:.2%}")
    click.echo(f"  Score:    {metrics.composite_score:.1f}/100")


# ---------------------------------------------------------------------------
# Core pipeline for one (task × model) run
# ---------------------------------------------------------------------------

def run_single(
    task_path: Path,
    provider: str,
    model_config: dict,
    output_dir: Path,
    dry_run: bool = False,
) -> RunMetrics:
    """
    Execute the full pipeline for one task × model combination.

    Returns a RunMetrics object.
    """
    task = load_task_json(task_path)
    task_id = task["task_id"]
    trace_dir = output_dir / "traces"
    leaderboard_dir = output_dir / "leaderboard"

    click.echo(f"\n{'─'*60}")
    click.echo(f"  Running: {task_id} | model: {provider}")
    click.echo(f"{'─'*60}")

    if dry_run:
        click.echo("  [DRY RUN] Skipping actual execution.")
        from scoring.metrics import RunMetrics
        return RunMetrics(
            task_id=task_id,
            model=model_config["name"],
            provider=provider,
            success=False,
            passed_tests=0,
            failed_tests=0,
            total_tests=0,
            steps_taken=0,
            completion_reason="dry_run",
            success_signal=False,
            total_input_tokens=0,
            total_output_tokens=0,
            total_tokens=0,
            wall_clock_seconds=0.0,
            diff_similarity_score=0.0,
            per_file_similarity={},
            composite_score=0.0,
        )

    # Initialise LLM client
    click.echo(f"  Initialising {provider} client...")
    client = create_client(provider, model_config)

    # Start sandbox
    click.echo(f"  Starting Docker sandbox...")
    timeout = task.get("timeout_seconds", 120)

    try:
        with open(MODELS_YAML) as f:
            config_data = yaml.safe_load(f)
        db_config = config_data.get("docker", {})
        base_image = db_config.get("base_image", "python:3.11-slim")
        net_disabled = db_config.get("network_disabled", True)
    except Exception:
        base_image = "python:3.11-slim"
        net_disabled = True

    with Sandbox(
        task_path=str(task_path),
        timeout=timeout,
        image=base_image,
        network_disabled=net_disabled,
    ) as sandbox:
        click.echo(f"  Sandbox ready (container: {sandbox.container_id})")

        # Run agent
        click.echo(f"  Agent running (max_steps={task['max_steps']})...")
        runner = AgentRunner(
            task=task,
            task_path=task_path,
            client=client,
            sandbox=sandbox,
            trace_dir=trace_dir,
            provider=provider,
        )
        agent_trace = runner.run()
        click.echo(
            f"  Agent finished: {agent_trace.completion_reason} "
            f"({agent_trace.total_steps} steps)"
        )

        # Run verifier
        click.echo(f"  Running verifier...")
        verifier = VerifierEngine(
            task_id=task_id,
            task_path=task_path,
            sandbox=sandbox,
        )
        verification = verifier.run()
        result_icon = "✅" if verification.success else "❌"
        click.echo(
            f"  Verification {result_icon}: "
            f"{verification.passed}/{verification.total_tests} tests passed"
        )

    # Compute metrics
    metrics = compute_metrics(
        task_id=task_id,
        model=model_config["name"],
        provider=provider,
        agent_trace=agent_trace,
        verification_result=verification,
    )

    # Save individual run metrics
    lb = Leaderboard(output_dir=str(leaderboard_dir))
    lb.save_run_metrics(metrics)

    print_run_summary(metrics)
    return metrics


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

@click.command()
@click.option(
    "--model",
    required=True,
    type=click.Choice(["claude", "gpt4", "llama"]),
    help="LLM backend to benchmark.",
)
@click.option(
    "--task",
    default="all",
    help="Task ID to run (e.g. task_001_fix_bug) or 'all' for all tasks.",
)
@click.option(
    "--output",
    default="results",
    help="Directory to write results, traces, and leaderboard.",
    type=click.Path(),
)
@click.option(
    "--analyse-failures",
    is_flag=True,
    default=False,
    help="Run failure taxonomy analysis after benchmark completes.",
)
@click.option(
    "--dry-run",
    is_flag=True,
    default=False,
    help="Skip actual execution — useful for testing the pipeline structure.",
)
@click.option(
    "--log-level",
    default=os.environ.get("LOG_LEVEL", "INFO"),
    type=click.Choice(["DEBUG", "INFO", "WARNING", "ERROR"]),
    help="Logging verbosity.",
)
def cli(
    model: str,
    task: str,
    output: str,
    analyse_failures: bool,
    dry_run: bool,
    log_level: str,
) -> None:
    """
    CodeAgentBench — Benchmark LLM coding agents on repo-level tasks.

    Runs one or more tasks against a chosen model backend, executes verification,
    scores results, and optionally analyses failure patterns.
    """
    setup_logging(log_level)
    logger = logging.getLogger(__name__)

    print_header("🤖 CodeAgentBench — LLM Coding Agent Evaluation Harness")

    # Load config
    config = load_config()
    provider = MODEL_ALIAS[model]
    model_config = config["models"][model]
    output_dir = Path(output)
    output_dir.mkdir(parents=True, exist_ok=True)

    click.echo(f"  Model:    {model} → {model_config['name']}")
    click.echo(f"  Task(s):  {task}")
    click.echo(f"  Output:   {output_dir.resolve()}")

    # Discover tasks
    task_paths = discover_tasks(task)
    click.echo(f"  Found {len(task_paths)} task(s).")

    # Run all tasks
    all_metrics: list[RunMetrics] = []
    failed_runs = 0
    start_time = time.time()

    for task_path in task_paths:
        try:
            metrics = run_single(
                task_path=task_path,
                provider=provider,
                model_config=model_config,
                output_dir=output_dir,
                dry_run=dry_run,
            )
            all_metrics.append(metrics)
            if not metrics.success:
                failed_runs += 1
        except SandboxError as exc:
            click.echo(f"\n[ERROR] Sandbox error for {task_path.name}: {exc}", err=True)
            logger.error("Sandbox error: %s", exc)
            failed_runs += 1
        except Exception as exc:
            click.echo(f"\n[ERROR] Unexpected error for {task_path.name}: {exc}", err=True)
            logger.error("Unexpected error: %s", exc, exc_info=True)
            failed_runs += 1

    total_time = time.time() - start_time

    # Build and save leaderboard
    print_separator()
    leaderboard_dir = output_dir / "leaderboard"
    lb = Leaderboard(output_dir=str(leaderboard_dir))
    lb.add_runs(all_metrics)
    leaderboard_file = lb.save()
    lb.print_table()
    lb.print_model_summary()

    # Failure analysis (if requested or if there were failures)
    if analyse_failures or failed_runs > 0:
        traces_dir = output_dir / "traces"
        if traces_dir.exists():
            click.echo("\n📊 Running failure taxonomy analysis...")
            taxonomy = FailureTaxonomy(traces_dir=str(traces_dir))
            n = taxonomy.load_traces()
            if n > 0:
                report = taxonomy.analyse_all()
                taxonomy.print_report(report)
                report_path = output_dir / "failure_report.json"
                taxonomy.save_report(report, str(report_path))

    # Final summary
    print_header("Benchmark Complete")
    passed = len([m for m in all_metrics if m.success])
    total = len(all_metrics)
    click.echo(f"  Tasks completed:  {total}")
    click.echo(f"  Passed:           {passed}/{total}")
    click.echo(f"  Failed:           {failed_runs}")
    click.echo(f"  Wall clock:       {total_time:.1f}s")
    click.echo(f"  Leaderboard:      {leaderboard_file}")
    click.echo("")

    sys.exit(0 if failed_runs == 0 else 1)


if __name__ == "__main__":
    cli()
