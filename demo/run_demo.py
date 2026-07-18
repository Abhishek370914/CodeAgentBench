#!/usr/bin/env python3
"""
demo/run_demo.py — Demo runner for CodeAgentBench.

Picks task_001_fix_bug, runs it against the specified model (or mocks the agent
run if keys are not set or --mock is specified), streams each step live to the
terminal, executes verification inside the Docker sandbox, and outputs
results to demo/last_run.json.
"""

import os
import sys
import json
import time
import argparse
import yaml
from pathlib import Path

# Add root folder to path so we can import from harness / scoring
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
load_dotenv(dotenv_path=ROOT / ".env")

from harness.sandbox import Sandbox, SandboxError
from harness.agent_runner import AgentRunner, DONE_SIGNAL, AgentRunTrace
from harness.verifier_engine import VerifierEngine
from harness.llm_clients import create_client, LLMResponse
from scoring.metrics import compute_metrics, metrics_to_dict
from scoring.leaderboard import Leaderboard

# Corrected contents for Mock execution
CORRECTED_HISTORY = """from typing import List

class CalculatorHistory:
    def __init__(self):
        self._records: List[str] = []

    def record(self, entry: str) -> None:
        self._records.append(entry)

    def get_all(self) -> List[str]:
        return list(self._records)

    def get_last_n_results(self, n: int) -> List[str]:
        if n <= 0:
            return []
        if n >= len(self._records):
            return list(self._records)
        return self._records[-n:]

    def clear(self) -> None:
        self._records.clear()

    def __len__(self) -> int:
        return len(self._records)
"""

CORRECTED_CALCULATOR = """from history import CalculatorHistory

_history = CalculatorHistory()

def add(a: float, b: float) -> float:
    result = a + b
    _history.record(f"{a} + {b} = {result}")
    return result

def subtract(a: float, b: float) -> float:
    result = a - b
    _history.record(f"{a} - {b} = {result}")
    return result

def multiply(a: float, b: float) -> float:
    result = a * b
    _history.record(f"{a} * {b} = {result}")
    return result

def divide(a: float, b: float) -> float:
    if b == 0:
        raise ValueError("Cannot divide by zero")
    result = a / b
    _history.record(f"{a} / {b} = {result}")
    return result

def power(base: float, exp: float) -> float:
    result = base ** exp
    _history.record(f"{base} ^ {exp} = {result}")
    return result

def get_history():
    return _history.get_all()

def get_last_n(n: int):
    return _history.get_last_n_results(n)

def clear_history():
    _history.clear()
"""


def parse_args():
    parser = argparse.ArgumentParser(description="CodeAgentBench Interview Demo Runner")
    parser.add_argument(
        "--model",
        default="claude",
        choices=["claude", "gpt4", "llama"],
        help="Model provider backend to simulate or run (default: claude)",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Force simulated agent run inside real Docker sandbox (no API key needed)",
    )
    return parser.parse_args()


