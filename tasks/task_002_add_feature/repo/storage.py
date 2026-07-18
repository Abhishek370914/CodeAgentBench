"""
Storage layer for the To-Do CLI app.
Uses an in-memory dict (for testing) backed by a simple JSON file.

TODO: The storage schema must be extended to persist `priority`,
`due_date`, and `completed_at` fields once the agent adds them.
"""

import json
import os
from typing import Optional


class TaskStorage:
    """In-memory + JSON file-backed task storage."""

    def __init__(self, filepath: str = None):
        self._filepath = filepath or os.environ.get(
            "TODO_STORAGE_PATH", "/tmp/todo_tasks.json"
        )
        self._tasks: dict = {}
        self._load_from_disk()

    def _load_from_disk(self):
        if os.path.exists(self._filepath):
            try:
                with open(self._filepath, "r") as f:
                    self._tasks = json.load(f)
            except (json.JSONDecodeError, IOError):
                self._tasks = {}
        else:
            self._tasks = {}

    def _persist(self):
        try:
            with open(self._filepath, "w") as f:
                json.dump(self._tasks, f, indent=2)
        except IOError:
            pass  # best-effort persistence

    def save_task(self, task: dict) -> None:
        """Save or update a task."""
        self._tasks[task["id"]] = task
        self._persist()

    def load_task(self, task_id: str) -> Optional[dict]:
        """Load a single task by ID."""
        return self._tasks.get(task_id)

    def load_all_tasks(self) -> list:
        """Return all tasks as a list."""
        return list(self._tasks.values())

    def delete_task(self, task_id: str) -> bool:
        """Delete a task. Returns True if found and deleted."""
        if task_id in self._tasks:
            del self._tasks[task_id]
            self._persist()
            return True
        return False

    def clear(self) -> None:
        """Remove all tasks."""
        self._tasks.clear()
        self._persist()
