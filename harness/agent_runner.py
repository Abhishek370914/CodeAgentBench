"""
harness/agent_runner.py — Core agentic loop for LLM coding agents.

Drives the agent through a task:
  1. Constructs system prompt + initial user message from task.json
  2. Sends to LLM → receives tool calls
  3. Executes tool calls in the sandbox
  4. Feeds results back to LLM
  5. Repeats until: task complete signal, max_steps hit, or timeout
  6. Logs every step to a JSON trace file
"""

import json
import logging
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from harness.llm_clients import BaseLLMClient, LLMResponse
from harness.sandbox import Sandbox
from harness import tools as agent_tools
from harness.tools import TOOL_DEFINITIONS

logger = logging.getLogger(__name__)

# Sentinel phrase the agent uses to signal task completion
DONE_SIGNAL = "TASK_COMPLETE"


# ---------------------------------------------------------------------------
# Trace data structures
# ---------------------------------------------------------------------------

@dataclass
class StepTrace:
    step: int
    role: str                       # "agent" | "tool"
    tool_name: Optional[str]
    tool_input: Optional[dict]
    tool_result: Optional[dict]
    llm_content: str
    input_tokens: int
    output_tokens: int
    elapsed_seconds: float
    timestamp: str


@dataclass
class AgentRunTrace:
    task_id: str
    model: str
    provider: str
    started_at: str
    finished_at: str
    total_steps: int
    total_input_tokens: int
    total_output_tokens: int
    wall_clock_seconds: float
    completion_reason: str          # "done" | "max_steps" | "timeout" | "error"
    success_signal: bool            # did the agent emit TASK_COMPLETE?
    steps: list[dict] = field(default_factory=list)


# ---------------------------------------------------------------------------
# AgentRunner
# ---------------------------------------------------------------------------

SYSTEM_PROMPT_TEMPLATE = """\
You are an expert software engineer working inside a sandboxed repository.
Your goal is to complete the following coding task.

## Task Details
{task_description}

## Available Tools
You have access to these tools:
- read_file(path): Read a file from the repository.
- write_file(path, content): Write or overwrite a file.
- run_bash(cmd): Run a shell command.
- run_tests(test_path, extra_args): Run pytest and see results.
- list_files(directory): List files in a directory.

## Instructions
1. Start by reading the relevant files to understand the codebase.
2. Make your changes using write_file or run_bash.
3. Run tests with run_tests() to verify your changes.
4. When you are confident the task is complete and tests pass, output exactly:
   {done_signal}
   (on its own line, with nothing else)

Do NOT output {done_signal} until the tests pass.
"""


