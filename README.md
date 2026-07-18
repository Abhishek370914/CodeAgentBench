# CodeAgentBench

CodeAgentBench is an isolated, Docker-sandboxed evaluation harness designed for benchmarking large language model (LLM) coding agents on repository-level tasks. It allows users to run different agent configurations on multi-file programming tasks, execute automated verification test suites inside containers, compute composite success/quality metrics, and perform post-run failure diagnostics using a structured failure taxonomy.

---

> [!IMPORTANT]
> **✨ Interactive Presentation & Demo Layer**
> CodeAgentBench comes with a 100% simulated, air-gapped demo layer designed for interviews and walkthroughs.
> It spins up the real Docker sandbox, simulates tool execution, runs the verification engine, and visualizes everything inside a stunning, serverless browser dashboard **without needing any LLM API keys**.
>
> To run the demo in 10 seconds:
> 1. Run the mock agent run inside the Docker sandbox:
>    ```bash
   python demo/run_demo.py --mock
   ```
> 2. Open `demo/demo_dashboard.html` in your browser.
> 3. Click **Choose File** at the top right and load `demo/last_run.json`.

## Architecture Diagram

```
                     ┌────────────────────────┐
                     │       Controller       │
                     │       (main.py)        │
                     └───────────┬────────────┘
                                 │
                 ┌───────────────┴───────────────┐
                 ▼                               ▼
      ┌────────────────────┐          ┌────────────────────┐
      │   LLM Client API   │◄─────────┤    Agent Runner    │
      │ (llm_clients.py)   │          │ (agent_runner.py)  │
      └────────────────────┘          └──────────┬─────────┘
                                                 │ Reads/Writes Code
                                                 │ Runs Commands
                                                 ▼
                                      ┌────────────────────┐
                                      │   Docker Sandbox   │
                                      │    (sandbox.py)    │
                                      │                    │
                                      │   ┌────────────┐   │
                                      │   │ Task Repo  │   │
                                      │   │ (Modified) │   │
                                      │   └────────────┘   │
                                      └──────────┬─────────┘
                                                 │
                                                 │ Run Tests & Diff
                                                 ▼
                                      ┌────────────────────┐
                                      │  Verifier Engine   │
                                      │(verifier_engine.py)│
                                      └──────────┬─────────┘
                                                 │
                                                 ▼
                                      ┌────────────────────┐
                                      │   Scoring Engine   │
                                      │    (metrics.py)    │
                                      └──────────┬─────────┘
                                                 │
                                                 ▼
                                      ┌────────────────────┐
                                      │    Leaderboard     │
                                      │  (leaderboard.py)  │
                                      └────────────────────┘
```

---

## Getting Started

### 1. Setup Environment
Clone or place this repository, and navigate to the project root folder `CodeAgentBench`.
Install Python dependencies locally (used by the runner to orchestrate the Docker container):
```bash
pip install -r requirements.txt
```

Make sure Docker is running on your machine.

Copy the environment file and populate it with your API keys:
```bash
cp .env.example .env
```
Edit `.env` to supply at least one API key:
- `ANTHROPIC_API_KEY` (for Claude models)
- `OPENAI_API_KEY` (for OpenAI models)
- `TOGETHER_API_KEY` (for open-weight Llama models)

### 2. Build the Docker Image
To run sandboxed execution, CodeAgentBench spins up containers using `python:3.11-slim` image and mounts task repositories inside it. To pull the base image, you can use docker-compose:
```bash
docker-compose pull sandbox-base
```

---

## Usage Guide

CodeAgentBench provides a command-line interface (`main.py`) to run individual tasks or the entire suite of benchmarks.

### Running a Single Task
To run task `task_001_fix_bug` using Claude:
```bash
python main.py --model claude --task task_001_fix_bug
```

### Running the Entire Benchmark
To benchmark GPT-4 across all tasks:
```bash
python main.py --model gpt4 --task all
```

### Failure Taxonomy Analysis
To automatically analyze trace logs and output a detailed taxonomy of agent errors:
```bash
python main.py --model llama --task all --analyse-failures
```

### Running in Dry-Run Mode
To check the configuration and pipeline orchestration without calling the LLM APIs:
```bash
python main.py --model claude --task all --dry-run
```

---

## Leaderboard Output

After running the pipeline, a printed leaderboard will be shown on the terminal, and aggregated metrics will be saved in `results/leaderboard/leaderboard.json`.

