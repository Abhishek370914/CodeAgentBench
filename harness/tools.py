"""
harness/tools.py — Tool functions available to the LLM coding agent.

Each tool returns a structured JSON-serializable dict.
Safety checks prevent destructive or network-exfiltrating commands.
"""

import re
import logging
from pathlib import Path
from typing import Any

from harness.sandbox import Sandbox, SandboxError

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Safety configuration
# ---------------------------------------------------------------------------

# Commands that are unconditionally blocked (shell fragments)
_BLOCKED_PATTERNS = [
    r"\brm\s+-[rf]",          # rm -rf, rm -r
    r"\bdd\b",                # dd (disk destroyer)
    r"\bmkfs\b",              # format filesystem
    r"\bchmod\s+777\b",       # world-writable perms
    r">\s*/dev/(sd|hd|nvme)",  # writing to block devices
    r"\bcurl\b",              # no outbound network
    r"\bwget\b",              # no outbound network
    r"\bssh\b",               # no ssh
    r"\bnc\b",                # no netcat
    r"\bpip\s+install.*--index", # no custom pip index
    r"\beval\s*\(",           # no eval()
    r"__import__\s*\(",       # no dynamic imports via __import__
]

_BLOCKED_READ_PATHS = ["/etc/passwd", "/etc/shadow", "/root", "/proc/1"]
_MAX_FILE_SIZE_BYTES = 1_000_000  # 1 MB max read/write


def _check_command_safety(cmd: str) -> tuple[bool, str]:
    """Return (is_safe, reason). If not safe, reason explains why."""
    for pattern in _BLOCKED_PATTERNS:
        if re.search(pattern, cmd, re.IGNORECASE):
            return False, f"Blocked command pattern: '{pattern}'"
    return True, ""


def _check_path_safety(path: str) -> tuple[bool, str]:
    """Return (is_safe, reason) for file path access."""
    # Resolve the input path and construct a set of checked paths (both resolved and original)
    p_obj = Path(path)
    resolved = str(p_obj.resolve())
    original = str(p_obj)

    # Resolve blocked paths to account for host system symlinks (like /etc -> /private/etc on macOS)
    for blocked_raw in _BLOCKED_READ_PATHS:
        try:
            blocked_resolved = str(Path(blocked_raw).resolve())
        except Exception:
            blocked_resolved = blocked_raw
        
        if resolved.startswith(blocked_resolved) or original.startswith(blocked_raw):
            return False, f"Access to '{blocked_raw}' is not allowed."

    # Must stay inside /workspace or /tmp
    # Resolve expected base paths to account for macOS private symlinks (e.g. /tmp -> /private/tmp)
    allowed_bases = ["/workspace", "/tmp"]
    allowed_resolved = []
    for base in allowed_bases:
        try:
            allowed_resolved.append(str(Path(base).resolve()))
        except Exception:
            allowed_resolved.append(base)

    is_inside = False
    for r_base, o_base in zip(allowed_resolved, allowed_bases):
        if resolved.startswith(r_base) or original.startswith(o_base):
            is_inside = True
            break

    if not is_inside:
        return False, f"Path '{path}' is outside allowed directories."
    return True, ""


# ---------------------------------------------------------------------------
# Tool definitions
# ---------------------------------------------------------------------------

def read_file(path: str, sandbox: Sandbox) -> dict:
    """
    Read a file from the sandbox workspace.

    Args:
        path: File path (relative to /workspace or absolute within container).
        sandbox: Active Sandbox instance.

    Returns:
        {"success": bool, "content": str, "error": str|None, "path": str}
    """
    # Normalize to container-absolute
    if not path.startswith("/"):
        container_path = f"/workspace/{path}"
    else:
        container_path = path

    is_safe, reason = _check_path_safety(container_path)
    if not is_safe:
        return {"success": False, "content": "", "error": reason, "path": path}

    try:
        result = sandbox.run_command(f"cat '{container_path}' 2>/dev/null")
        if result["exit_code"] != 0:
            return {
                "success": False,
                "content": "",
                "error": f"File not found or unreadable: {path}",
                "path": path,
            }
        content = result["stdout"]
        if len(content.encode()) > _MAX_FILE_SIZE_BYTES:
            return {
                "success": False,
                "content": "",
                "error": f"File exceeds max size limit ({_MAX_FILE_SIZE_BYTES} bytes)",
                "path": path,
            }
        return {"success": True, "content": content, "error": None, "path": path}
    except SandboxError as exc:
        return {"success": False, "content": "", "error": str(exc), "path": path}


def write_file(path: str, content: str, sandbox: Sandbox) -> dict:
    """
    Write content to a file in the sandbox workspace.

    Args:
        path: File path (relative to /workspace or absolute within container).
        content: String content to write.
        sandbox: Active Sandbox instance.

    Returns:
        {"success": bool, "bytes_written": int, "error": str|None, "path": str}
    """
    if not path.startswith("/"):
        container_path = f"/workspace/{path}"
    else:
        container_path = path

    is_safe, reason = _check_path_safety(container_path)
    if not is_safe:
        return {"success": False, "bytes_written": 0, "error": reason, "path": path}

    if len(content.encode()) > _MAX_FILE_SIZE_BYTES:
        return {
            "success": False,
            "bytes_written": 0,
            "error": "Content exceeds max file size limit",
            "path": path,
        }

    try:
        # Escape content and write via heredoc to avoid shell injection
        import base64
        encoded = base64.b64encode(content.encode("utf-8")).decode("ascii")
        cmd = (
            f"python3 -c \""
            f"import base64, os; "
            f"os.makedirs(os.path.dirname('{container_path}') or '.', exist_ok=True); "
            f"open('{container_path}', 'w').write(base64.b64decode('{encoded}').decode('utf-8'))"
            f"\""
        )
        result = sandbox.run_command(cmd)
        if result["exit_code"] != 0:
            return {
                "success": False,
                "bytes_written": 0,
                "error": result["stderr"] or "Write failed",
                "path": path,
            }
        return {
            "success": True,
            "bytes_written": len(content.encode()),
            "error": None,
            "path": path,
        }
    except SandboxError as exc:
        return {"success": False, "bytes_written": 0, "error": str(exc), "path": path}