class AgentRunner:
    """
    Orchestrates the agentic coding loop.

    Args:
        task: Loaded task dict from task.json.
        task_path: Path to the task directory (contains repo/ and verifier/).
        client: An initialized BaseLLMClient.
        sandbox: An active Sandbox instance.
        trace_dir: Directory where trace JSON files will be saved.
        provider: Provider name string (for trace metadata).
    """

    def __init__(
        self,
        task: dict,
        task_path: Path,
        client: BaseLLMClient,
        sandbox: Sandbox,
        trace_dir: Path,
        provider: str,
    ):
        self.task = task
        self.task_path = task_path
        self.client = client
        self.sandbox = sandbox
        self.trace_dir = Path(trace_dir)
        self.provider = provider

        self.task_id = task["task_id"]
        self.max_steps: int = task.get("max_steps", 20)
        self.timeout: int = task.get("timeout_seconds", 120)

        self._messages: list[dict] = []
        self._steps: list[StepTrace] = []
        self._total_input_tokens = 0
        self._total_output_tokens = 0
        self._start_time: Optional[float] = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run(self) -> AgentRunTrace:
        """Execute the full agentic loop and return a trace."""
        self._start_time = time.time()
        started_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        completion_reason = "error"
        success_signal = False

        system_prompt = SYSTEM_PROMPT_TEMPLATE.format(
            task_description=self._build_task_description(),
            done_signal=DONE_SIGNAL,
        )

        # Initial user message
        self._messages.append({
            "role": "user",
            "content": (
                f"Please solve the following task: {self.task['description']}\n\n"
                f"Start by listing the files in the repository."
            ),
        })

        logger.info(
            "Starting agent run | task=%s | model=%s | max_steps=%d",
            self.task_id, self.client.model, self.max_steps,
        )

        step = 0
        try:
            while step < self.max_steps:
                # Check global timeout
                elapsed = time.time() - self._start_time
                if elapsed > self.timeout:
                    completion_reason = "timeout"
                    logger.warning("Task timeout exceeded after %.1fs", elapsed)
                    break

                step += 1
                logger.info("Step %d/%d", step, self.max_steps)

                # --- LLM call ---
                llm_response = self._call_llm(system_prompt, step)

                # Log agent step
                self._record_step(
                    step=step,
                    role="agent",
                    tool_name=None,
                    tool_input=None,
                    tool_result=None,
                    llm_response=llm_response,
                )

                # Check for done signal in content
                if DONE_SIGNAL in (llm_response.content or ""):
                    success_signal = True
                    completion_reason = "done"
                    logger.info("Agent signaled task complete at step %d", step)
                    break

                # No tool calls and no done signal → agent is done talking
                if not llm_response.tool_calls:
                    if llm_response.stop_reason in ("end_turn", "stop"):
                        completion_reason = "done"
                    break

                # --- Execute tool calls ---
                tool_results_for_llm = []
                for tc in llm_response.tool_calls:
                    tool_result = self._execute_tool(tc)
                    step_trace = self._record_step(
                        step=step,
                        role="tool",
                        tool_name=tc["name"],
                        tool_input=tc["input"],
                        tool_result=tool_result,
                        llm_response=llm_response,
                    )
                    tool_results_for_llm.append({
                        "tool_call_id": tc.get("id", "unknown"),
                        "name": tc["name"],
                        "result": tool_result,
                    })

                # Append assistant message with tool calls (Anthropic-style blocks)
                self._messages.append({
                    "role": "assistant",
                    "content": self._build_assistant_content(llm_response),
                })

                # Append tool results
                for tr in tool_results_for_llm:
                    self._messages.append({
                        "role": "tool",
                        "tool_call_id": tr["tool_call_id"],
                        "content": json.dumps(tr["result"]),
                    })

            else:
                completion_reason = "max_steps"
                logger.warning("Max steps (%d) reached", self.max_steps)

        except Exception as exc:
            logger.error("Agent run error: %s", exc, exc_info=True)
            completion_reason = "error"

        finished_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        wall_clock = round(time.time() - self._start_time, 2)

        trace = AgentRunTrace(
            task_id=self.task_id,
            model=self.client.model,
            provider=self.provider,
            started_at=started_at,
            finished_at=finished_at,
            total_steps=step,
            total_input_tokens=self._total_input_tokens,
            total_output_tokens=self._total_output_tokens,
            wall_clock_seconds=wall_clock,
            completion_reason=completion_reason,
            success_signal=success_signal,
            steps=[self._step_to_dict(s) for s in self._steps],
        )

        self._save_trace(trace)
        return trace

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _build_task_description(self) -> str:
        lines = [
            f"Task ID: {self.task['task_id']}",
            f"Type: {self.task['task_type']}",
            f"Title: {self.task.get('title', '')}",
            f"Description: {self.task['description']}",
            f"Entry file: {self.task.get('entry_file', 'N/A')}",
            f"Max steps: {self.max_steps}",
            f"Timeout: {self.timeout}s",
        ]
        hints = self.task.get("hints", [])
        if hints:
            lines.append("Hints:")
            for h in hints:
                lines.append(f"  - {h}")
        return "\n".join(lines)

    def _call_llm(self, system_prompt: str, step: int) -> LLMResponse:
        t0 = time.time()
        try:
            response = self.client.send_message(
                system_prompt=system_prompt,
                messages=self._messages,
                tools=TOOL_DEFINITIONS,
            )
            self._total_input_tokens += response.input_tokens
            self._total_output_tokens += response.output_tokens
            logger.debug(
                "LLM step %d: in_tokens=%d out_tokens=%d stop=%s",
                step, response.input_tokens, response.output_tokens, response.stop_reason,
            )
            return response
        except Exception as exc:
            logger.error("LLM call failed at step %d: %s", step, exc)
            raise

    def _execute_tool(self, tool_call: dict) -> dict:
        name = tool_call["name"]
        inp = tool_call.get("input", {})
        logger.info("Executing tool: %s | args=%s", name, json.dumps(inp)[:200])

        try:
            if name == "read_file":
                return agent_tools.read_file(inp.get("path", ""), self.sandbox)
            elif name == "write_file":
                return agent_tools.write_file(
                    inp.get("path", ""), inp.get("content", ""), self.sandbox
                )
            elif name == "run_bash":
                return agent_tools.run_bash(inp.get("cmd", ""), self.sandbox)
            elif name == "run_tests":
                return agent_tools.run_tests(
                    self.sandbox,
                    inp.get("test_path", "."),
                    inp.get("extra_args", ""),
                )
            elif name == "list_files":
                return agent_tools.list_files(
                    inp.get("directory", "."), self.sandbox
                )
            else:
                return {"success": False, "error": f"Unknown tool: {name}"}
        except Exception as exc:
            logger.error("Tool execution error (%s): %s", name, exc)
            return {"success": False, "error": str(exc)}

    def _record_step(
        self,
        step: int,
        role: str,
        tool_name: Optional[str],
        tool_input: Optional[dict],
        tool_result: Optional[dict],
        llm_response: LLMResponse,
    ) -> StepTrace:
        trace = StepTrace(
            step=step,
            role=role,
            tool_name=tool_name,
            tool_input=tool_input,
            tool_result=tool_result,
            llm_content=llm_response.content,
            input_tokens=llm_response.input_tokens,
            output_tokens=llm_response.output_tokens,
            elapsed_seconds=round(time.time() - self._start_time, 3),
            timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        )
        self._steps.append(trace)
        return trace

    @staticmethod
    def _build_assistant_content(llm_response: LLMResponse) -> list:
        """Build Anthropic-style content blocks for the assistant message."""
        blocks = []
        if llm_response.content:
            blocks.append({"type": "text", "text": llm_response.content})
        for tc in llm_response.tool_calls:
            blocks.append({
                "type": "tool_use",
                "id": tc.get("id", "unknown"),
                "name": tc["name"],
                "input": tc["input"],
            })
        return blocks if blocks else llm_response.content

    @staticmethod
    def _step_to_dict(step: StepTrace) -> dict:
        return {
            "step": step.step,
            "role": step.role,
            "tool_name": step.tool_name,
            "tool_input": step.tool_input,
            "tool_result": step.tool_result,
            "llm_content": step.llm_content,
            "input_tokens": step.input_tokens,
            "output_tokens": step.output_tokens,
            "elapsed_seconds": step.elapsed_seconds,
            "timestamp": step.timestamp,
        }

    def _save_trace(self, trace: AgentRunTrace) -> None:
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{trace.task_id}_{trace.provider}_{trace.started_at.replace(':', '-')}.json"
        filepath = self.trace_dir / filename
        with open(filepath, "w") as f:
            json.dump(
                {
                    "task_id": trace.task_id,
                    "model": trace.model,
                    "provider": trace.provider,
                    "started_at": trace.started_at,
                    "finished_at": trace.finished_at,
                    "total_steps": trace.total_steps,
                    "total_input_tokens": trace.total_input_tokens,
                    "total_output_tokens": trace.total_output_tokens,
                    "wall_clock_seconds": trace.wall_clock_seconds,
                    "completion_reason": trace.completion_reason,
                    "success_signal": trace.success_signal,
                    "steps": trace.steps,
                },
                f,
                indent=2,
            )
        logger.info("Trace saved to: %s", filepath)
