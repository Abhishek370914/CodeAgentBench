# CodeAgentBench — Demo Layer & Interview Playbook

This directory contains the visualization and presentation suite for demoing the evaluation harness to interviewers or stakeholders. It runs in seconds without needing any API keys.

---

## ⚡ Quick Start: 60-Second Demo Command

1. Run the demo runner inside the virtual environment:
   ```bash
   python demo/run_demo.py --mock
   ```
2. Locate the generated file `demo/last_run.json`.
3. Open `demo/demo_dashboard.html` in your browser.
4. Click **Choose File** at the top right of the page and select `demo/last_run.json` to load the interactive dashboard.

---

## 🎤 Interview Presentation Playbook (Step-by-Step)

Guide the interviewer through the interface in this exact sequence to showcase maximum engineering rigor:

### 1. The Sandbox Spin-Up (Terminal Phase)
* **What to say:** *"First, we spin up an isolated Docker container based on `python:3.11-slim` dynamically. The repository code for our task (fixing a calculator bug) is mounted as a read-write volume inside the sandbox. Notice that we block outbound network access and enforce strict memory limit policies."*

### 2. The Step-by-Step Agent Trace Timeline (Dashboard Phase)
* **What to say:** *"Here, we visualize the LLM agentic loop. Step 1: Listing files. Step 2: Reading `history.py`. Step 3 & 4: Writing base64-encoded file revisions to correct bugs. Notice the agent rationale at each step. By streaming structured JSON tool calls instead of letting the agent output arbitrary text, we maintain precise control over execution flow."*

### 3. The Verifier & Diff scoring
* **What to say:** *"Once the agent declares completion (`TASK_COMPLETE`), we run the automated post-run verifier engine inside the container. All 7 pytest tests passed. But we don't just trust test pass counts. We compute a SequenceMatcher diff against a reference solution, giving us a clean code quality score of 98.2%."*

### 4. Leaderboard comparisons
* **What to say:** *"At the bottom right, we map this run's metrics against our overall leaderboard baseline averages. We track step efficiency, execution time, and a composite score in real-time, allowing teams to determine regression risk across model versions immediately."*

---

## 🙋 Likely Interviewer Questions & Answers

### Q1: Why go through the complexity of Docker sandboxing instead of a local process?
> **Answer:** Security and reproducibility. Running arbitrary model-generated shell commands or code modifications on a host system can easily trigger destructive operations (such as system wipes or host memory leaks) or carry out malicious activities. The sandbox guarantees that each execution is isolated, network-restricted, and cleanly destroyed after the run.

### Q2: Why use a hybrid test-based + diff-based verification instead of just parsing model outputs or checking test counts?
> **Answer:** Test suites verify functional correctness, but they can miss code smell, excessive refactoring, or bypass bugs (e.g. mock bypasses). Comparing the edits directly to a golden-solution diff tells us exactly how clean, simple, and idiomatic the model's implementation is. It prevents false-positives where tests happen to pass but the code is completely broken or unmaintainable.

### Q3: What is the failure taxonomy, and why is it useful?
> **Answer:** Evaluators need to know *why* an agent fails. By parsing agent logs, we automatically classify failures into patterns like `infinite_loop` (consecutive identical commands), `context_loss` (trying the same failed edit non-consecutively), or `premature_completion` (submitting without passing tests). This categorisation shows developers where the agent architecture is weak: e.g. prompt length, tool return parsing, or context memory retrieval.
