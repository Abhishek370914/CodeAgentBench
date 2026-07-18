"""
scoring/leaderboard.py — Aggregate and display benchmark results.

Reads RunMetrics from all task×model combinations and produces:
  1. A rich printed comparison table (model vs task vs metrics).
  2. A leaderboard.json file with the full results.
"""

import json
import logging
from pathlib import Path
from typing import Optional

from scoring.metrics import RunMetrics, aggregate_metrics, metrics_to_dict

logger = logging.getLogger(__name__)

try:
    from tabulate import tabulate
    HAS_TABULATE = True
except ImportError:
    HAS_TABULATE = False

try:
    from rich.console import Console
    from rich.table import Table
    from rich import box
    HAS_RICH = True
except ImportError:
    HAS_RICH = False


class Leaderboard:
    """
    Aggregates RunMetrics across all tasks and models.

    Usage:
        lb = Leaderboard(output_dir="results/leaderboard")
        lb.add_run(metrics)
        lb.save()
        lb.print_table()
    """

    def __init__(self, output_dir: str = "results/leaderboard"):
        self.output_dir = Path(output_dir)
        self._runs: list[RunMetrics] = []

    def add_run(self, metrics: RunMetrics) -> None:
        """Add a single run's metrics."""
        self._runs.append(metrics)

    def add_runs(self, metrics_list: list[RunMetrics]) -> None:
        """Add multiple runs."""
        self._runs.extend(metrics_list)

    def load_from_dir(self, results_dir: str) -> None:
        """Load all leaderboard.json files from a results directory."""
        results_path = Path(results_dir)
        for json_file in results_path.rglob("run_metrics_*.json"):
            try:
                with open(json_file) as f:
                    data = json.load(f)
                m = RunMetrics(**data)
                self._runs.append(m)
                logger.debug("Loaded metrics from %s", json_file)
            except (json.JSONDecodeError, TypeError, KeyError) as exc:
                logger.warning("Could not load %s: %s", json_file, exc)

    def save(self) -> Path:
        """Save the full leaderboard to JSON."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        output_file = self.output_dir / "leaderboard.json"

        leaderboard_data = {
            "runs": [metrics_to_dict(m) for m in self._runs],
            "by_model": self._aggregate_by_model(),
            "by_task": self._aggregate_by_task(),
            "overall_rankings": self._overall_rankings(),
        }

        with open(output_file, "w") as f:
            json.dump(leaderboard_data, f, indent=2)

        logger.info("Leaderboard saved to: %s", output_file)
        return output_file

    def save_run_metrics(self, metrics: RunMetrics) -> Path:
        """Save an individual run's metrics to disk."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        filename = f"run_metrics_{metrics.task_id}_{metrics.provider}.json"
        filepath = self.output_dir / filename
        with open(filepath, "w") as f:
            json.dump(metrics_to_dict(metrics), f, indent=2)
        return filepath

    def print_table(self) -> None:
        """Print a comparison table to the terminal."""
        if HAS_RICH:
            self._print_rich_table()
        elif HAS_TABULATE:
            self._print_tabulate_table()
        else:
            self._print_plain_table()

    def print_model_summary(self) -> None:
        """Print per-model aggregated stats."""
        by_model = self._aggregate_by_model()
        print("\n📊 MODEL SUMMARY")
        print("=" * 70)
        headers = ["Model", "Tasks", "Success Rate", "Avg Steps",
                   "Avg Tokens", "Avg Score"]
        rows = []
        for model, stats in sorted(
            by_model.items(), key=lambda x: -x[1]["avg_composite_score"]
        ):
            rows.append([
                model,
                stats["n_runs"],
                f"{stats['success_rate']:.0%}",
                f"{stats['avg_steps']:.1f}",
                f"{stats['avg_tokens']:,.0f}",
                f"{stats['avg_composite_score']:.1f}/100",
            ])
        if HAS_TABULATE:
            print(tabulate(rows, headers=headers, tablefmt="grid"))
        else:
            print("\t".join(headers))
            for row in rows:
                print("\t".join(str(c) for c in row))

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _aggregate_by_model(self) -> dict:
        from collections import defaultdict
        by_model: dict[str, list] = defaultdict(list)
        for m in self._runs:
            by_model[m.provider].append(m)
        return {
            model: aggregate_metrics(runs)
            for model, runs in by_model.items()
        }

    def _aggregate_by_task(self) -> dict:
        from collections import defaultdict
        by_task: dict[str, list] = defaultdict(list)
        for m in self._runs:
            by_task[m.task_id].append(m)
        return {
            task: aggregate_metrics(runs)
            for task, runs in by_task.items()
        }

    def _overall_rankings(self) -> list[dict]:
        """Rank models by avg composite score."""
        by_model = self._aggregate_by_model()
        rankings = [
            {"rank": i + 1, "model": model, **stats}
            for i, (model, stats) in enumerate(
                sorted(by_model.items(), key=lambda x: -x[1].get("avg_composite_score", 0))
            )
        ]
        return rankings

    def _build_table_data(self) -> tuple[list, list]:
        """Build (headers, rows) for any table renderer."""
        tasks = sorted(set(m.task_id for m in self._runs))
        models = sorted(set(m.provider for m in self._runs))

        headers = ["Model \\ Task"] + tasks + ["Overall Score"]
        rows = []

        for model in models:
            row = [model]
            model_runs = [m for m in self._runs if m.provider == model]
            for task in tasks:
                task_run = next(
                    (m for m in model_runs if m.task_id == task), None
                )
                if task_run:
                    status = "✓" if task_run.success else "✗"
                    row.append(
                        f"{status} {task_run.composite_score:.0f}pts "
                        f"({task_run.steps_taken}steps)"
                    )
                else:
                    row.append("–")

            agg = aggregate_metrics(model_runs)
            overall = agg.get("avg_composite_score", 0)
            success_rate = agg.get("success_rate", 0)
            row.append(f"{overall:.1f}/100 ({success_rate:.0%} pass)")
            rows.append(row)

        # Sort by overall composite score descending
        rows.sort(key=lambda r: float(r[-1].split("/")[0]), reverse=True)
        return headers, rows

    def _print_rich_table(self) -> None:
        console = Console()
        headers, rows = self._build_table_data()

        table = Table(
            title="🏆 CodeAgentBench Leaderboard",
            box=box.ROUNDED,
            show_header=True,
            header_style="bold cyan",
        )
        for h in headers:
            table.add_column(h, justify="center")

        for row in rows:
            styled_row = []
            for cell in row:
                if "✓" in str(cell):
                    styled_row.append(f"[green]{cell}[/green]")
                elif "✗" in str(cell):
                    styled_row.append(f"[red]{cell}[/red]")
                else:
                    styled_row.append(str(cell))
            table.add_row(*styled_row)

        console.print(table)

    def _print_tabulate_table(self) -> None:
        headers, rows = self._build_table_data()
        print("\n🏆 CodeAgentBench Leaderboard\n")
        print(tabulate(rows, headers=headers, tablefmt="fancy_grid"))

    def _print_plain_table(self) -> None:
        headers, rows = self._build_table_data()
        print("\n🏆 CodeAgentBench Leaderboard\n")
        col_widths = [max(len(str(h)), max((len(str(r[i])) for r in rows), default=0))
                      for i, h in enumerate(headers)]
        fmt = "  ".join(f"{{:<{w}}}" for w in col_widths)
        print(fmt.format(*headers))
        print("  ".join("-" * w for w in col_widths))
        for row in rows:
            print(fmt.format(*[str(c) for c in row]))


def build_leaderboard_from_results(results_dir: str, output_dir: str) -> Leaderboard:
    """Convenience function: load all results and build a leaderboard."""
    lb = Leaderboard(output_dir=output_dir)
    lb.load_from_dir(results_dir)
    return lb