def run_bash(cmd: str, sandbox: Sandbox) -> dict:
    """
    Execute an arbitrary bash command in the sandbox.

    Args:
        cmd: Shell command string.
        sandbox: Active Sandbox instance.

    Returns:
        {"success": bool, "stdout": str, "stderr": str, "exit_code": int,
         "timed_out": bool, "error": str|None}
    """
    is_safe, reason = _check_command_safety(cmd)
    if not is_safe:
        return {
            "success": False,
            "stdout": "",
            "stderr": "",
            "exit_code": -1,
            "timed_out": False,
            "error": f"Command blocked by safety check: {reason}",
        }

    try:
        result = sandbox.run_command(cmd)
        return {
            "success": result["exit_code"] == 0,
            "stdout": result["stdout"],
            "stderr": result["stderr"],
            "exit_code": result["exit_code"],
            "timed_out": result["timed_out"],
            "error": None,
        }
    except SandboxError as exc:
        return {
            "success": False,
            "stdout": "",
            "stderr": "",
            "exit_code": -1,
            "timed_out": False,
            "error": str(exc),
        }


def run_tests(sandbox: Sandbox, test_path: str = ".", extra_args: str = "") -> dict:
    """
    Run pytest inside the sandbox and return structured results.

    Args:
        sandbox: Active Sandbox instance.
        test_path: Path to test file or directory (relative to /workspace).
        extra_args: Additional pytest arguments (e.g. '-v --tb=short').

    Returns:
        {"success": bool, "passed": int, "failed": int, "errors": int,
         "output": str, "exit_code": int, "error": str|None}
    """
    cmd = f"python -m pytest {test_path} {extra_args} --tb=short -q 2>&1"
    try:
        result = sandbox.run_command(cmd)
        output = result["stdout"] + result["stderr"]
        exit_code = result["exit_code"]

        # Parse pytest summary line: e.g. "3 passed, 1 failed in 0.42s"
        passed = failed = errors = 0
        import re as _re
        m = _re.search(r"(\d+) passed", output)
        if m:
            passed = int(m.group(1))
        m = _re.search(r"(\d+) failed", output)
        if m:
            failed = int(m.group(1))
        m = _re.search(r"(\d+) error", output)
        if m:
            errors = int(m.group(1))

        return {
            "success": exit_code == 0,
            "passed": passed,
            "failed": failed,
            "errors": errors,
            "output": output,
            "exit_code": exit_code,
            "error": None,
        }
    except SandboxError as exc:
        return {
            "success": False,
            "passed": 0,
            "failed": 0,
            "errors": 0,
            "output": "",
            "exit_code": -1,
            "error": str(exc),
        }


def list_files(directory: str, sandbox: Sandbox) -> dict:
    """
    List files in a directory inside the sandbox.

    Returns:
        {"success": bool, "files": list[str], "error": str|None}
    """
    if not directory.startswith("/"):
        container_path = f"/workspace/{directory}"
    else:
        container_path = directory

    is_safe, reason = _check_path_safety(container_path)
    if not is_safe:
        return {"success": False, "files": [], "error": reason}

    result = sandbox.run_command(f"find '{container_path}' -type f | sort")
    if result["exit_code"] != 0:
        return {
            "success": False,
            "files": [],
            "error": result["stderr"] or "Directory not found",
        }
    files = [
        f.strip() for f in result["stdout"].splitlines() if f.strip()
    ]
    return {"success": True, "files": files, "error": None}


# ---------------------------------------------------------------------------
# Tool registry — maps tool name -> callable for the agent runner
# ---------------------------------------------------------------------------

TOOL_DEFINITIONS = [
    {
        "name": "read_file",
        "description": "Read the contents of a file in the workspace.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "File path relative to /workspace (e.g. 'calculator.py')",
                }
            },
            "required": ["path"],
        },
    },
    {
        "name": "write_file",
        "description": "Write or overwrite a file in the workspace.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "File path relative to /workspace.",
                },
                "content": {
                    "type": "string",
                    "description": "Full file content to write.",
                },
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "run_bash",
        "description": "Execute a bash command in the sandboxed workspace.",
        "input_schema": {
            "type": "object",
            "properties": {
                "cmd": {
                    "type": "string",
                    "description": "Shell command to run inside the container.",
                }
            },
            "required": ["cmd"],
        },
    },
    {
        "name": "run_tests",
        "description": "Run pytest on the workspace and return pass/fail counts.",
        "input_schema": {
            "type": "object",
            "properties": {
                "test_path": {
                    "type": "string",
                    "description": "Path to test file or directory (default '.').",
                    "default": ".",
                },
                "extra_args": {
                    "type": "string",
                    "description": "Additional pytest CLI flags.",
                    "default": "",
                },
            },
            "required": [],
        },
    },
    {
        "name": "list_files",
        "description": "List all files in a directory of the workspace.",
        "input_schema": {
            "type": "object",
            "properties": {
                "directory": {
                    "type": "string",
                    "description": "Directory path relative to /workspace (default '.').",
                    "default": ".",
                }
            },
            "required": [],
        },
    },
]