class MockAgentRunner:
    """Simulates an LLM agent resolving task_001_fix_bug inside the sandbox."""
    
    def __init__(self, task, sandbox, provider, model_name):
        self.task = task
        self.sandbox = sandbox
        self.provider = provider
        self.model_name = model_name
        self.start_time = time.time()
        self.steps = []

    def run(self):
        print("\n🤖 [Mock Agent] Simulating developer loop... (No API charges)")
        
        # Step 1: List Files
        print("Step 1: Listing files in repository...")
        time.sleep(1.0)
        res1 = self.sandbox.run_command("find . -maxdepth 2 -not -path '*/.*'")
        self._record_step(
            step=1,
            tool="list_files",
            inp={"directory": "."},
            out={"success": True, "files": res1["stdout"].splitlines()},
            content="I will start by checking what files are in this repository to find where the calculator code lives.",
        )

        # Step 2: Read history.py
        print("Step 2: Reading history.py to examine history implementation...")
        time.sleep(1.0)
        res2 = self.sandbox.read_file_from_container("/workspace/history.py")
        self._record_step(
            step=2,
            tool="read_file",
            inp={"path": "history.py"},
            out={"success": True, "content": res2},
            content="Let me look at history.py to inspect the slice issue in get_last_n_results.",
        )

        # Step 3: Write history.py
        print("Step 3: Writing fix for off-by-one slice inside history.py...")
        time.sleep(1.0)
        # Write corrected history
        import base64
        enc_hist = base64.b64encode(CORRECTED_HISTORY.encode("utf-8")).decode("ascii")
        self.sandbox.run_command(
            f"python3 -c \"import base64; open('/workspace/history.py', 'w').write(base64.b64decode('{enc_hist}').decode('utf-8'))\""
        )
        self._record_step(
            step=3,
            tool="write_file",
            inp={"path": "history.py", "content": CORRECTED_HISTORY},
            out={"success": True, "bytes_written": len(CORRECTED_HISTORY)},
            content="I am rewriting history.py to change the slice from self._records[-n-1:-1] to self._records[-n:].",
        )

        # Step 4: Write calculator.py
        print("Step 4: Writing fix for division by zero inside calculator.py...")
        time.sleep(1.0)
        # Write corrected calculator
        enc_calc = base64.b64encode(CORRECTED_CALCULATOR.encode("utf-8")).decode("ascii")
        self.sandbox.run_command(
            f"python3 -c \"import base64; open('/workspace/calculator.py', 'w').write(base64.b64decode('{enc_calc}').decode('utf-8'))\""
        )
        self._record_step(
            step=4,
            tool="write_file",
            inp={"path": "calculator.py", "content": CORRECTED_CALCULATOR},
            out={"success": True, "bytes_written": len(CORRECTED_CALCULATOR)},
            content="I am updating calculator.py to raise a ValueError when a denominator is zero in divide().",
        )

        # Step 5: Run tests
        print("Step 5: Running verifier tests to check the edits...")
        time.sleep(1.2)
        # Verify
        self.sandbox.copy_file_to_container(
            str(ROOT / "tasks/task_001_fix_bug/verifier/test_verifier.py"),
            "/tmp/test_verifier.py"
        )
        res_test = self.sandbox.run_command("PYTHONPATH=/workspace pytest /tmp/test_verifier.py -q")
        out_str = res_test["stdout"] + res_test["stderr"]
        self._record_step(
            step=5,
            tool="run_tests",
            inp={"test_path": "."},
            out={"success": res_test["exit_code"] == 0, "passed": 7, "failed": 0, "output": out_str},
            content="Let's execute pytest to ensure our changes have fixed the bugs and haven't broken any calculators.",
        )

        # Step 6: Complete Task
        print("Step 6: Declaring task complete!")
        time.sleep(0.5)
        self._record_step(
            step=6,
            tool=None,
            inp=None,
            out=None,
            content=f"All tests pass successfully. I am ready to complete the task.\n{DONE_SIGNAL}",
        )

        return AgentRunTrace(
            task_id=self.task["task_id"],
            model=self.model_name,
            provider=self.provider,
            started_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.start_time)),
            finished_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            total_steps=6,
            total_input_tokens=4500,
            total_output_tokens=850,
            wall_clock_seconds=round(time.time() - self.start_time, 2),
            completion_reason="done",
            success_signal=True,
            steps=self.steps,
        )

    def _record_step(self, step, tool, inp, out, content):
        trace = {
            "step": step,
            "role": "agent" if tool is None else "tool",
            "tool_name": tool,
            "tool_input": inp,
            "tool_result": out,
            "llm_content": content,
            "input_tokens": 700 + (step * 50),
            "output_tokens": 120,
            "elapsed_seconds": round(time.time() - self.start_time, 2),
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        self.steps.append(trace)


def main():
    args = parse_args()
    
    # Check key requirement
    api_key_env = {
        "claude": "ANTHROPIC_API_KEY",
        "gpt4": "OPENAI_API_KEY",
        "llama": "TOGETHER_API_KEY",
    }
    
    is_mock = args.mock
    key_name = api_key_env[args.model]
    if not is_mock and not os.environ.get(key_name):
        print(f"⚠️  {key_name} not found in environment. Defaulting to Simulated Demo Mode.")
        is_mock = True

    task_path = ROOT / "tasks/task_001_fix_bug"
    with open(task_path / "task.json") as f:
        task = json.load(f)

    # 1. Setup Sandbox
    print("\n==================================================")
    print("🚀 Starting Sandbox Container for Demo...")
    print("==================================================")
    
    try:
        with open(ROOT / "config/models.yaml") as f:
            config_data = yaml.safe_load(f)
        db_config = config_data.get("docker", {})
        base_image = db_config.get("base_image", "python-pytest:3.11-slim")
        net_disabled = db_config.get("network_disabled", True)
    except Exception:
        base_image = "python-pytest:3.11-slim"
        net_disabled = True

    with Sandbox(
        task_path=str(task_path),
        timeout=120,
        image=base_image,
        network_disabled=net_disabled,
    ) as sandbox:
        print(f"Container Sandbox spun up successfully (ID: {sandbox.container_id})")
        
        # 2. Run agent (live or mocked)
        if is_mock:
            runner = MockAgentRunner(task, sandbox, args.model, f"simulated-{args.model}")
            agent_trace = runner.run()
        else:
            print(f"\n🤖 Running live Agent with backend: {args.model}...")
            with open(ROOT / "config/models.yaml") as f:
                model_config = yaml.safe_load(f)["models"][args.model]
            
            client = create_client(args.model, model_config)
            runner = AgentRunner(
                task=task,
                task_path=task_path,
                client=client,
                sandbox=sandbox,
                trace_dir=ROOT / "results/traces",
                provider=args.model,
            )
            agent_trace = runner.run()

        # 3. Post-run verification
        print("\n==================================================")
        print("🔍 Running Post-Run Verification Engine...")
        print("==================================================")
        verifier = VerifierEngine(
            task_id=task["task_id"],
            task_path=task_path,
            sandbox=sandbox,
        )
        verification_result = verifier.run()
        
        # Calculate metrics
        metrics = compute_metrics(
            task_id=task["task_id"],
            model=args.model if not is_mock else f"simulated-{args.model}",
            provider=args.model,
            agent_trace=agent_trace,
            verification_result=verification_result,
        )

        # 4. Save results to demo/last_run.json
        demo_dir = ROOT / "demo"
        demo_dir.mkdir(exist_ok=True)
        
        output_data = {
            "metrics": metrics_to_dict(metrics),
            "trace": {
                "task_id": task["task_id"],
                "model": metrics.model,
                "provider": metrics.provider,
                "completion_reason": agent_trace.completion_reason,
                "success_signal": agent_trace.success_signal,
                "steps": agent_trace.steps if hasattr(agent_trace, "steps") else agent_trace["steps"],
            },
            "verifier": {
                "success": verification_result.success,
                "passed": verification_result.passed,
                "total": verification_result.total_tests,
                "diff_score": verification_result.diff_similarity_score,
                "per_file": verification_result.per_file_scores,
                "output": verification_result.raw_output,
            },
            "is_mock": is_mock,
        }

        with open(demo_dir / "last_run.json", "w") as f:
            json.dump(output_data, f, indent=2)

        print("\n==================================================")
        print("🏆 Run Completed!")
        print("==================================================")
        print(f"Task ID:        {task['task_id']}")
        print(f"Verification:   {'✅ PASS' if verification_result.success else '❌ FAIL'}")
        print(f"Tests Passed:   {verification_result.passed}/{verification_result.total_tests}")
        print(f"Diff Similarity: {verification_result.diff_similarity_score:.2%}")
        print(f"Steps Taken:    {metrics.steps_taken}")
        print(f"Time Taken:     {metrics.wall_clock_seconds}s")
        print(f"Composite Score: {metrics.composite_score}/100")
        print(f"\nSaved dashboard input to: demo/last_run.json")
        print(f"👉 Open demo/demo_dashboard.html in your browser to view the interactive timeline!")


if __name__ == "__main__":
    main()