### Sample Terminal Leaderboard
```
🏆 CodeAgentBench Leaderboard

┌─────────────────┬───────────────────────────────┬───────────────────────────────┬───────────────────────────────┬───────────────────────────────┐
│ Model \ Task    │ task_001_fix_bug              │ task_002_add_feature          │ task_003_refactor             │ Overall Score                 │
├─────────────────┼───────────────────────────────┼───────────────────────────────┼───────────────────────────────┼───────────────────────────────┤
│ anthropic       │ ✓ 98pts (4steps)              │ ✓ 92pts (8steps)              │ ✓ 88pts (14steps)             │ 92.7/100 (100% pass)          │
│ openai          │ ✓ 97pts (5steps)              │ ✓ 90pts (9steps)              │ ✗ 42pts (20steps)             │ 76.3/100 (67% pass)           │
│ together        │ ✓ 95pts (6steps)              │ ✗ 35pts (15steps)             │ ✗ 28pts (25steps)             │ 52.7/100 (33% pass)           │
└─────────────────┴───────────────────────────────┴───────────────────────────────┴───────────────────────────────┴───────────────────────────────┘

📊 MODEL SUMMARY
+-----------+-------+--------------+-----------+------------+------------+
│ Model     │ Tasks │ Success Rate │ Avg Steps │ Avg Tokens │ Avg Score  │
+===========+=======+==============+===========+============+============+
│ anthropic │ 3     │ 100%         │ 8.7       │ 24,500     │ 92.7/100   │
│ openai    │ 3     │ 67%          │ 11.3      │ 32,800     │ 76.3/100   │
│ together  │ 3     │ 33%          │ 15.3      │ 48,000     │ 52.7/100   │
+-----------+-------+--------------+-----------+------------+------------+
```

### Sample `leaderboard.json` Structure
```json
{
  "runs": [
    {
      "task_id": "task_001_fix_bug",
      "model": "claude-3-5-sonnet-20241022",
      "provider": "anthropic",
      "success": true,
      "passed_tests": 7,
      "failed_tests": 0,
      "total_tests": 7,
      "steps_taken": 4,
      "completion_reason": "done",
      "success_signal": true,
      "total_input_tokens": 8500,
      "total_output_tokens": 1200,
      "total_tokens": 9700,
      "wall_clock_seconds": 22.4,
      "diff_similarity_score": 0.982,
      "per_file_similarity": {
        "calculator.py": 0.965,
        "history.py": 1.0
      },
      "composite_score": 98.4
    }
  ],
  "by_model": {
    "anthropic": {
      "n_runs": 1,
      "success_rate": 1.0,
      "avg_steps": 4.0,
      "avg_tokens": 9700,
      "avg_wall_clock_seconds": 22.4,
      "avg_diff_score": 0.982,
      "avg_composite_score": 98.4
    }
  },
  "by_task": {},
  "overall_rankings": [
    {
      "rank": 1,
      "model": "anthropic",
      "n_runs": 1,
      "success_rate": 1.0,
      "avg_steps": 4.0,
      "avg_tokens": 9700,
      "avg_wall_clock_seconds": 22.4,
      "avg_diff_score": 0.982,
      "avg_composite_score": 98.4
    }
  ]
}
```

---

## Design Decisions

### 1. Docker Sandboxing
Executing LLM-generated code directly on host systems presents critical safety risks (such as unintended file deletion, resource depletion, or host compromise) and environment inconsistency issues (differing system packages, local environment variables). 
- **Isolation:** Each run takes place in an ephemeral Docker container. Network interfaces are disabled by default (`network_disabled: true`) to prevent data exfiltration.
- **Resource Limits:** Docker containers are configured with hard CPU quotas and memory constraints (`512m`) to prevent runaway resource leaks.
- **Reproducibility:** Every execution starts from a clean Python state and is torn down immediately after verification.

### 2. Test-based + Diff-based Verification
Relying solely on an LLM agent self-reporting task completion ("I have fixed the issue") is notoriously unreliable and leads to high false-positive success counts. 
- **Automated Pytest Suite:** The primary indicator of correctness is an automated test suite specifically written for each task, executed inside the sandbox environment post-run.
- **Diff Similarity Metric:** Even if functional tests pass, there are multiple ways to solve a problem. CodeAgentBench compares the agent's edits to a gold-standard reference solution using difflib. This measures the cleanliness, complexity, and idiomatic quality of the edits, giving a fine-grained quality score.

### 3. Failure Taxonomy
To diagnose why agents fail to solve repository-level tasks, CodeAgentBench analyzes execution traces against a failure taxonomy:
- **`context_loss`:** The agent forgets earlier information, often seen when it repeatedly calls a failing tool with the identical input non-consecutively despite previous failures.
- **`wrong_file_edit`:** The agent edits code in unrelated files outside the target domain, increasing risk and indicating poor repo understanding.
- **`infinite_loop`:** The agent enters a loop of calling the exact same tool with the exact same arguments consecutively.
- **`premature_completion`:** The agent submits a "done" signal, but the verification tests fail.
- **`timeout`:** The agent runs out of task execution budget (e.g. 180 seconds).
- **`max_steps`:** The agent reaches the max step budget (e.g., 20 turns) without resolving the issue.
- **`api_error`:** The LLM client runs into consecutive network or authentication errors.
- **`unknown`:** General execution crashes or unclassified failure behavior.
